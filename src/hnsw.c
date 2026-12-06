/* HNSW Algorithms 1-4, Malkov/Yashunin, arXiv:1603.09320.
 * Fixed local RNG; no process-global rand(). Keep pruned candidates as
 * nearest-neighbour fill when diversity selection leaves spare links. */
#include "hnsw.h"
#include "crag.h"
#include "search.h"
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <limits.h>

typedef struct { int slot; float distance; } candidate_t;
typedef struct { candidate_t *a; int n, cap, worst_first; } heap_t;

static int better(candidate_t a, candidate_t b) {
    return a.distance < b.distance || (a.distance == b.distance && a.slot < b.slot);
}
static int precedes(const heap_t *h, candidate_t a, candidate_t b) {
    return h->worst_first ? better(b,a) : better(a,b);
}
static int push(heap_t *h, candidate_t x) {
    if (h->n == h->cap) {
        if (h->cap > INT_MAX/2) return -1;
        int cap = h->cap ? h->cap*2 : 64;
        candidate_t *a = realloc(h->a,(size_t)cap*sizeof *a);
        if (!a) return -1;
        h->a=a; h->cap=cap;
    }
    int i=h->n++;
    while(i && precedes(h,x,h->a[(i-1)/2])) { h->a[i]=h->a[(i-1)/2]; i=(i-1)/2; }
    h->a[i]=x;
    return 0;
}
static candidate_t pop(heap_t *h) {
    candidate_t out=h->a[0], x=h->a[--h->n];
    int i=0;
    while(i*2+1<h->n) {
        int c=i*2+1;
        if(c+1<h->n && precedes(h,h->a[c+1],h->a[c])) c++;
        if(!precedes(h,h->a[c],x)) break;
        h->a[i]=h->a[c]; i=c;
    }
    if(h->n) h->a[i]=x;
    return out;
}
static int compare(const void *a,const void *b) {
    candidate_t x=*(const candidate_t *)a,y=*(const candidate_t *)b;
    return better(x,y) ? -1 : better(y,x);
}
static int finite_vector(const float *v,int dim) {
    if(!v) return 0;
    for(int d=0;d<dim;d++) if(!isfinite(v[d])) return 0;
    return 1;
}
static float vector_norm(const float *v,int dim) {
    float dot,norm; search_dot_norm(v,v,dim,&dot,&norm);
    return sqrtf(norm);
}
static float *vector(hnsw_t *g,int slot) {
    hnsw_node_t *n=&g->nodes[slot];
    if(!n->vec) {
        float *v=malloc((size_t)g->dim*sizeof *v);
        if(!v || !g->loader || g->loader(g->loader_ctx,n->id,v)!=0 ||
           !finite_vector(v,g->dim)) { free(v);g->failed=1;return NULL; }
        n->norm=vector_norm(v,g->dim);
        if(!isfinite(n->norm)) { free(v);g->failed=1;return NULL; }
        n->vec=v;g->vector_bytes+=(size_t)g->dim*sizeof *v;
    }
    return n->vec;
}
static float distance(hnsw_t *g,const float *q,float norm,int slot) {
    const float *v=vector(g,slot);
    return v ? 1.0f-search_dot(q,v,g->dim)/(norm*g->nodes[slot].norm+1e-9f) : INFINITY;
}
int *hnsw_links(hnsw_t *g,int slot,int layer) {
    return g->nodes[slot].links+(size_t)layer*HNSW_STRIDE;
}
hnsw_t *hnsw_new(int capacity,int dim,hnsw_loader_t loader,void *ctx) {
    if(capacity<0 || dim<=0 || dim>CRAG_EMBED_DIM_MAX) return NULL;
    hnsw_t *g=calloc(1,sizeof *g);
    if(!g) return NULL;
    g->capacity=capacity;g->dim=dim;g->entry=-1;g->max_level=-1;
    g->rng=UINT64_C(0x9e3779b97f4a7c15);g->loader=loader;g->loader_ctx=ctx;
    g->nodes=calloc((size_t)(capacity ? capacity : 1),sizeof *g->nodes);
    g->visited=calloc((size_t)(capacity ? capacity : 1),sizeof *g->visited);
    if(!g->nodes || !g->visited) { hnsw_free(g);return NULL; }
    return g;
}
void hnsw_free(hnsw_t *g) {
    if(!g) return;
    if(g->nodes) for(int i=0;i<g->capacity;i++) { free(g->nodes[i].links);free(g->nodes[i].vec); }
    free(g->nodes);free(g->visited);free(g);
}
static int random_level(hnsw_t *g) {
    g->rng^=g->rng>>12;g->rng^=g->rng<<25;g->rng^=g->rng>>27;
    uint64_t r=g->rng*UINT64_C(2685821657736338717);
    double u=((double)(r>>11)+1.0)/9007199254740993.0;
    int l=(int)(-log(u)/log((double)HNSW_M));
    return l>HNSW_LEVEL_MAX ? HNSW_LEVEL_MAX : l;
}
static int greedy(hnsw_t *g,const float *q,float norm,int ep,int layer) {
    candidate_t best={ep,distance(g,q,norm,ep)};
    int changed=1;
    while(changed && !g->failed) {
        changed=0;int *links=hnsw_links(g,best.slot,layer);
        for(int j=1;j<=links[0];j++) {
            candidate_t c={links[j],distance(g,q,norm,links[j])};
            if(better(c,best)) {best=c;changed=1;}
        }
    }
    return best.slot;
}
/* Sorted nearest-first result; caller owns *out. Visited stamps avoid an
 * O(N) clear on each query or layer search. */
