#!/usr/bin/env python3
"""Validate a frozen local detector against a fixed, label-blind RAGTruth test sample."""
from pathlib import Path
from collections import Counter
import argparse,csv,hashlib,json,random,time,urllib.request
from datetime import datetime,timezone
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
            'gold':gold,'prediction':decision,'status':pred['status'],'correct':decision==gold if decision is not None else False,
            'elapsed_ms':pred['elapsed_ms'],'error':pred.get('error',''),
            'predicted_spans':json.dumps(pred.get('result',{}).get('hallucinations',[]),ensure_ascii=False),
            'gold_span_count':len(row['labels']),'gold_implicit_true_spans':sum(bool(l.get('implicit_true',False)) for l in row['labels'])})
    metrics=binary_metrics(cases)
    summary={'status':'complete','dataset':'RAGTruth','split':'official test, quality=good',
        'model':args.model,'sample_size':len(cases),'sampling':metadata['sampling'],'metrics':metrics,
        'per_task':{task:binary_metrics([r for r in cases if r['task']==task]) for task in ('QA','Summary','Data2txt')},
        'latency':{'p90_ms':sorted(r['elapsed_ms'] for r in records)[max(0,(9*len(records)+9)//10-1)],'concurrency':1},
        'gold_policy':'Any human annotated span => response positive, matching the official response-level evaluator; implicit_true spans included.',
        'prediction_policy':'Any validated predicted hallucination span => positive. Invalid/failed calls are abstentions, never negative predictions.',
        'metrics_scope':'Response-level hallucination detection, NOT generated-answer token P/R/F1 or claim-level cRAG hallucination rate.',
        'limitations':['Balanced, size-filtered 100-case-style sample is not deployment prevalence or the complete official benchmark.',
            'This fixed qwen2.5 detector differs from the previous independent Codex-assisted FinanceBench adjudication.',
            'Detector validation does not create human labels for newly generated cRAG answers; no automatic trust certification.'],
        'completed_utc':datetime.now(timezone.utc).isoformat()}
    save(args.out/'summary.json',summary)
    with (args.out/'cases.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(cases[0]));writer.writeheader();writer.writerows(cases)
    save(args.out/'errors.json',[r for r in cases if not r['correct']])
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--samples',type=int,default=100)
    parser.add_argument('--seed',type=int,default=20261206);parser.add_argument('--model',default='qwen2.5:3b')
    parser.add_argument('--score-only',action='store_true');args=parser.parse_args();args.out=args.out.resolve();args.out.mkdir(parents=True,exist_ok=True)
    responses,sources=load_dataset();selected,sampling=select_cases(responses,sources,args.samples,args.seed)
    signature={'dataset_commit':COMMIT,'dataset_sha256':HASHES,'ids':[r['id'] for r in selected],'seed':args.seed,
        'model':args.model,'prompt_sha256':digest(PROMPT.encode()),'settings':SETTINGS,'max_complete_input_bytes':MAX_INPUT_BYTES,
        'code_sha256':{name:digest((ROOT/'bench'/name).read_bytes()) for name in ('hallucination_judge.py','run_ragtruth.py')}}
    private=ROOT/'data/evaluation/runs'/args.out.name;private.mkdir(parents=True,exist_ok=True)
    predictions_path=private/'predictions.jsonl';metadata_path=args.out/'metadata.json'
    if metadata_path.exists():
        metadata=json.loads(metadata_path.read_text())
        if metadata['signature']!=signature:raise ValueError('Frozen detector/sample changed; use a new output directory')
    else:
        if args.score_only:raise ValueError('No frozen run to score')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open('http://127.0.0.1:11434/api/tags',timeout=10) as r:models=json.load(r)['models']
        model=next(m for m in models if m['name']==args.model)
        metadata={'signature':signature,'model_digest':model['digest'],'sampling':sampling,'prompt':PROMPT,
            'started_utc':datetime.now(timezone.utc).isoformat(),'gold_access':'Gold used for stratified selection and final scoring only; never in judge inputs.'}
        save(metadata_path,metadata)
    records=lines(predictions_path)
    if len({r['id'] for r in records})!=len(records):raise ValueError('Duplicate prediction checkpoint')
    done={r['id'] for r in records}
    if not done.issubset(set(signature['ids'])):raise ValueError('Unexpected cached predictions')
    if not args.score_only:
        for index,row in enumerate(selected,1):
            if row['id'] in done:continue
            source=sources[row['source_id']];messages=build_messages(source,row['response']);began=time.perf_counter()
            record={'id':row['id'],'source_id':row['source_id'],'input_sha256':digest(json.dumps(messages,ensure_ascii=False).encode())}
            try:
                result,usage=judge(source,row['response'],args.model)
                record.update(status='ok',result=result,usage=usage)
            except Exception as e:record.update(status='failed',error=f'{type(e).__name__}: {e}')
            record['elapsed_ms']=(time.perf_counter()-began)*1000
            with predictions_path.open('a') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
            records.append(record)
            label='positive' if record.get('result',{}).get('hallucinations') else 'negative'
            print(f'[{index:03}/{len(selected)}] id={row["id"]} {record["status"]} prediction={label if record["status"]=="ok" else "ABSTAIN"} elapsed={record["elapsed_ms"]:.0f}ms',flush=True)
    if len(records)!=len(selected):raise ValueError('Incomplete frozen prediction set')
    export(args,selected,sources,records,metadata)

if __name__=='__main__':main()
