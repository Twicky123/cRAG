#!/usr/bin/env python3
"""Evaluate production cRAG on a fixed FinanceBench sample; local Ollama only.

Generation: python3 bench/run_quality.py --samples 50 --out docs/benchmarks/quality-run
Finalize claim metrics after independent review:
python3 bench/run_quality.py --out docs/benchmarks/quality-run --judgments PATH --score-only
"""
import argparse,csv,hashlib,http.cookiejar,json,os,random,resource,shutil,sqlite3,subprocess,sys,threading,time,urllib.request
from collections import Counter
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from quality_metrics import answer_scores,macro_scores,percentile,hallucination_summary,validate_annotation

ROOT=Path(__file__).resolve().parent.parent
DATASET_URL='https://raw.githubusercontent.com/patronus-ai/financebench/main/data/financebench_open_source.jsonl'
DATASET_SHA256='a5a2aa673e573e55675fc3c0f9aa38c1cf59d2abc91edb077534f71f10a71877'
TOKENIZER='English lexical multiset; NFKC/casefold; strip S/A citations; preserve signed decimals/currency/percent; normalize thousands and decimal zeroes'

def digest(value):return hashlib.sha256(value).hexdigest()
def save(path,data):
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');temp.replace(path)
def context_hash(case):return digest(json.dumps({'question':case['question'],'sources':case['sources']},sort_keys=True,ensure_ascii=False).encode())
def load_lines(path):return [json.loads(l) for l in path.read_text(encoding='utf-8-sig').splitlines() if l.strip()] if path.exists() else []
def fiqa_state():
    db=ROOT/'data/fiqa/fiqa-bge-m3.db'
    if not db.exists():return None
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:
        return {'files':c.execute('SELECT count(*) FROM files').fetchone()[0],
                'chunks':c.execute('SELECT count(*) FROM chunks').fetchone()[0],
                'hnsw_revision':c.execute('SELECT revision FROM hnsw_state').fetchone()[0]}

def prepare():
    folder=ROOT/'data/evaluation/financebench';folder.mkdir(parents=True,exist_ok=True)
    dataset=folder/'financebench_open_source.jsonl'
    if not dataset.exists():
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(DATASET_URL,timeout=60) as r:raw=r.read(8_000_001)
        if len(raw)>8_000_000 or digest(raw)!=DATASET_SHA256:raise ValueError('Dataset checksum differs; review the upstream dataset before evaluation')
        dataset.write_bytes(raw)
    if digest(dataset.read_bytes())!=DATASET_SHA256:raise ValueError('Cached FinanceBench dataset checksum mismatch')
    rows=load_lines(dataset)
    if len(rows)!=150 or len({r['financebench_id'] for r in rows})!=150:raise ValueError('Unexpected FinanceBench records')
    corpus=folder/'corpus';corpus.mkdir(exist_ok=True);pages={}
    for row in rows:
        for evidence in row['evidence']:
            name=evidence.get('doc_name',evidence.get('evidence_doc_name',row['doc_name']));page=evidence['evidence_page_num']
            if not all(c.isalnum() or c in '_-.' for c in name):raise ValueError('Unsafe public report name')
            text=evidence.get('evidence_text_full_page') or evidence['evidence_text'];key=(name,page)
            if key not in pages or len(text)>len(pages[key]):pages[key]=text
    for (name,page),text in pages.items():
        (corpus/f'{name}_p{page+1:04d}.txt').write_text(f'Company financial report: {name}\nReport page: {page+1}\n\n{text}',encoding='utf-8')
    db=folder/'financebench.db'
    if not db.exists():
        if not (ROOT/'crag').exists():subprocess.run(['make'],cwd=ROOT,check=True)
        env={k:v for k,v in os.environ.items() if not k.startswith(('CRAG_','CURL_')) and not k.upper().endswith('_PROXY') and k!='LLAMA_CLOUD_API_KEY'}
        env.update(CRAG_EMBED_BACKEND='ollama',CRAG_EMBED_MODEL='bge-m3',CRAG_EMBED_URL='http://127.0.0.1:11434/api/embeddings')
        subprocess.run([str(ROOT/'crag'),'index',str(corpus),'--ext','txt','--db',str(db),'--workers','4'],cwd=ROOT,env=env,check=True)
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:chunks=c.execute('SELECT count(*) FROM chunks').fetchone()[0]
    return rows,db,{'question_pool':150,'published_evidence_pages':len(pages),'indexed_chunks':chunks,'database':str(db),
                   'scope':'deduplicated published annotated evidence pages; not full reports and not production FiQA'}

