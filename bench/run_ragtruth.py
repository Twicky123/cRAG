#!/usr/bin/env python3
"""Validate a frozen local detector against a fixed, label-blind RAGTruth test sample."""
from pathlib import Path
from collections import Counter
import argparse,csv,hashlib,json,os,random,time,urllib.request
from datetime import datetime,timezone
from groq_judge import ConfigurationError,ServiceDeferred,SETTINGS as GROQ_SETTINGS
from hallucination_judge import build_messages,judge,binary_metrics,PROMPT,SETTINGS,MAX_INPUT_BYTES

ROOT=Path(__file__).resolve().parents[1]
COMMIT='c103204b9ce28d6bbad859304bf30de72b8ed8fe'
HASHES={'response.jsonl':'e4c2e4ac24fff676d8984cc61c35d791612fadc58015335d97dd632375e18073',
        'source_info.jsonl':'0dffc26ea9f3c1c3d7c7e8336b56ef1646e3cec876edffcca3c9c624d12d578b'}
def digest(raw):return hashlib.sha256(raw).hexdigest()
def lines(path):return [json.loads(s) for s in path.read_text().splitlines() if s.strip()] if path.exists() else []
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def select_cases(responses,sources,n,seed):
    if n<6 or n%2:raise ValueError('Use an even sample count >= 6')
    groups={};excluded=Counter();eligible=[]
    for row in responses:
        if row['split']!='test':continue
        if row['quality']!='good':excluded['quality']+=1;continue
        source=sources[row['source_id']]
        try:build_messages(source,row['response'])
        except ValueError:excluded['complete_input_too_large']+=1;continue
        key=(source['task_type'],bool(row['labels']))
        groups.setdefault(key,[]).append(row);eligible.append(row)
    rng=random.Random(seed);selected=[];used=set()
    tasks=('QA','Summary','Data2txt');half=n//2
    for positive in (False,True):
        for index,task in enumerate(tasks):
            quota=half//3+(index<half%3)
            pool=sorted(groups.get((task,positive),[]),key=lambda r:str(r['id']));rng.shuffle(pool)
            chosen=[]
            for row in pool:
                if row['source_id'] in used:continue
                chosen.append(row);used.add(row['source_id'])
                if len(chosen)==quota:break
            if len(chosen)!=quota:raise ValueError(f'Insufficient distinct sources in {task}/{positive}; choose a smaller n')
            selected.extend(chosen)
    rng.shuffle(selected)
    return selected,{'test_total':sum(r['split']=='test' for r in responses),'eligible':len(eligible),
        'excluded':dict(excluded),'selected_tasks':dict(Counter(sources[r['source_id']]['task_type'] for r in selected)),
        'selected_positive':sum(bool(r['labels']) for r in selected),'selected_negative':sum(not r['labels'] for r in selected),
        'source_unique':len(used)}

def load_dataset():
    cache=ROOT/'data/evaluation/ragtruth';cache.mkdir(parents=True,exist_ok=True)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name,expected in HASHES.items():
        path=cache/name
        if not path.exists():
            url=f'https://raw.githubusercontent.com/ParticleMedia/RAGTruth/{COMMIT}/dataset/{name}'
            with opener.open(url,timeout=120) as r:raw=r.read()
            if digest(raw)!=expected:raise ValueError('Download checksum mismatch')
            path.write_bytes(raw)
        if digest(path.read_bytes())!=expected:raise ValueError('Dataset checksum mismatch')
    return lines(cache/'response.jsonl'),{r['source_id']:r for r in lines(cache/'source_info.jsonl')}

