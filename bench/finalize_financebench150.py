"""Offline finalization of the frozen150-case generator and two independent ledgers."""
import argparse,csv,json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from run_quality import ROOT,load_lines,save,digest,context_hash,score_cached,DATASET_SHA256

def attach_classifications(summary,answers,rows):
    by={r['id']:r for r in answers};classes={r['id']:r for r in rows}
    if len(by)!=len(answers) or len(classes)!=len(rows) or set(by)!=set(classes):raise ValueError('Missing/duplicate/unknown correctness judgments')
    for key,c in classes.items():
        a=by[key]
        if c['answer_sha256']!=digest(a['answer'].encode()) or c['context_sha256']!=context_hash(a):raise ValueError('Correctness judgment differs from frozen answer/context')
        if c['category'] not in ('correct','incorrect','failed_to_answer') or not c.get('reason'):raise ValueError('Invalid correctness classification')
    n=len(answers);counts=Counter(r['category'] for r in rows)
    summary['answer_classification']={'total':n,'graded':n,'ungraded':0,**{k:counts[k] for k in ('correct','incorrect','failed_to_answer')},
        'accuracy':counts['correct']/n if n else None,'method':'Codex-assisted independent reference adjudication; no human-expert verification',
        'human_review_recommended':sum(bool(r.get('manual_review_recommended')) for r in rows)}
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args();out=args.out.resolve()
    meta=json.loads((out/'metadata.json').read_text());d=ROOT/'data/evaluation/runs'/out.name
    answers=load_lines(d/'answers.jsonl');rows=load_lines(d/'codex-classifications.jsonl');reference_path=ROOT/'data/evaluation/financebench/financebench_open_source.jsonl'
    if digest(reference_path.read_bytes())!=DATASET_SHA256:raise ValueError('Official data checksum mismatch')
    refs={r['financebench_id']:r for r in load_lines(reference_path)}
    if len(answers)!=150 or {r['id'] for r in answers}!=set(refs):raise ValueError('Need all public150 cases')
    for c in rows:
        q=refs[c['id']]
        expected=digest(json.dumps({'answer':q['answer'],'justification':q.get('justification')},sort_keys=True,ensure_ascii=False).encode())
        if c['reference_sha256']!=expected:raise ValueError('Reference judgment hash mismatch')
    checked=attach_classifications({},answers,rows)['answer_classification']
    summary=score_cached(SimpleNamespace(out=out,samples=150,seed=meta['signature']['seed'],mode=meta['signature']['mode'],model=meta['signature']['model'],
        judgments=d/'claims-v2/judgments.jsonl',score_only=True))
    summary['answer_classification']=checked
    summary['classification_source_sha256']=digest((d/'codex-classifications.jsonl').read_bytes())
    save(out/'summary.json',summary);save(out/'classification-summary.json',checked)
    by={r['id']:r for r in rows}
    with (out/'cases.csv').open(encoding='utf-8',newline='') as f:table=list(csv.DictReader(f))
    for row in table:
        c=by[row['id']];row.update(answer_category=c['category'],answer_category_reason=c['reason'],manual_review_recommended=c.get('manual_review_recommended',''))
    with (out/'cases.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(table[0]));w.writeheader();w.writerows(table)
    print(json.dumps({'answer_classification':checked,'hallucination':summary['hallucination']},indent=2))

if __name__=='__main__':main()
