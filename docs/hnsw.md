# Persistent HNSW

## Usage

```bash
make
export CRAG_EMBED_BACKEND=ollama
export CRAG_EMBED_MODEL=bge-m3
./crag index ./tests/manual/corpus --db /tmp/crag-hnsw-demo.db --workers 4
./crag query "How does CFS choose the next task?" --db /tmp/crag-hnsw-demo.db --search hnsw -k 3
./crag query "How does CFS choose the next task?" --db /tmp/crag-hnsw-demo.db --search hybrid-hnsw -k 3
```

`cosine`, `bm25`, and default `hybrid` keep their existing behavior. `hnsw`
returns approximate cosine hits; `hybrid-hnsw` fuses HNSW and BM25 by the
existing RRF rule. Generation confidence gating applies to cosine/HNSW, not
RRF scores. Approximate retrieval targets latency, not improved answer quality.

```python
with crag.Index("notes.db") as idx:
    idx.prepare_hnsw()  # maintenance, after add_many; optional lazy fallback
    hits = idx.search(vector=query, k=10, mode=crag.HNSW)
    hits = idx.search(vector=query, text="query words", mode=crag.HYBRID_HNSW)
```

C callers use `crag_db_prepare_hnsw`, `CRAG_MODE_HNSW` and
`CRAG_MODE_HYBRID_HNSW`. Existing enum values and result ownership are preserved.

## Graph and storage

`src/hnsw.c` implements layered greedy descent, base-layer beam search with
candidate min heap / retained max heap, visited stamps, diverse neighbor
selection, reciprocal insertion and bounded pruning. Adjacency lists are
arrays of node slots per level, not pointer-linked lists. Vectors are stored
once in `chunks`; graph rows store no duplicate vectors.

Defaults are internal: M=16, efConstruction=200, efSearch=max(128, requested
candidate count), base degree 32, upper degree 16. Hybrid requests
max(4*K,20) vector candidates, so efSearch covers its entire pool. Levels use
floor(-log(U)/log(M)), with a safety cap of 16. Fixed graph seed
0x9e3779b97f4a7c15 and sorted chunk-ID insertion make rebuilds reproducible
on the same platform. Equal distances break ties by insertion slot.

`hnsw_state` holds a chunk revision maintained by INSERT/DELETE/UPDATE
triggers. `hnsw_meta` records revision, format, dimension, entry, level and
node count. `hnsw_nodes` stores chunk ID, level and little-endian adjacency
BLOBs keyed by dimension/slot. The loader validates bounds, lengths, neighbor
degrees/layers and entry point; invalid formats/graphs rebuild from chunks.

Changes to chunks mark the graph stale transactionally. File bookkeeping does
not. `index` and `import` prepare it after committing chunks; an unchanged run
does not rebuild. Old databases or interrupted indexing can require a rebuild
on their first HNSW query. Library writers can call explicit preparation to
keep that maintenance off the query path. Each HNSW operation uses a SQLite
savepoint; revision checks, rebuild, vector fetch and text reads share one
snapshot. A failed rebuild never commits a current revision. Revisions also
catch changes by other connections and transaction rollback, preventing stale
links from resolving to reused chunk IDs.

On query, only graph adjacency is loaded eagerly. Vectors along the traversal
are fetched by chunk ID using a prepared statement and cached until close or
invalidation. This avoids reading every vector for every CLI invocation, but
still requires O(N*M) graph loading per fresh process. Broad query workloads
can eventually cache all vectors. Full rebuild requires vectors and graph in
RAM. No claim of universal speedup or reduced memory is made.

## Reproduce and plot

```bash
make bench/bench_hnsw
python3 bench/run_hnsw.py --out docs/benchmarks/my-hnsw-run \
  --sizes 1000 10000 30000 --dim 1024 --queries 50 --k 10 --trials 3
```