def export(args,selected,sources,records,metadata):
    # Gold annotations enter scoring only AFTER all detector predictions are frozen on disk.
    predictions={r['id']:r for r in records};cases=[]
    for row in selected:
        pred=predictions[row['id']]
        gold=bool(row['labels'])
        decision=bool(pred['result']['hallucinations']) if pred['status']=='ok' else None
        cases.append({'id':row['id'],'source_id':row['source_id'],'task':sources[row['source_id']]['task_type'],
            'gold':gold,'prediction':decision,'status':pred['status'],'correct':decision==gold if decision is not None else None,
            'elapsed_ms':pred['elapsed_ms'],'error':pred.get('error',''),
            'predicted_spans':json.dumps(pred.get('result',{}).get('hallucinations',[]),ensure_ascii=False),
            'gold_span_count':len(row['labels']),'gold_implicit_true_spans':sum(bool(l.get('implicit_true',False)) for l in row['labels'])})
    metrics=binary_metrics(cases)
    summary={'status':'complete','dataset':'RAGTruth','split':'official test, quality=good',
        'model':args.model,'provider':args.provider,'sample_size':len(cases),'sampling':metadata['sampling'],'metrics':metrics,
        'per_task':{task:binary_metrics([r for r in cases if r['task']==task]) for task in ('QA','Summary','Data2txt')},
        'latency':{'p90_ms':sorted(r['elapsed_ms'] for r in records)[max(0,(9*len(records)+9)//10-1)],'concurrency':1},
        'gold_policy':'Any human annotated span => response positive, matching the official response-level evaluator; implicit_true spans included.',
        'prediction_policy':'Any validated predicted hallucination span => positive. Invalid/failed calls are abstentions, never negative predictions.',
        'scoring_policy':'Invalid span/prediction cases are excluded from scored accuracy/P/R/F1, not counted wrong or negative. coverage is reported separately.',
        'excluded_ids':[r['id'] for r in cases if r['prediction'] is None],
        'metrics_scope':'Response-level hallucination detection, NOT generated-answer token P/R/F1 or claim-level cRAG hallucination rate.',
        'limitations':['Balanced, size-filtered 100-case-style sample is not deployment prevalence or the complete official benchmark.',
            'This fixed automated detector differs from the previous independent Codex-assisted FinanceBench adjudication.',
            'Detector validation does not create human labels for newly generated cRAG answers; no automatic trust certification.'],
        'completed_utc':datetime.now(timezone.utc).isoformat()}
    usages=[r.get('usage',{}) for r in records]
    summary['usage']={key:sum(u.get(key,0) or 0 for u in usages) for key in ('prompt_tokens','completion_tokens','total_tokens','retries')}
    summary['usage']['reasoning_tokens']=sum((u.get('completion_tokens_details') or {}).get('reasoning_tokens',0) for u in usages)
    summary['latency']['scope']='Per-case wall time including network and quota retries; not generator latency.'
    summary['system_fingerprints']=sorted({u['system_fingerprint'] for u in usages if u.get('system_fingerprint')})
    save(args.out/'summary.json',summary)
    with (args.out/'cases.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(cases[0]));writer.writeheader();writer.writerows(cases)
    save(args.out/'errors.json',[r for r in cases if not r['correct']])
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)

def checked_records(args,selected,sources,metadata):
    private=ROOT/'data/evaluation/runs'/args.out.name
    records=lines(private/'predictions.jsonl')
    by_id={r['id']:r for r in records}
    if len(by_id)!=len(records) or not set(by_id).issubset({r['id'] for r in selected}):raise ValueError('Invalid prediction checkpoint IDs')
    selected_by_id={r['id']:r for r in selected}
    for record in records:
        row=selected_by_id[record['id']]
        messages=build_messages(sources[row['source_id']],row['response'])
        messages[0]['content']=metadata['prompt']
        expected=digest(json.dumps(messages,ensure_ascii=False).encode())
        if record['source_id']!=row['source_id'] or record['input_sha256']!=expected:raise ValueError('Frozen input/context differs from official source')
    return records

def score_cached(args):
    metadata=json.loads((args.out/'metadata.json').read_text());signature=metadata['signature']
    provider=signature.get('provider','ollama');model=signature['model']
    if args.samples!=len(signature['ids']) or args.seed!=signature['seed']:raise ValueError('Use the original sample size and seed')
    if (args.provider and args.provider!=provider) or (args.model and args.model!=model):raise ValueError('Use the original model/provider')
    args.provider,args.model=provider,model
    responses,sources=load_dataset();by_id={r['id']:r for r in responses}
    selected=[by_id[key] for key in signature['ids']]
    records=checked_records(args,selected,sources,metadata)
    if len(records)!=len(selected):raise ValueError('Incomplete frozen predictions')
    export(args,selected,sources,records,metadata)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--samples',type=int,default=100)
    parser.add_argument('--seed',type=int,default=20261206);parser.add_argument('--model')
    parser.add_argument('--provider',choices=('groq','ollama'))
    parser.add_argument('--score-only',action='store_true');args=parser.parse_args();args.out=args.out.resolve();args.out.mkdir(parents=True,exist_ok=True)
    if args.score_only:
        score_cached(args);return
    args.provider=args.provider or 'groq'
    args.model=args.model or ('openai/gpt-oss-120b' if args.provider=='groq' else 'qwen2.5:3b')
    if args.provider=='groq' and not os.environ.get('GROQ_API_KEY','').strip():raise ConfigurationError('GROQ_API_KEY is not configured')
    responses,sources=load_dataset();selected,sampling=select_cases(responses,sources,args.samples,args.seed)
    signature={'dataset_commit':COMMIT,'dataset_sha256':HASHES,'ids':[r['id'] for r in selected],'seed':args.seed,
        'model':args.model,'provider':args.provider,'prompt_sha256':digest(PROMPT.encode()),
        'settings':GROQ_SETTINGS if args.provider=='groq' else SETTINGS,'max_complete_input_bytes':MAX_INPUT_BYTES,
        'code_sha256':{name:digest((ROOT/'bench'/name).read_bytes()) for name in ('hallucination_judge.py','groq_judge.py','run_ragtruth.py')}}
    private=ROOT/'data/evaluation/runs'/args.out.name;private.mkdir(parents=True,exist_ok=True)
    predictions_path=private/'predictions.jsonl';metadata_path=args.out/'metadata.json'
    if metadata_path.exists():
        metadata=json.loads(metadata_path.read_text())
        if metadata['signature']!=signature:raise ValueError('Frozen detector/sample changed; use a new output directory')
    else:
        if args.provider=='ollama':
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open('http://127.0.0.1:11434/api/tags',timeout=10) as r:models=json.load(r)['models']
            version=next(m for m in models if m['name']==args.model)['digest']
        else:version='provider-managed; actual model and system_fingerprint recorded per response'
        metadata={'signature':signature,'model_digest':version,'sampling':sampling,'prompt':PROMPT,
            'started_utc':datetime.now(timezone.utc).isoformat(),'gold_access':'Gold used for stratified selection and final scoring only; never in judge inputs.'}
        save(metadata_path,metadata)
    records=checked_records(args,selected,sources,metadata);done={r['id'] for r in records}
    for index,row in enumerate(selected,1):
        if row['id'] in done:continue
        source=sources[row['source_id']];messages=build_messages(source,row['response']);began=time.perf_counter()
        record={'id':row['id'],'source_id':row['source_id'],'input_sha256':digest(json.dumps(messages,ensure_ascii=False).encode())}
        try:
            result,usage=judge(source,row['response'],args.model,args.provider)
            record.update(status='ok',result=result,usage=usage)
        except (ConfigurationError,ServiceDeferred):raise
        except Exception as e:
            record.update(status='failed',error=f'{type(e).__name__}: {e}')
            if hasattr(e,'usage'):record['usage']=e.usage
            if hasattr(e,'content'):record['invalid_response']=e.content
        record['elapsed_ms']=(time.perf_counter()-began)*1000
        with predictions_path.open('a') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
        records.append(record)
        label='positive' if record.get('result',{}).get('hallucinations') else 'negative'
        tokens=record.get('usage',{}).get('total_tokens','n/a')
        print(f'[{index:03}/{len(selected)}] id={row["id"]} {record["status"]} prediction={label if record["status"]=="ok" else "ABSTAIN"} tokens={tokens} elapsed={record["elapsed_ms"]:.0f}ms',flush=True)
    if len(records)!=len(selected):raise ValueError('Incomplete frozen prediction set')
    export(args,selected,sources,records,metadata)

if __name__=='__main__':main()
