#ifndef CRAG_HNSW_H
#define CRAG_HNSW_H

#include <stdint.h>
#include <stddef.h>

#define HNSW_M 16
#define HNSW_EF_CONSTRUCTION 200
#define HNSW_EF_SEARCH 128
#define HNSW_LEVEL_MAX 16
#define HNSW_STRIDE (2 * HNSW_M + 1)
/* Bump when changing graph layout, degree limits or construction semantics. */
#define HNSW_FORMAT 1

/* Internal graph contract. Vectors are owned, loaded at most once per graph
 * handle; loader fills dim floats for a chunk id, returning 0 or -1. */
typedef int (*hnsw_loader_t)(void *ctx, int id, float *out);
typedef struct {
    int id, level;
    int *links;                 /* (level+1) blocks: count, then slot indices */
    float *vec, norm;
} hnsw_node_t;

typedef struct {
    int n, capacity, dim, entry, max_level;
    hnsw_node_t *nodes;
    uint32_t *visited, stamp;
    uint64_t rng;
    hnsw_loader_t loader;
    void *loader_ctx;
    int failed;
    size_t vector_bytes;
} hnsw_t;

hnsw_t *hnsw_new(int capacity, int dim, hnsw_loader_t loader, void *ctx);
void hnsw_free(hnsw_t *g);
int *hnsw_links(hnsw_t *g, int slot, int layer);
int hnsw_add(hnsw_t *g, int chunk_id, const float *vec);
/* Returns <=k chunk ids, scores descending, or -1. Never returns slots. */
int hnsw_search(hnsw_t *g, const float *q, int k, int *ids, float *scores);

#endif