static int search_layer(hnsw_t *g,const float *q,float norm,int ep,int ef,int layer,candidate_t **out) {
    heap_t todo={0}, best={.worst_first=1};
    if(++g->stamp==0) {memset(g->visited,0,(size_t)g->capacity*sizeof *g->visited);g->stamp=1;}
    candidate_t first={ep,distance(g,q,norm,ep)};
    if(push(&todo,first)!=0 || push(&best,first)!=0) goto fail;
    g->visited[ep]=g->stamp;
    while(todo.n && !g->failed) {
        candidate_t c=pop(&todo);
        if(best.n>=ef && better(best.a[0],c)) break;
        int *links=hnsw_links(g,c.slot,layer);
        for(int j=1;j<=links[0];j++) {
            int v=links[j];
            if(g->visited[v]==g->stamp) continue;
            g->visited[v]=g->stamp;
            candidate_t next={v,distance(g,q,norm,v)};
            if(best.n<ef || better(next,best.a[0])) {
                if(push(&todo,next)!=0 || push(&best,next)!=0) goto fail;
                if(best.n>ef) (void)pop(&best);
            }
        }
    }
    if(g->failed) goto fail;
    free(todo.a);qsort(best.a,(size_t)best.n,sizeof *best.a,compare);
    *out=best.a;return best.n;
fail:
    free(todo.a);free(best.a);return -1;
}
static int select_neighbors(hnsw_t *g,candidate_t *c,int n,int cap,int *out) {
    int count=0;
    for(int i=0;i<n && count<cap;i++) {
        int good=1;float *v=vector(g,c[i].slot);
        if(!v) return -1;
        for(int j=0;j<count;j++)
            if(distance(g,v,g->nodes[c[i].slot].norm,out[j])<c[i].distance) {good=0;break;}
        if(good) out[count++]=c[i].slot;
    }
    /* Keep nearest rejected candidates if the diverse set is too small. */
    for(int i=0;i<n && count<cap;i++) {
        int seen=0;for(int j=0;j<count;j++) if(out[j]==c[i].slot) seen=1;
        if(!seen) out[count++]=c[i].slot;
    }
    return g->failed ? -1 : count;
}
int hnsw_add(hnsw_t *g,int chunk_id,const float *vec) {
    if(!g || g->n>=g->capacity || !finite_vector(vec,g->dim)) return -1;
    float norm=vector_norm(vec,g->dim);
    if(!isfinite(norm)) return -1;
    int slot=g->n, level=random_level(g);
    hnsw_node_t *node=&g->nodes[slot];
    node->vec=malloc((size_t)g->dim*sizeof *node->vec);
    node->links=calloc((size_t)(level+1)*HNSW_STRIDE,sizeof *node->links);
    if(!node->vec || !node->links) { free(node->vec);free(node->links);memset(node,0,sizeof *node);return -1; }
    memcpy(node->vec,vec,(size_t)g->dim*sizeof *vec);
    node->id=chunk_id;node->norm=norm;node->level=level;
    g->vector_bytes+=(size_t)g->dim*sizeof *vec;g->n++;
    if(g->entry<0) {g->entry=slot;g->max_level=level;return 0;}
    int ep=g->entry;
    for(int l=g->max_level;l>level;l--) ep=greedy(g,vec,norm,ep,l);
    for(int l=level<g->max_level ? level : g->max_level;l>=0;l--) {
        candidate_t *c=NULL;
        int n=search_layer(g,vec,norm,ep,HNSW_EF_CONSTRUCTION,l,&c);
        if(n<0) return -1;
        int *links=hnsw_links(g,slot,l);
        int count=select_neighbors(g,c,n,HNSW_M,links+1);
        if(count<0) {free(c);return -1;}
        links[0]=count;
        if(n) ep=c[0].slot;
        free(c);
        for(int j=1;j<=links[0];j++) {
            int neighbor=links[j], *back=hnsw_links(g,neighbor,l);
            int cap=l ? HNSW_M : 2*HNSW_M;
            if(back[0]<cap) back[++back[0]]=slot;
            else {
                candidate_t candidates[2*HNSW_M+1];
                float *v=vector(g,neighbor);if(!v) return -1;
                for(int a=0;a<cap;a++) {
                    candidates[a].slot=back[a+1];
                    candidates[a].distance=distance(g,v,g->nodes[neighbor].norm,back[a+1]);
                }
                candidates[cap]=(candidate_t){slot,distance(g,v,g->nodes[neighbor].norm,slot)};
                qsort(candidates,(size_t)cap+1,sizeof *candidates,compare);
                int count2=select_neighbors(g,candidates,cap+1,cap,back+1);
                if(count2<0) return -1;
                back[0]=count2;
            }
        }
    }
    if(level>g->max_level) {g->max_level=level;g->entry=slot;}
    return g->failed ? -1 : 0;
}
int hnsw_search(hnsw_t *g,const float *q,int k,int *ids,float *scores) {
    if(!g || k<=0 || !ids || !scores || !finite_vector(q,g->dim)) return -1;
    float norm=vector_norm(q,g->dim);if(!isfinite(norm)) return -1;
    if(!g->n) return 0;
    g->failed=0;
    int ep=g->entry;
    for(int l=g->max_level;l>0;l--) ep=greedy(g,q,norm,ep,l);
    int ef=k>HNSW_EF_SEARCH ? k : HNSW_EF_SEARCH;
    if(ef>g->n) ef=g->n;
    candidate_t *c=NULL;int n=search_layer(g,q,norm,ep,ef,0,&c);
    if(n<0) return -1;
    if(n>k) n=k;
    for(int i=0;i<n;i++) {
        ids[i]=g->nodes[c[i].slot].id;
        /* Recompute scores to avoid subtractive cancellation through distance. */
        scores[i]=search_dot(q,g->nodes[c[i].slot].vec,g->dim)/(norm*g->nodes[c[i].slot].norm+1e-9f);
    }
    free(c);return n;
}