def sample(rows,n,seed):
    if not 1<=n<=len(rows):raise ValueError('samples must be 1..150')
    rng=random.Random(seed);kinds=sorted({r['question_type'] for r in rows});selected=[]
    for i,kind in enumerate(kinds):
        group=[r for r in rows if r['question_type']==kind];rng.shuffle(group)
        selected.extend(group[:n//len(kinds)+(i<n%len(kinds))])
    rng.shuffle(selected);return selected

class NoAttachments:
    def context(self,owner,ids):
        if ids:raise ValueError('This evaluation does not use question attachments')
        return {'attachments':[],'sources':[]}

def evaluate(args,raw_dir,questions,db,metadata):
    sys.path.insert(0,str(ROOT/'web'))
    from server import Chat,Memory,Handler
    from memory_ranking import MemoryRanker
    from agents import HierarchicalAgents
    memory=Memory(raw_dir/'conversations.db')
    chat=Chat(SimpleNamespace(model=args.model,embed_model='bge-m3',db=db),memory)
    chat.memory_ranker=MemoryRanker(memory,chat.embed_memories,'bge-m3',.70)
    retrieve=chat.retrieve
    def named_retrieve(query,mode):
        sources=retrieve(query,mode)
        for source in sources:source['name']=source['name'].replace('FiQA ·','FinanceBench ·',1)
        return sources
    chat.retrieve=named_retrieve
    chat.agents=HierarchicalAgents(NoAttachments(),chat.ollama,chat.retrieve,chat.search_plan)
    http_server=ThreadingHTTPServer(('127.0.0.1',0),Handler);http_server.memory=memory;http_server.chat=chat
    thread=threading.Thread(target=http_server.serve_forever,daemon=True);thread.start()
    origin=f'http://127.0.0.1:{http_server.server_port}'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def api(route,body):
        req=urllib.request.Request(origin+route,json.dumps(body).encode(),{'Content-Type':'application/json','Origin':origin})
        with opener.open(req,timeout=180) as r:return json.load(r)
    answer_file=raw_dir/'answers.jsonl';records=load_lines(answer_file);by_id={r['id']:r for r in records}
    if len(by_id)!=len(records):raise ValueError('Duplicate checkpoint cases')
    try:
        chat.ollama([{'role':'user','content':'Reply with the word ready.'}],12)
        for i,q in enumerate(questions,1):
            if q['financebench_id'] in by_id:continue
            cid=api('/api/conversations',{})['id'];began=time.perf_counter()
            try:
                turn=api(f'/api/conversations/{cid}/turns',{'question':q['question'],'mode':args.mode})
                elapsed=(time.perf_counter()-began)*1000
                record={'id':q['financebench_id'],'question_type':q['question_type'],'question':q['question'],
                        'reference_answers':[q['answer']],'answer':turn['answer'],'sources':turn['sources'],
                        'query':turn['query'],'status':'ok','http_elapsed_ms':elapsed,
                        **{k:turn.get(k,0) for k in ('planning_ms','retrieval_ms','generation_ms','duration_ms')},
                        'memory_ranking':turn.get('memory_ranking',{})}
            except Exception as error:
                record={'id':q['financebench_id'],'question_type':q['question_type'],'question':q['question'],
                        'reference_answers':[q['answer']],'answer':'','sources':[],'status':'failed',
                        'http_elapsed_ms':(time.perf_counter()-began)*1000,'error':type(error).__name__}
            record['scores']=answer_scores(record['answer'],record['reference_answers'])
            with answer_file.open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
            by_id[record['id']]=record
            print(f"[{i:02}/{len(questions)}] {record['id']} {record['status']} P={record['scores']['precision']:.3f} R={record['scores']['recall']:.3f} F1={record['scores']['f1']:.3f} HTTP={record['http_elapsed_ms']:.0f}ms",flush=True)
            metadata.update(completed_cases=len(by_id));save(args.out/'metadata.json',metadata)
    finally:http_server.shutdown();http_server.server_close();thread.join()
    records=[by_id[q['financebench_id']] for q in questions if q['financebench_id'] in by_id]
    with (raw_dir/'review-packet.jsonl').open('w',encoding='utf-8') as f:
        for record in records:
            packet={k:record[k] for k in ('id','question','answer','sources','status')}
            packet.update(answer_sha256=digest(record['answer'].encode()),context_sha256=context_hash(record))
            f.write(json.dumps(packet,ensure_ascii=False)+'\n')
    return records

def export(args,records,raw_dir,metadata):
    annotations={};hall=None
    if args.judgments:
        for annotation in load_lines(args.judgments):
            if annotation['id'] in annotations:raise ValueError('Duplicate judgment')
            annotations[annotation['id']]=annotation
        expected={r['id'] for r in records}
        if not set(annotations).issubset(expected):raise ValueError('Unknown judgment IDs')
        if set(annotations)!=expected and not getattr(args,'allow_partial_judgments',False):raise ValueError('Every evaluated case needs a claim ledger, including refusals/failures')
        for record in records:
            if record['id'] not in annotations:
                annotations[record['id']]={'id':record['id'],'answer_sha256':digest(record['answer'].encode()),'context_sha256':context_hash(record),'status':'pending','pending_reason':'No completed judge request; checkpoint deferred','claims':[]}
        for record in records:
            annotation=annotations[record['id']]
            if annotation.get('answer_sha256')!=digest(record['answer'].encode()) or annotation.get('context_sha256')!=context_hash(record):raise ValueError('Judgment does not match generated answer/context')
            if annotation.get('status')=='pending':
                if not getattr(args,'allow_partial_judgments',False) or annotation.get('claims'):raise ValueError('Pending reviews need explicit partial mode')
            elif annotation.get('status')=='excluded':
                if annotation.get('claims') or not annotation.get('exclusion_reason'):raise ValueError('Excluded case must retain reason, with no scored claims')
            else:validate_annotation(record,annotation)
        hall=hallucination_summary(list(annotations.values()))
        judges=sorted({a.get('judge_model','legacy Codex-assisted') for a in annotations.values() if a.get('status')!='pending'})
        hall.update(annotation_method='Independent model-assisted adjudication: '+', '.join(judges)+'; no human expert verification',
                    denominator='All verifiable atomic claims in valid scored ledgers only; invalid span ledgers excluded as whole cases; no-claim refusals N/A',
                    definition='(unsupported + contradicted claims) / total verifiable claims',
                    visible_context='Latest question (Q) and actual retrieved snippets (S1..Sn); no gold answers or unseen full pages',
                    claim_policy='Distinct asserted factual definitions, corporate facts and numeric results. Exclude procedural requests, intentions, pure input-availability refusals and explicitly hypothetical example inputs. Company-specific conclusions presented as actual results remain factual claims.')
    fields=['id','question_type','status','tp','fp','fn','precision','recall','f1','http_elapsed_ms','planning_ms','retrieval_ms','generation_ms','duration_ms','claim_review_status','claim_review_exclusion','total_claims','unsupported_claims','contradicted_claims','hallucination_rate']
    with (args.out/'cases.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in records:
            row={k:r.get(k,'') for k in fields};row.update({k:r['scores'][k] for k in ('tp','fp','fn','precision','recall','f1')})
            if annotations:
                hs=hallucination_summary([annotations[r['id']]])
                ann=annotations[r['id']]
                row['claim_review_status']=ann.get('status','ok');row['claim_review_exclusion']=ann.get('exclusion_reason','')
                if row['claim_review_status'] not in ('excluded','pending'):row.update({k:hs[k] for k in ('total_claims','unsupported_claims','contradicted_claims','hallucination_rate')})
            w.writerow(row)
    elapsed=[r['http_elapsed_ms'] for r in records]
    previous_summary=json.loads((args.out/'summary.json').read_text()) if (args.out/'summary.json').exists() else {}
    runner_rss=(previous_summary.get('latency',{}).get('runner_peak_rss_mib') if args.score_only else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    summary={'schema_version':2,'status':('partial_claim_review' if hall['pending_cases'] else 'complete_with_exclusions' if hall['excluded_cases'] else 'complete') if hall is not None else 'generation_complete_claim_review_pending',
             'dataset':'FinanceBench public human-annotated sample','sample_size':len(records),'reference_pool':150,
             'question_types':dict(Counter(r['question_type'] for r in records)),'seed':args.seed,
             'routing_diagnostics':{'retrieval_executed':sum(r.get('query') is not None for r in records),'answers_with_retrieved_sources':sum(bool(r['sources']) for r in records),'retrieval_skipped':sum(r.get('query') is None for r in records)},
             'model':args.model,'retrieval_mode':args.mode,'accuracy':macro_scores([r['scores'] for r in records]),
             'latency':{'n':len(elapsed),'concurrency':1,'repeats_per_question':1,'failed_requests':sum(r['status']!='ok' for r in records),
                        'http_p90_ms':percentile(elapsed,.90),'http_p95_ms':percentile(elapsed,.95),'http_p99_ms':percentile(elapsed,.99),
                        'scope':'local HTTP round trip including route planning, query embedding, retrieval, generation, conversation save and JSON transfer; excludes UI rendering and corpus indexing',
                        'runner_peak_rss_mib':runner_rss,
                        'rss_scope':'evaluation Python/HTTP process only; Ollama RAM/VRAM and C subprocess peaks are not measured'},
             'hallucination':hall,'tokenization':TOKENIZER,'percentiles':'nearest rank ceil(p*N), one-based',
             'evaluation_corpus':metadata['corpus'],'private_audit_directory':str(raw_dir),
             'limitations':['Controlled published-evidence-page corpus, not full financial reports; not a FiQA answer-quality score.',
                            'Token overlap measures lexical agreement, not semantic or numeric correctness.',
                            'Claim labels are model-assisted decisions without human expert verification.'],
             'completed_utc':datetime.now(timezone.utc).isoformat()}
    save(args.out/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    return summary

def score_cached(args):
    """Score frozen predictions offline; never re-run generation or rebuild an index."""
    metadata_path=args.out/'metadata.json'
    metadata=json.loads(metadata_path.read_text());signature=metadata['signature']
    if (args.samples!=len(signature['sample_ids']) or args.seed!=signature['seed'] or
        args.mode!=signature['mode'] or args.model!=signature['model']):
        raise ValueError('Use the original sample/model/mode/seed when scoring a frozen run')
    dataset=ROOT/'data/evaluation/financebench/financebench_open_source.jsonl'
    if digest(dataset.read_bytes())!=DATASET_SHA256:raise ValueError('Official reference dataset checksum mismatch')
    references={q['financebench_id']:q for q in load_lines(dataset)}
    raw_dir=ROOT/'data/evaluation/runs'/args.out.name
    records=load_lines(raw_dir/'answers.jsonl');by_id={r['id']:r for r in records}
    if len(by_id)!=len(records) or set(by_id)!=set(signature['sample_ids']):raise ValueError('Missing or duplicate frozen predictions')
    records=[by_id[key] for key in signature['sample_ids']]
    for record in records:
        reference=references[record['id']]
        if record['question']!=reference['question'] or record['reference_answers']!=[reference['answer']]:
            raise ValueError('Cached question/reference differs from the official dataset')
        record['scores']=answer_scores(record['answer'],record['reference_answers'])
    metadata['scoring_source_sha256']={name:digest((ROOT/name).read_bytes()) for name in ('bench/quality_metrics.py','bench/run_quality.py')}
    save(metadata_path,metadata)
    return export(args,records,raw_dir,metadata)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--samples',type=int,default=50);p.add_argument('--seed',type=int,default=20261206)
    p.add_argument('--mode',choices=['hybrid-hnsw','hnsw','cosine','bm25'],default='hybrid-hnsw');p.add_argument('--model',default='qwen2.5:3b')
    p.add_argument('--judgments',type=Path);p.add_argument('--allow-partial-judgments',action='store_true',help='Explicitly export pending claim reviews without scoring them');p.add_argument('--score-only',action='store_true');args=p.parse_args()
    args.out=args.out.resolve();args.out.mkdir(parents=True,exist_ok=True)
    if args.score_only:
        score_cached(args);return
    before=fiqa_state();rows,db,corpus=prepare();questions=sample(rows,args.samples,args.seed)
    raw_dir=ROOT/'data/evaluation/runs'/args.out.name;raw_dir.mkdir(parents=True,exist_ok=True)
    paths=['web/server.py','web/agents.py','web/memory_ranking.py','web/system_prompt.txt','src/query.c','src/store_hnsw.c','src/hnsw.c','bench/quality_metrics.py','bench/run_quality.py']
    model_opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with model_opener.open('http://127.0.0.1:11434/api/tags',timeout=10) as response:
        model_digests={m['name']:m['digest'] for m in json.load(response)['models']}
    signature={'ollama_model_digests':model_digests,'dataset_sha256':DATASET_SHA256,'sample_ids':[r['financebench_id'] for r in questions],
               'mode':args.mode,'model':args.model,'seed':args.seed,'source_sha256':{s:digest((ROOT/s).read_bytes()) for s in paths}}
    metadata_path=args.out/'metadata.json'
    if metadata_path.exists():
        metadata=json.loads(metadata_path.read_text())
        if metadata['signature']!=signature:
            previous=json.loads(json.dumps(metadata['signature']));current=json.loads(json.dumps(signature))
            if args.score_only:
                for key in ('bench/quality_metrics.py','bench/run_quality.py'):
                    previous['source_sha256'].pop(key,None);current['source_sha256'].pop(key,None)
            if previous!=current:raise ValueError('Generation settings/source changed; choose a new output directory')
    else:
        metadata={'started_utc':datetime.now(timezone.utc).isoformat(),'signature':signature,'corpus':corpus,
                  'model_settings':{'temperature':0,'num_ctx':8192,'num_predict':420,'embed_model':'bge-m3','top_chunks':3,'source_char_limit':1150},
                  'source_display_adapter':'FiQA prefix renamed to FinanceBench for the isolated evaluation; retrieval and generation code unchanged',
                  'dataset_url':DATASET_URL,'fiqa_before':before,'tokenizer':TOKENIZER}
        save(metadata_path,metadata)
    records=load_lines(raw_dir/'answers.jsonl') if args.score_only else evaluate(args,raw_dir,questions,db,metadata)
    if len(records)!=len(questions):raise ValueError('Not all selected questions have results')
    assert fiqa_state()==before,'Production FiQA changed during evaluation'
    metadata.update(fiqa_after=fiqa_state(),completed_cases=len(records),scoring_source_sha256={s:digest((ROOT/s).read_bytes()) for s in ('bench/quality_metrics.py','bench/run_quality.py')});save(metadata_path,metadata)
    export(args,records,raw_dir,metadata)

if __name__=='__main__':main()