The driver uses deterministic **synthetic** vectors, both 64-cluster data
with added noise and isotropic uniform random data. Queries are independently
generated held-out vectors. These are engine benchmarks, not a real corpus
retrieval-quality or answer-quality evaluation. Each method/trial gets a
fresh process; methods alternate order across trials and use one pinned CPU.

- `queries.csv`: distribution, N, dimension, K, trial, method, query index,
  first/warm phase, latency in ms, Recall@K, overlap, returned IDs and exact IDs.
- `runs.csv`: open time, first search, open+first search, warm P50/P95,
  mean Recall@K, RSS after open/first/final, executable peak RSS (Linux VmHWM, KiB),
  graph and vector-cache allocation bytes, query hash.
- `metadata.json`: arguments, timestamps, CPU/OS/compiler, git state, source
  and executable SHA256, corpus/vector hashes, graph construction time,
  construction peak memory, database size and metric definitions.

Recall@K = |returned IDs intersect exact Top-K IDs| / min(K,N). Exact is the
reference on the identical stored vectors. Query timers include graph/vector
loading and result materialization; query vector generation, embedding, LLM
and process spawn are excluded. The first query pays loading costs. Warm
statistics exclude query 0, although a lazy vector cache may continue growing.
Processes use a warmed OS page cache; **these are not disk-cold measurements**.
Construction and reference-search memory do not contaminate HNSW query RSS.
VmHWM is used instead of ru_maxrss, which can retain the Python launcher's
pre-exec memory high-water mark on Linux.

For plots, group by distribution/N/method: mean Recall@K, median per-trial
warm P50, median open+first latency, median peak RSS. Keep first and warm
latency on separate charts. Retain trial/raw rows to show variability.

The measured run is stored under `docs/benchmarks/hnsw-2026-12-05/`.

References: [HNSW paper, Algorithms 1–4](https://arxiv.org/abs/1603.09320),
[SQLite savepoints](https://www.sqlite.org/lang_savepoint.html).

## Measured results (2026-12-05)

Synthetic 1024-dimensional vectors, K=10, 50 unique held-out queries per distribution/size, three timing trials. Values below are medians across trials. Repeated trials reuse the queries; they do not increase the number of unique recall probes.

| Distribution | N | Method | Recall@10 | Warm P50 ms | Open + first ms | Peak MiB |
|---|---:|---|---:|---:|---:|---:|
| clustered | 1000 | exact | 1.000 | 0.145 | 3.640 | 15.71 |
| clustered | 1000 | hnsw | 1.000 | 0.190 | 5.147 | 16.05 |
| clustered | 10000 | exact | 1.000 | 2.945 | 40.335 | 51.54 |
| clustered | 10000 | hnsw | 1.000 | 1.115 | 9.603 | 50.59 |
| clustered | 30000 | exact | 1.000 | 9.773 | 161.249 | 129.80 |
| clustered | 30000 | hnsw | 1.000 | 2.351 | 23.698 | 111.75 |
| isotropic | 1000 | exact | 1.000 | 0.141 | 3.993 | 15.80 |
| isotropic | 1000 | hnsw | 0.992 | 0.274 | 6.468 | 16.10 |
| isotropic | 10000 | exact | 1.000 | 3.303 | 60.886 | 51.55 |
| isotropic | 10000 | hnsw | 0.454 | 1.389 | 21.451 | 53.32 |
| isotropic | 30000 | exact | 1.000 | 10.046 | 111.734 | 129.77 |
| isotropic | 30000 | hnsw | 0.296 | 2.601 | 58.708 | 134.40 |

Clustered vectors reach full recall on this synthetic probe. Isotropic high-dimensional vectors are much harder: at N=30000 this default reaches only 0.296 Recall@10. This is a measured limitation, not a recommended quality setting for arbitrary corpora. Validate and tune the internal search/build defaults on the intended embeddings before adopting approximate retrieval. Small-N HNSW can be slower; peak memory can exceed exact after broad queries populate the lazy cache.
