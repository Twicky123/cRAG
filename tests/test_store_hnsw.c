#define _POSIX_C_SOURCE 200809L
#include "test.h"
#include "store.h"
#include <unistd.h>
#include <math.h>

static void release_rows(crag_chunk_t *r,int n) {
    for(int i=0;i<n;i++) {free(r[i].source);free(r[i].text);}
}
static void add(crag_store_t *s,const char *text,float a,float b) {
    crag_chunk_t c={0};c.dim=2;c.source=(char *)text;c.text=(char *)text;c.vec[0]=a;c.vec[1]=b;
    TEST_ASSERT(store_insert(s,&c)==0);
}
static long long scalar(crag_store_t *s,const char *sql) {
    sqlite3_stmt *st=NULL;long long v=-1;
    if(sqlite3_prepare_v2(s->db,sql,-1,&st,NULL)==SQLITE_OK && sqlite3_step(st)==SQLITE_ROW) v=sqlite3_column_int64(st,0);
    sqlite3_finalize(st);return v;
}
static void test_persistence_and_lazy_vectors(void) {
    char path[]="/tmp/crag_hnsw_test_XXXXXX";
    int fd=mkstemp(path);TEST_ASSERT(fd>=0);close(fd);
    crag_store_t s;TEST_ASSERT(store_open(path,&s)==0);
    add(&s,"alpha",1,0);add(&s,"beta",0,1);add(&s,"gamma",-1,0);
    TEST_ASSERT(store_hnsw_prepare(&s,2)==0);
    long long revision=scalar(&s,"SELECT revision FROM hnsw_meta WHERE dim=2");
    TEST_ASSERT(revision>0);
    store_close(&s);TEST_ASSERT(store_open(path,&s)==0);
    TEST_ASSERT(store_hnsw_prepare(&s,2)==0);
    TEST_ASSERT(s.ann && s.ann->vector_bytes==0);
    float q[]={1,0},scores[8];crag_chunk_t rows[8]={0};
    int n=store_search_hnsw(&s,q,2,8,rows,scores);
    TEST_ASSERT(n==3 && strcmp(rows[0].text,"alpha")==0);
    release_rows(rows,n);
    TEST_ASSERT(scalar(&s,"SELECT revision FROM hnsw_meta WHERE dim=2")==revision);
    /* File bookkeeping does not dirty the vector graph. */
    TEST_ASSERT(store_file_upsert(&s,"alpha",1,2,3)==0);
    TEST_ASSERT(store_hnsw_prepare(&s,2)==0);
    TEST_ASSERT(scalar(&s,"SELECT revision FROM hnsw_meta WHERE dim=2")==revision);
    /* Corrupted adjacency is validated and regenerated from chunks. */
    TEST_ASSERT(sqlite3_exec(s.db,"UPDATE hnsw_nodes SET links=x'FFFFFFFF'",NULL,NULL,NULL)==SQLITE_OK);
    store_close(&s);TEST_ASSERT(store_open(path,&s)==0);
    n=store_search_hnsw(&s,q,2,1,rows,scores);
    TEST_ASSERT(n==1 && strcmp(rows[0].text,"alpha")==0);release_rows(rows,n);
    TEST_ASSERT(sqlite3_exec(s.db,"UPDATE hnsw_nodes SET chunk_id=1",NULL,NULL,NULL)==SQLITE_OK);
    store_close(&s);TEST_ASSERT(store_open(path,&s)==0);
    n=store_search_hnsw(&s,q,2,8,rows,scores);
    TEST_ASSERT(n==3 && rows[0].id!=rows[1].id && rows[1].id!=rows[2].id);
    release_rows(rows,n);
    store_close(&s);unlink(path);
}
static void test_changes_rollback_and_other_connection(void) {
    char path[]="/tmp/crag_hnsw_change_XXXXXX";int fd=mkstemp(path);close(fd);
    crag_store_t s,other;TEST_ASSERT(store_open(path,&s)==0);
    add(&s,"alpha",1,0);add(&s,"beta",0,1);
    float q[]={1,0},scores[4];crag_chunk_t rows[4]={0};
    int n=store_search_hnsw(&s,q,2,1,rows,scores);TEST_ASSERT(n==1);release_rows(rows,n);
    TEST_ASSERT(store_begin(&s)==0);add(&s,"temporary",1,0.01f);
    n=store_search_hnsw(&s,q,2,4,rows,scores);TEST_ASSERT(n==3);release_rows(rows,n);
    TEST_ASSERT(sqlite3_exec(s.db,"ROLLBACK",NULL,NULL,NULL)==SQLITE_OK);
    n=store_search_hnsw(&s,q,2,4,rows,scores);TEST_ASSERT(n==2);release_rows(rows,n);
    TEST_ASSERT(store_open(path,&other)==0);
    TEST_ASSERT(store_delete_chunks_for(&other,"alpha")==0);
    TEST_ASSERT(store_delete_chunks_for(&other,"beta")==0);
    add(&other,"replacement",-1,0); /* rowid 1 is reused */
    n=store_search_hnsw(&s,q,2,4,rows,scores);
    TEST_ASSERT(n==1 && strcmp(rows[0].text,"replacement")==0 && scores[0]<0);
    release_rows(rows,n);
    /* Failed rebuild must leave its revision stale, never label old edges current. */
    TEST_ASSERT(sqlite3_exec(other.db,"UPDATE chunks SET vec=x'00'",NULL,NULL,NULL)==SQLITE_OK);
    TEST_ASSERT(store_hnsw_prepare(&s,2)<0);
    TEST_ASSERT(scalar(&s,"SELECT revision FROM hnsw_meta WHERE dim=2") < scalar(&s,"SELECT revision FROM hnsw_state"));
    store_close(&other);store_close(&s);unlink(path);
}
static void test_empty_and_dimension(void) {
    crag_store_t s;TEST_ASSERT(store_open(":memory:",&s)==0);
    float q[]={1,0},scores[1];crag_chunk_t rows[1]={0};
    TEST_ASSERT(store_search_hnsw(&s,q,2,1,rows,scores)==0);
    add(&s,"alpha",1,0);
    float q3[]={1,0,0};
    TEST_ASSERT(store_search_hnsw(&s,q3,3,1,rows,scores)==0);
    TEST_ASSERT(store_search_hnsw(&s,q,0,1,rows,scores)<0);
    store_close(&s);
}
int main(void) {
    TEST_RUN(test_persistence_and_lazy_vectors);
    TEST_RUN(test_changes_rollback_and_other_connection);
    TEST_RUN(test_empty_and_dimension);
    TEST_DONE();
}
