#!/usr/bin/env python3
"""Claim-review checkpoint runner for a completed, frozen cRAG generation run."""
import argparse,csv,json,sys,time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from claim_judge import build_claim_messages,judge_claims,validate_claims,CLAIM_PROMPT,CLAIM_SCHEMA
from groq_judge import InvalidPrediction,ConfigurationError,ServiceDeferred,MODEL
from run_quality import ROOT,context_hash,digest,load_lines,save,score_cached

def input_hash(case):return digest(json.dumps(build_claim_messages(case),ensure_ascii=False,sort_keys=True).encode())

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    out=args.out.resolve();gen_meta=json.loads((out/'metadata.json').read_text())
    private=ROOT/'data/evaluation/runs'/out.name;answer_path=private/'answers.jsonl';records=load_lines(answer_path)
    ids=gen_meta['signature']['sample_ids'];by_id={r['id']:r for r in records}
    if len(by_id)!=len(records) or set(by_id)!=set(ids):raise ValueError('Incomplete/duplicate frozen generation records')
    if any(r['status']!='ok' for r in records):raise ValueError('Generation failures need explicit separate review')
    signature={'answer_file_sha256':digest(answer_path.read_bytes()),'model':MODEL,'provider':'groq',
        'prompt_sha256':digest(CLAIM_PROMPT.encode()),'schema':CLAIM_SCHEMA,'max_completion_tokens':4096,
        'source_sha256':{name:digest((ROOT/name).read_bytes()) for name in ('bench/claim_judge.py','bench/groq_judge.py','bench/run_claim_review.py')}}
    meta_path=out/'claim-review-metadata.json'
    if meta_path.exists():
        meta=json.loads(meta_path.read_text())
        if meta['signature']!=signature:raise ValueError('Claim judge settings/source changed; preserve old ledger and start a separate run')
    else:
        meta={'signature':signature,'started_utc':datetime.now(timezone.utc).isoformat(),'prompt':CLAIM_PROMPT,'gold_answers_visible':False,
            'policy':'Exclude whole invalid ledgers, preserve failed output and reason; valid no-claim refusals are N/A, not excluded. No retries after invalid semantic output.'}
        save(meta_path,meta)
    path=private/'judgments.jsonl';previous=load_lines(path);judgments={a['id']:a for a in previous}
    if len(previous)!=len(judgments) or not set(judgments).issubset(by_id):raise ValueError('Duplicate/unknown judgment IDs')
    for key,a in judgments.items():
        case=by_id[key]
        if a['input_sha256']!=input_hash(case) or a['answer_sha256']!=digest(case['answer'].encode()) or a['context_sha256']!=context_hash(case):raise ValueError('Frozen judgment input differs')
        if a['status']=='ok':validate_claims(case,{k:a[k] for k in ('claims','no_claim_reason')})
    for i,key in enumerate(ids,1):
        if key in judgments:continue
        case=by_id[key];base={'id':key,'input_sha256':input_hash(case),'answer_sha256':digest(case['answer'].encode()),'context_sha256':context_hash(case), 'judge_model':MODEL,'judge_provider':'groq'}
        began=time.perf_counter()
        try:
            result,usage=judge_claims(case);a={**base,**result,'status':'ok','usage':usage}
        except InvalidPrediction as error:
            reason='invalid_span' if 'invalid_span:' in str(error) else 'invalid_evidence' if 'invalid_evidence:' in str(error) else 'invalid_output'
            a={**base,'claims':[],'no_claim_reason':'','status':'excluded','exclusion_reason':reason,'error':str(error), 'raw_invalid_output':error.content,'usage':error.usage}
        except (ConfigurationError,ServiceDeferred) as error:
            meta.update(status='deferred',completed_cases=len(judgments),deferred_reason=str(error));save(meta_path,meta)
            print(str(error),flush=True);return 2
        a['judge_elapsed_ms']=(time.perf_counter()-began)*1000
        with path.open('a',encoding='utf-8') as f:f.write(json.dumps(a,ensure_ascii=False)+'\n')
        judgments[key]=a
        print(f"[claim {i:02}/{len(ids)}] {key} {a['status']} claims={len(a['claims'])} {a.get('exclusion_reason','')}",flush=True)
        meta.update(completed_cases=len(judgments),status='running');save(meta_path,meta)
    usage={k:sum((a.get('usage',{}).get(k,0) or 0) for a in judgments.values()) for k in ('prompt_tokens','completion_tokens','total_tokens','retries')}
    meta.update(status='complete',completed_cases=len(judgments),usage=usage,completed_utc=datetime.now(timezone.utc).isoformat(),
        system_fingerprints=sorted({a['usage']['system_fingerprint'] for a in judgments.values() if a.get('usage',{}).get('system_fingerprint')}))
    save(meta_path,meta)
    score_cached(SimpleNamespace(out=out,samples=len(ids),seed=gen_meta['signature']['seed'],mode=gen_meta['signature']['mode'],model=gen_meta['signature']['model'],judgments=path,score_only=True))
    with (out/'claims.csv').open('w',encoding='utf-8',newline='') as f:
        fields=['id','claim_number','claim','span','label','reason','evidence'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for key in ids:
            for number,c in enumerate(judgments[key]['claims'],1):w.writerow({'id':key,'claim_number':number,**c,'evidence':json.dumps(c['evidence'],ensure_ascii=False)})
    save(out/'excluded-cases.json',[{'id':a['id'],'reason':a['exclusion_reason'],'error':a['error']} for a in judgments.values() if a['status']=='excluded'])
    return 0

if __name__=='__main__':sys.exit(main())
