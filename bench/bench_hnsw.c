/* Reproducible engine-only benchmark. Build and each search method run in
 * separate processes, so ANN RSS excludes construction and exact baseline. */
#define _POSIX_C_SOURCE 200809L
#include "store.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <stdint.h>

static double now_ms(void) {
    struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000.0+t.tv_nsec/1e6;
}
static uint32_t mix(uint32_t x) {
    x^=x>>16;x*=0x7feb352du;x^=x>>15;x*=0x846ca68bu;return x^(x>>16);
}
static float noise(uint32_t seed,int row,int d) {
    uint32_t h=mix(seed ^ mix((uint32_t)row+1u) ^ ((uint32_t)d*0x9e3779b9u));
    return (float)(h>>8)/8388608.0f-1.0f;
}
static void make_vector(float *v,int dim,int row,int clustered,int query,uint32_t seed) {
    for(int d=0;d<dim;d++) {
        float x=noise(seed ^ (query ? 0xa1b2c3d4u : 0x11223344u),row,d);
        v[d]=clustered ? noise(seed,row%64,d)+0.3f*x : x;
    }
}
static uint64_t hash_vec(uint64_t h,const float *v,int dim) {
    const unsigned char *p=(const unsigned char *)v;
    for(size_t i=0;i<(size_t)dim*sizeof(float);i++) {h^=p[i];h*=UINT64_C(1099511628211);}
    return h;
}
static long status_kib(const char *name) {
    FILE *f=fopen("/proc/self/status","r");if(!f) return -1;
    char line[256];long rss=-1;
    while(fgets(line,sizeof line,f)) {
        if(strncmp(line,name,strlen(name))==0 && sscanf(line+strlen(name),"%ld",&rss)==1) break;
    }
    fclose(f);return rss;
}
static long rss_kib(void) {return status_kib("VmRSS:");}
/* ru_maxrss can include the Python launcher's pre-exec address space. VmHWM
 * belongs to this executable's memory map and excludes that contamination. */
static long peak_kib(void) {return status_kib("VmHWM:");}
static void free_rows(crag_chunk_t *r,int n) {for(int i=0;i<n;i++) {free(r[i].source);free(r[i].text);}}
int main(int argc,char **argv) {
    if(argc!=10) {
        fprintf(stderr,"usage: %s build|exact|hnsw db N dim queries K clustered|isotropic seed trial\n",argv[0]);return 2;
    }
    const char *mode=argv[1],*path=argv[2];
    int n=atoi(argv[3]),dim=atoi(argv[4]),nq=atoi(argv[5]),k=atoi(argv[6]);
    int clustered=strcmp(argv[7],"clustered")==0;
    uint32_t seed=(uint32_t)strtoul(argv[8],NULL,10);
    if(n<1 || dim<1 || dim>CRAG_EMBED_DIM_MAX || k<1 || k>1000 || nq<1 ||
       (!clustered && strcmp(argv[7],"isotropic")!=0)) return 2;
    crag_store_t s;double started=now_ms();
    if(store_open(path,&s)!=0) return 3;
    double open_ms=now_ms()-started;
    float *v=malloc((size_t)dim*sizeof *v);
    crag_chunk_t *rows=calloc((size_t)k,sizeof *rows);
    float *scores=malloc((size_t)k*sizeof *scores);
    if(!v || !rows || !scores) return 4;
    uint64_t hash=UINT64_C(14695981039346656037);
    if(strcmp(mode,"build")==0) {
        crag_store_stats_t stats;
        if(store_stats(&s,&stats)!=0 || stats.chunks!=0 || store_begin(&s)!=0) return 5;
        crag_chunk_t *c=calloc(1,sizeof *c);if(!c) return 4;
        char text[1001],source[40];memset(text,'x',1000);text[1000]=0;
        c->text=text;c->dim=dim;
        for(int i=0;i<n;i++) {
            make_vector(c->vec,dim,i,clustered,0,seed);hash=hash_vec(hash,c->vec,dim);
            snprintf(source,sizeof source,"synthetic-%d",i);c->source=source;
            if(store_insert(&s,c)!=0) return 5;
        }
        if(store_commit(&s)!=0) return 5;
        double before_graph=now_ms();
        if(store_hnsw_prepare(&s,dim)!=0) return 6;
        printf("{\"event\":\"build\",\"insert_ms\":%.6f,\"graph_build_ms\":%.6f,\"peak_rss_kib\":%ld,\"vector_hash\":\"%016llx\"}\n",
               before_graph-started,now_ms()-before_graph,peak_kib(),(unsigned long long)hash);
        free(c);
    } else {
        if(strcmp(mode,"exact")!=0 && strcmp(mode,"hnsw")!=0) return 2;
        long initial_rss=rss_kib(),first_rss=-1;
        for(int t=0;t<nq;t++) {
            make_vector(v,dim,t,clustered,1,seed);hash=hash_vec(hash,v,dim);
            double begin=now_ms();
            int got=strcmp(mode,"exact")==0 ? store_search(&s,v,dim,k,rows,scores)
                                           : store_search_hnsw(&s,v,dim,k,rows,scores);
            double ms=now_ms()-begin;if(got<0) return 7;
            if(t==0) first_rss=rss_kib();
            printf("{\"event\":\"query\",\"query\":%d,\"latency_ms\":%.6f,\"ids\":[",t,ms);
            for(int j=0;j<got;j++) printf("%s%d",j ? "," : "",rows[j].id);
            printf("]}\n");free_rows(rows,got);
        }
        size_t graph_bytes=0;
        if(s.ann) {
            graph_bytes=sizeof *s.ann+(size_t)s.ann->capacity*(sizeof(hnsw_node_t)+sizeof(uint32_t));
            for(int i=0;i<s.ann->n;i++) graph_bytes+=(size_t)(s.ann->nodes[i].level+1)*HNSW_STRIDE*sizeof(int);
        }
        printf("{\"event\":\"run\",\"open_ms\":%.6f,\"rss_after_open_kib\":%ld,\"rss_after_first_kib\":%ld,\"rss_final_kib\":%ld,\"peak_rss_kib\":%ld,\"graph_bytes\":%zu,\"vector_cache_bytes\":%zu,\"query_hash\":\"%016llx\"}\n",
               open_ms,initial_rss,first_rss,rss_kib(),peak_kib(),graph_bytes,
               s.ann ? s.ann->vector_bytes : (size_t)s.cache.n*((size_t)dim*sizeof(float)+sizeof(float)+sizeof(int)),
               (unsigned long long)hash);
    }
    free(v);free(rows);free(scores);store_close(&s);return 0;
}
