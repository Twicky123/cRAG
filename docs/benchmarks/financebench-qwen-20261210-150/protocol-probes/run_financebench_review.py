#!/usr/bin/env python3
"""Resumable paired FinanceBench correctness/grounded-claim review."""
import argparse,csv,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from financebench_judge import PROMPT,SCHEMA,build_h_messages,build_a_messages,validate_batch,resolve_claims,classification_summary
from groq_judge import groq_completion,InvalidPrediction,ServiceDeferred,ConfigurationError,MODEL
from run_quality import ROOT,digest,context_hash,save,load_lines,score_cached,DATASET_SHA256

BATCH_SIZE=2
def stamp():return datetime.now(timezone.utc).isoformat()
def append(path,row):
    with path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
def complete_lines(path):
    if not path.exists():return []
    raw=path.read_text(encoding='utf-8')
    return [json.loads(l) for l in raw.splitlines(keepends=True) if l.endswith('\n') and l.strip()]

def export_final(out,private,generation,answers,hrows,arows,requests,meta):
    args=SimpleNamespace(out=out,samples=len(generation['signature']['sample_ids']),seed=generation['signature']['seed'],
        mode=generation['signature']['mode'],model=generation['signature']['model'],judgments=private/'judgments.jsonl',score_only=True)
    summary=score_cached(args)
    summary['answer_classification']=classification_summary(arows,len(answers))
    summary['review_protocol']={'name':'Independent H then A, source/answer IDs','batch_size':BATCH_SIZE,'gold_visible_to_H':False,
        'reference_fields_for_A':['answer','justification'],'accuracy_rubric':'https://arxiv.org/html/2311.11944v1#S4.SS1',
        'source_transform':'All non-whitespace text retained; horizontal whitespace normalized and blank lines removed; original evidence retained in ledger',
        'limitation':'Automated reference-based classification, not official human reproduction; A receives reference answer/justification, not all gold full pages. H provenance protocol differs from the earlier50-case quote-copying judge.'}
    summary['judge_usage']={k:sum((r['usage'].get(k,0) or 0) for r in requests) for k in ('prompt_tokens','completion_tokens','total_tokens','retries')}
    summary['judge_usage']['cached_prompt_tokens']=sum((r['usage'].get('prompt_tokens_details') or {}).get('cached_tokens',0) for r in requests)
    summary['judge_usage']['scope']='Independent post-generation reviews, excluded from generator HTTP latency'
    save(out/'summary.json',summary)
    classes={r['id']:r for r in arows}
    with (out/'cases.csv').open(encoding='utf-8',newline='') as f:table=list(csv.DictReader(f))
    for row in table:
        c=classes[row['id']];row.update(answer_category=c['category'],answer_category_reason=c['reason'])
    with (out/'cases.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(table[0]));w.writeheader();w.writerows(table)
    with (out/'claims.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['id','claim_number','claim','span','label','reason','evidence']);w.writeheader()
        for a in hrows:
            for i,c in enumerate(a['claims'],1):w.writerow({'id':a['id'],'claim_number':i,**c,'evidence':json.dumps(c['evidence'],ensure_ascii=False)})
    save(out/'excluded-cases.json',[{'id':r['id'],'reason':r['exclusion_reason'],'error':r['error']} for r in hrows if r['status']=='excluded'])
    meta.update(status='complete',completed_utc=stamp(),usage=summary['judge_usage']);meta.pop('deferred_reason',None);save(out/'review-metadata.json',meta)
    print(json.dumps({'status':'complete','answer_classification':summary['answer_classification'],'hallucination':summary['hallucination'],'usage':summary['judge_usage']},ensure_ascii=False,indent=2),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args();out=args.out.resolve()
    generation=json.loads((out/'metadata.json').read_text());ids=generation['signature']['sample_ids'];private=ROOT/'data/evaluation/runs'/out.name
    dataset=ROOT/'data/evaluation/financebench/financebench_open_source.jsonl'
    if digest(dataset.read_bytes())!=DATASET_SHA256:raise ValueError('Official reference checksum mismatch')
    references={r['financebench_id']:r for r in load_lines(dataset)}
    if len(ids)!=150 or set(ids)!=set(references):raise ValueError('This run must cover exactly the public150 cases')
    signature={'generation_signature':generation['signature'],'model':MODEL,'batch_size':BATCH_SIZE,'prompt':PROMPT,'schema':SCHEMA,
        'H_max_completion_tokens':3072,'A_max_completion_tokens':1024,
        'code_sha256':{n:digest((ROOT/n).read_bytes()) for n in ('bench/financebench_judge.py','bench/run_financebench_review.py','bench/groq_judge.py')}}
    meta_path=out/'review-metadata.json'
    if meta_path.exists():
        meta=json.loads(meta_path.read_text())
        if meta['signature']!=signature:raise ValueError('Review protocol/source changed; preserve old checkpoint')
    else:
        meta={'signature':signature,'started_utc':stamp(),'status':'running','human_expert_verified':False,
            'official_rubric_url':'https://arxiv.org/html/2311.11944v1#S4.SS1','source_scope':'same controlled168 published evidence pages /415 chunks; not full reports'}
        save(meta_path,meta)
    request_path=private/'review-requests.jsonl';hpath=private/'judgments.jsonl';apath=private/'classifications.jsonl'
    requests=load_lines(request_path);cache={r['key']:r for r in requests}
    hrows=load_lines(hpath);arows=load_lines(apath);hd={r['id']:r for r in hrows};ad={r['id']:r for r in arows}
    if len(cache)!=len(requests) or len(hd)!=len(hrows) or len(ad)!=len(arows):raise ValueError('Duplicate checkpoints')
    def request(phase,batch_no,cases):
        messages=build_h_messages(cases) if phase=='H' else build_a_messages(cases,references)
        key=f'{phase}-{batch_no:03}';ih=digest(json.dumps(messages,ensure_ascii=False).encode())
        expected=[c['id'] for c in cases]
        if key in cache:
            record=cache[key]
            if record['input_sha256']!=ih:raise ValueError('Frozen review input changed')
            validate_batch(record['result'],expected,phase);return record
        began=time.perf_counter()
        try:result,usage=groq_completion(messages,lambda r:validate_batch(r,expected,phase),schema=SCHEMA,max_completion_tokens=3072 if phase=='H' else 1024)
        except InvalidPrediction as error:
            append(private/'invalid-review-requests.jsonl',{'key':key,'input_sha256':ih,'error':str(error),'raw_invalid_output':error.content,'usage':error.usage})
            raise
        record={'key':key,'phase':phase,'ids':expected,'input_sha256':ih,'result':result,'usage':usage,'elapsed_ms':(time.perf_counter()-began)*1000,'completed_utc':stamp()}
        append(request_path,record);cache[key]=record;requests.append(record)
        return record
    try:
        for offset in range(0,len(ids),BATCH_SIZE):
            keys=ids[offset:offset+BATCH_SIZE]
            while True:
                answers=complete_lines(private/'answers.jsonl');by_id={r['id']:r for r in answers}
                if all(k in by_id for k in keys):break
                print(f'Waiting for Qwen generation: {len(answers)}/150',flush=True);time.sleep(10)
            cases=[by_id[k] for k in keys]
            for c in cases:
                q=references[c['id']]
                if c['status']!='ok':raise ValueError('Generation error needs separate review, not an automatic category')
                if c['question']!=q['question'] or c['reference_answers']!=[q['answer']]:raise ValueError('Generated question/reference differs from pinned official data')
                for old in (hd.get(c['id']),ad.get(c['id'])):
                    if old and (old['answer_sha256']!=digest(c['answer'].encode()) or old['context_sha256']!=context_hash(c)):raise ValueError('Frozen answer/context changed')
            hrequest=request('H',offset//BATCH_SIZE,cases)
            # Freeze every H result before A is allowed to receive any gold references.
            hresults={r['id']:r for r in hrequest['result']['results']}
            for c in cases:
                if c['id'] in hd:continue
                base={'id':c['id'],'answer_sha256':digest(c['answer'].encode()),'context_sha256':context_hash(c),'judge_model':MODEL,'judge_provider':'groq','request_key':hrequest['key']}
                try:a={**base,**resolve_claims(c,hresults[c['id']]),'status':'ok'}
                except ValueError as error:
                    reason='invalid_span' if 'invalid_span' in str(error) else 'invalid_evidence' if 'invalid_evidence' in str(error) else 'invalid_output'
                    a={**base,'status':'excluded','exclusion_reason':reason,'error':str(error),'claims':[],'no_claim_reason':'','raw_invalid_output':json.dumps(hresults[c['id']],ensure_ascii=False)}
                append(hpath,a);hrows.append(a);hd[c['id']]=a
            arequest=request('A',offset//BATCH_SIZE,cases);aresults={r['id']:r for r in arequest['result']['results']}
            for c in cases:
                if c['id'] in ad:continue
                a={'id':c['id'],'answer_sha256':digest(c['answer'].encode()),'context_sha256':context_hash(c),
                    'reference_sha256':digest(json.dumps({'answer':references[c['id']]['answer'],'justification':references[c['id']].get('justification') or ''},ensure_ascii=False).encode()),
                    'category':aresults[c['id']]['category'],'reason':aresults[c['id']]['reason'],'request_key':arequest['key'],'judge_model':MODEL}
                append(apath,a);arows.append(a);ad[c['id']]=a
            meta.update(status='running',claim_cases=len(hd),classified_cases=len(ad),updated_utc=stamp());save(meta_path,meta)
            used=sum(r['usage'].get('total_tokens',0) for r in requests);cached=sum((r['usage'].get('prompt_tokens_details') or {}).get('cached_tokens',0) for r in requests)
            print(f'[review {len(ad):03}/150] '+','.join(ad[k]['category'] for k in keys)+f' | H={len(hd)} tokens={used} cached={cached}',flush=True)
    except (ConfigurationError,ServiceDeferred,InvalidPrediction) as error:
        meta.update(status='deferred',deferred_reason=str(error),claim_cases=len(hd),classified_cases=len(ad),updated_utc=stamp());save(meta_path,meta)
        print(f'Review checkpoint preserved: {type(error).__name__}: {error}',flush=True);return 2
    answers=complete_lines(private/'answers.jsonl')
    if len(answers)!=150 or set(hd)!=set(ids) or set(ad)!=set(ids):raise ValueError('Incomplete final cohort')
    export_final(out,private,generation,answers,hrows,arows,requests,meta)
    return 0

if __name__=='__main__':sys.exit(main())
