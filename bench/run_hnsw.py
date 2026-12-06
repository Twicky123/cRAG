#!/usr/bin/env python3
"""Save chart-ready raw measurements. No third-party Python dependencies.

python3 bench/run_hnsw.py --out docs/benchmarks/hnsw-2026-12-05
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parent.parent
BIN=ROOT/"bench/bench_hnsw"

def command(args):
    return subprocess.run(args,cwd=ROOT,text=True,capture_output=True,check=True).stdout.strip()

def quantile(values,p):
    ordered=sorted(values)
    return ordered[min(len(ordered)-1,max(0,int((len(ordered)-1)*p)))]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--sizes",type=int,nargs="+",default=[1000,10000,30000])
    parser.add_argument("--dim",type=int,default=1024)
    parser.add_argument("--queries",type=int,default=50)
    parser.add_argument("--k",type=int,default=10)
    parser.add_argument("--trials",type=int,default=3)
    parser.add_argument("--seed",type=int,default=20261205)
    parser.add_argument("--distributions",nargs="+",choices=["clustered","isotropic"],default=["clustered","isotropic"])
    args=parser.parse_args()
    if min(args.sizes)<args.k or args.queries<2 or args.trials<1:
        parser.error("sizes >= K; queries >= 2; trials >= 1")
    args.out.mkdir(parents=True,exist_ok=True)
    if any((args.out/name).exists() for name in ["queries.csv","runs.csv","metadata.json"]):
        parser.error("output already contains measurements; use a new directory")
    cpu=min(os.sched_getaffinity(0))
    # Children inherit affinity. One CPU, sequential methods, no concurrent trials.
    os.sched_setaffinity(0,{cpu})
    sources=["src/hnsw.c","src/store_hnsw.c","src/store.c","src/search.c","include/hnsw.h","bench/bench_hnsw.c","bench/run_hnsw.py","Makefile"]
    meta={"schema_version":1,"started_utc":datetime.now(timezone.utc).isoformat(),
          "arguments":{k:str(v) if isinstance(v,Path) else v for k,v in vars(args).items()},
          "platform":platform.platform(),"cpuinfo":Path("/proc/cpuinfo").read_text().split("\n\n")[0],
          "pinned_cpu":cpu,"compiler":command(["cc","--version"]).splitlines()[0],
          "git_head":command(["git","rev-parse","HEAD"]),"git_status":command(["git","status","--short"]),
          "source_sha256":{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources},
          "binary_sha256":hashlib.sha256(BIN.read_bytes()).hexdigest(),
          "parameters":{"M":16,"efConstruction":200,"efSearch":"max(128,K)","seed":"fixed graph seed 0x9e3779b97f4a7c15"},
          "definitions":{"recall":"intersection(method IDs, exact IDs) / min(K,N)",
                         "warm":"query indices 1..queries-1; same process, vector cache may keep growing",
                         "first_total_ms":"open_ms + first query; fresh process, warmed OS page cache; not disk-cold",
                         "memory":"Linux /proc/self/status VmRSS and VmHWM in KiB; separate process per method/trial; build, exact ground truth and pre-exec launcher excluded from HNSW RSS",
                         "timing":"engine only incl. result materialization, excludes embedding, LLM and process-spawn time",
                         "synthetic":"independent held-out queries; clustered=64 centers + uniform noise*0.3; isotropic=uniform[-1,1)"},
          "builds":[]}
    def save_meta():
        (args.out/"metadata.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False)+"\n")
    def run(mode,db,n,kind,trial):
        out=command([str(BIN),mode,str(db),str(n),str(args.dim),str(args.queries),str(args.k),kind,str(args.seed),str(trial)])
        return [json.loads(line) for line in out.splitlines()]
    qfields=["distribution","n","dim","k","trial","method","query","phase","latency_ms","recall_at_k","overlap","ids","exact_ids"]
    rfields=["distribution","n","dim","k","trial","method","open_ms","first_search_ms","first_total_ms","warm_p50_ms","warm_p95_ms","mean_recall_at_k","rss_after_open_kib","rss_after_first_kib","rss_final_kib","peak_rss_kib","graph_bytes","vector_cache_bytes","query_hash"]
    save_meta()
    with (args.out/"queries.csv").open("w",newline="") as qf,(args.out/"runs.csv").open("w",newline="") as rf:
        qw=csv.DictWriter(qf,fieldnames=qfields);qw.writeheader()
        rw=csv.DictWriter(rf,fieldnames=rfields);rw.writeheader()
        with tempfile.TemporaryDirectory(prefix="crag-hnsw-bench-") as tmp:
            for kind in args.distributions:
                for n in args.sizes:
                    db=Path(tmp)/f"{kind}-{n}.db"
                    print(f"building {kind} N={n} dim={args.dim}",flush=True)
                    build=run("build",db,n,kind,0)[0]
                    build.update(distribution=kind,n=n,dim=args.dim,db_bytes=db.stat().st_size)
                    with db.open("rb") as f:
                        build["database_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
                    meta["builds"].append(build);save_meta()
                    reference=None;query_hash=None
                    for trial in range(args.trials):
                        methods=["exact","hnsw"] if trial%2==0 else ["hnsw","exact"]
                        for method in methods:
                            records=run(method,db,n,kind,trial)
                            qs=[r for r in records if r["event"]=="query"]
                            stats=next(r for r in records if r["event"]=="run")
                            if reference is None:
                                assert method=="exact"
                                reference=[q["ids"] for q in qs];query_hash=stats["query_hash"]
                            assert stats["query_hash"]==query_hash and len(qs)==args.queries
                            base=dict(distribution=kind,n=n,dim=args.dim,k=args.k,trial=trial,method=method)
                            recalls=[]
                            for q,exact in zip(qs,reference):
                                overlap=len(set(q["ids"]) & set(exact));recall=overlap/min(args.k,n)
                                assert len(q["ids"])==len(set(q["ids"]))
                                if method=="exact": assert q["ids"]==exact
                                recalls.append(recall)
                                qw.writerow(dict(base,query=q["query"],phase="first" if q["query"]==0 else "warm",
                                                 latency_ms=q["latency_ms"],recall_at_k=recall,overlap=overlap,
                                                 ids=json.dumps(q["ids"]),exact_ids=json.dumps(exact)))
                            warm=[q["latency_ms"] for q in qs[1:]]
                            stats.pop("event")
                            rw.writerow(dict(base,**stats,first_search_ms=qs[0]["latency_ms"],
                                             first_total_ms=stats["open_ms"]+qs[0]["latency_ms"],
                                             warm_p50_ms=statistics.median(warm),warm_p95_ms=quantile(warm,.95),
                                             mean_recall_at_k=statistics.mean(recalls)))
                            qf.flush();rf.flush()
                            print(f"  trial={trial} {method}: recall={statistics.mean(recalls):.3f} warm_p50={statistics.median(warm):.3f}ms first_total={stats['open_ms']+qs[0]['latency_ms']:.3f}ms",flush=True)
    meta["completed_utc"]=datetime.now(timezone.utc).isoformat();save_meta()

if __name__=="__main__":
    main()
