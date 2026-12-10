#!/usr/bin/env python3
"""H-only GPT-OSS review; correctness is independently reviewed in a separate ledger."""
import argparse,csv,json,sys,time
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace
from financebench_claim_ids import H_PROMPT as PROMPT,H_SCHEMA as SCHEMA,build_h_messages,validate_h_batch,resolve_claims
from groq_judge import groq_completion,MODEL,InvalidPrediction,ServiceDeferred,ConfigurationError
from run_quality import ROOT,load_lines,save,digest,context_hash,score_cached,DATASET_SHA256

def append(path,row):
    with path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
def stamp():return datetime.now(timezone.utc).isoformat()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args();out=args.out.resolve()
    generation=json.loads((out/'metadata.json').read_text());ids=generation['signature']['sample_ids'];rawbase=ROOT/'data/evaluation/runs'/out.name;private=rawbase/'claims-v2';private.mkdir(exist_ok=True)
    cases=load_lines(rawbase/'answers.jsonl');by_id={c['id']:c for c in cases}
    data=ROOT/'data/evaluation/financebench/financebench_open_source.jsonl'
    if digest(data.read_bytes())!=DATASET_SHA256:raise ValueError('Official reference checksum mismatch')
    references={q['financebench_id']:q for q in load_lines(data)}
    if len(cases)!=150 or len(by_id)!=150 or set(ids)!=set(by_id) or set(ids)!=set(references):raise ValueError('Need all150 frozen answers')
    for c in cases:
        if c['status']!='ok' or c['question']!=references[c['id']]['question']:raise ValueError('Invalid generated case')
    sig={'generation':generation['signature'],'model':MODEL,'prompt':PROMPT,'schema':SCHEMA,'batch_size':2,'max_completion_tokens':3072,
        'code_sha256':{s:digest((ROOT/s).read_bytes()) for s in ('bench/financebench_claim_ids.py','bench/financebench_judge.py','bench/run_financebench_claims.py','bench/groq_judge.py')}}
    path=out/'claims-review-v2-metadata.json'
    if path.exists():
        meta=json.loads(path.read_text())
        if meta['signature']!=sig:raise ValueError('Claims protocol changed')
    else:meta={'signature':sig,'started_utc':stamp(),'status':'running','classification_judge':'Codex-assisted separate reference review; no human expert'}
    request_path=private/'review-requests.jsonl';requests=load_lines(request_path);cache={r['key']:r for r in requests}
    ledger=private/'judgments.jsonl';rows=load_lines(ledger);done={a['id']:a for a in rows}
    if len(cache)!=len(requests) or len(done)!=len(rows):raise ValueError('Duplicate checkpoint')
    try:
        for offset in range(0,150,2):
            keys=ids[offset:offset+2];batch=[by_id[k] for k in keys];messages=build_h_messages(batch);ih=digest(json.dumps(messages,ensure_ascii=False).encode());key=f'H-{offset//2:03}'
            if key in cache:
                request=cache[key]
                if request['input_sha256']!=ih:raise ValueError('Frozen H request differs')
                result=validate_h_batch(request['result'],keys)
            else:
                began=time.perf_counter()
                try:result,usage=groq_completion(messages,lambda r:validate_h_batch(r,keys),schema=SCHEMA,max_completion_tokens=3072)
                except InvalidPrediction as error:
                    append(private/'invalid-review-requests.jsonl',{'key':key,'input_sha256':ih,'error':str(error),'raw_invalid_output':error.content,'usage':error.usage});raise
                request={'key':key,'phase':'H','ids':keys,'input_sha256':ih,'result':result,'usage':usage,'elapsed_ms':(time.perf_counter()-began)*1000,'completed_utc':stamp()}
                append(request_path,request);cache[key]=request;requests.append(request)
            results={r['id']:r for r in result['results']}
            for c in batch:
                if c['id'] in done:
                    old=done[c['id']]
                    if old['answer_sha256']!=digest(c['answer'].encode()) or old['context_sha256']!=context_hash(c):raise ValueError('Frozen H answer/context differs')
                    continue
                base={'id':c['id'],'answer_sha256':digest(c['answer'].encode()),'context_sha256':context_hash(c),'judge_model':MODEL,'judge_provider':'groq','request_key':key}
                try:a={**base,**resolve_claims(c,results[c['id']]),'status':'ok'}
                except ValueError as error:
                    reason='invalid_span' if 'invalid_span' in str(error) else 'invalid_evidence' if 'invalid_evidence' in str(error) else 'invalid_output'
                    a={**base,'claims':[],'no_claim_reason':'','status':'excluded','exclusion_reason':reason,'error':str(error),'raw_invalid_output':json.dumps(results[c['id']],ensure_ascii=False)}
                append(ledger,a);rows.append(a);done[c['id']]=a
            hrequests=[r for r in requests if r['phase']=='H'];usage={k:sum(r['usage'].get(k,0) or 0 for r in hrequests) for k in ('prompt_tokens','completion_tokens','total_tokens','retries')}
            meta.update(status='running',completed_cases=len(done),usage=usage,updated_utc=stamp());save(path,meta)
            print(f'[H {len(done):03}/150] tokens={usage["total_tokens"]} valid={sum(a["status"]=="ok" for a in rows)}',flush=True)
    except (ConfigurationError,ServiceDeferred,InvalidPrediction) as error:
        meta.update(status='deferred',deferred_reason=str(error),completed_cases=len(done),updated_utc=stamp());save(path,meta)
        print(f'Claims checkpoint preserved: {type(error).__name__}: {error}',flush=True);return 2
    score_cached(SimpleNamespace(out=out,samples=150,seed=generation['signature']['seed'],mode=generation['signature']['mode'],model=generation['signature']['model'],judgments=ledger,score_only=True))
    with (out/'claims.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['id','claim_number','claim','span','label','reason','evidence']);w.writeheader()
        for a in rows:
            for n,c in enumerate(a['claims'],1):w.writerow({'id':a['id'],'claim_number':n,**c,'evidence':json.dumps(c['evidence'],ensure_ascii=False)})
    meta.update(status='complete',completed_utc=stamp());meta.pop('deferred_reason',None);save(path,meta)
    save(out/'excluded-cases.json',[{'id':a['id'],'reason':a['exclusion_reason'],'error':a['error']} for a in rows if a['status']=='excluded'])
    print('All150 claim reviews complete; correctness ledger remains independent.',flush=True);return 0

if __name__=='__main__':sys.exit(main())
