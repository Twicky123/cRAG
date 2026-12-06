#include "test.h"
#include "hnsw.h"
#include "search.h"
#include <math.h>

static unsigned state = 17;
static float rnd(void) {
    state = state * 1664525u + 1013904223u;
    return (float)(state >> 8) / 8388608.0f - 1.0f;
}

static void test_empty_invalid_and_small(void) {
    hnsw_t *g = hnsw_new(8, 3, NULL, NULL);
    TEST_ASSERT(g != NULL);
    int ids[10]; float scores[10], q[3] = {1,0,0};
    TEST_ASSERT(hnsw_search(g,q,10,ids,scores) == 0);
    TEST_ASSERT(hnsw_add(g,42,q) == 0);
    float zero[3] = {0}, close[3] = {1,0.1f,0};
    TEST_ASSERT(hnsw_add(g,11,zero) == 0);
    TEST_ASSERT(hnsw_add(g,99,close) == 0);
    TEST_ASSERT(hnsw_search(g,q,10,ids,scores) == 3);
    TEST_ASSERT(ids[0] == 42 && ids[1] == 99 && ids[2] == 11);
    TEST_ASSERT(scores[0] >= scores[1] && scores[1] > scores[2]);
    TEST_ASSERT(hnsw_search(g,NULL,1,ids,scores) < 0);
    TEST_ASSERT(hnsw_search(g,q,0,ids,scores) < 0);
    float bad[3] = {NAN,0,0};
    TEST_ASSERT(hnsw_add(g,3,bad) < 0);
    TEST_ASSERT(hnsw_search(g,bad,1,ids,scores) < 0);
    hnsw_free(g);
    TEST_ASSERT(hnsw_new(1,0,NULL,NULL) == NULL);
}

static void test_graph_invariants_and_recall(void) {
    enum { N=700, D=24, K=10 };
    float *vectors = malloc(N*D*sizeof(float));
    hnsw_t *g = hnsw_new(N,D,NULL,NULL);
    TEST_ASSERT(g && vectors);
    if (!g || !vectors) exit(1);
    for (int i=0;i<N;i++) {
        for (int d=0;d<D;d++) vectors[i*D+d]=rnd();
        TEST_ASSERT(hnsw_add(g,i+1,vectors+i*D) == 0);
    }
    TEST_ASSERT(g->max_level > 0);
    for (int i=0;i<N;i++) for (int l=0;l<=g->nodes[i].level;l++) {
        int *links = hnsw_links(g,i,l);
        TEST_ASSERT(links[0] <= (l ? HNSW_M : 2*HNSW_M));
        for (int j=1;j<=links[0];j++) {
            TEST_ASSERT(links[j]>=0 && links[j]<N && links[j]!=i);
            TEST_ASSERT(g->nodes[links[j]].level >= l);
            for (int a=1;a<j;a++) TEST_ASSERT(links[a]!=links[j]);
        }
    }
    int overlap=0;
    for (int t=0;t<20;t++) {
        float q[D]; for(int d=0;d<D;d++) q[d]=rnd();
        int ref[K]={0}, ids[K], again[K]; float best[K],scores[K],s2[K];
        for(int j=0;j<K;j++) best[j]=-2;
        for(int i=0;i<N;i++) {
            float s=search_cosine(q,vectors+i*D,D);
            int j=K-1; if(s<=best[j]) continue;
            while(j>0 && s>best[j-1]) {best[j]=best[j-1];ref[j]=ref[j-1];j--;}
            best[j]=s;ref[j]=i+1;
        }
        TEST_ASSERT(hnsw_search(g,q,K,ids,scores)==K);
        TEST_ASSERT(hnsw_search(g,q,K,again,s2)==K);
        TEST_ASSERT(memcmp(ids,again,sizeof ids)==0);
        for(int j=0;j<K;j++) {
            TEST_ASSERT(fabsf(scores[j]-search_cosine(q,vectors+(ids[j]-1)*D,D))<1e-6f);
            for(int a=0;a<K;a++) if(ids[j]==ref[a]) overlap++;
        }
    }
    TEST_ASSERT(overlap >= 190);
    hnsw_free(g); free(vectors);
}

int main(void) {
    TEST_RUN(test_empty_invalid_and_small);
    TEST_RUN(test_graph_invariants_and_recall);
    TEST_DONE();
}
