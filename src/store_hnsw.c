/* SQLite is the source of truth. A transactional revision changes on chunk
 * insert/update/delete, including writes through older binaries. File-table
 * touches and FTS tokenizer changes do not invalidate the vector graph. */
#define _POSIX_C_SOURCE 200809L
#include "store.h"
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <limits.h>

int store_hnsw_init(crag_store_t *s) {
    return sqlite3_exec(s->db,
        "CREATE TABLE IF NOT EXISTS hnsw_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),revision INTEGER NOT NULL);"
        "INSERT OR IGNORE INTO hnsw_state VALUES(1,0);"
        "CREATE TABLE IF NOT EXISTS hnsw_meta(dim INTEGER PRIMARY KEY,revision INTEGER NOT NULL,format INTEGER NOT NULL,"
        "n INTEGER NOT NULL,entry INTEGER NOT NULL,max_level INTEGER NOT NULL);"
        "CREATE TABLE IF NOT EXISTS hnsw_nodes(dim INTEGER NOT NULL,slot INTEGER NOT NULL,chunk_id INTEGER NOT NULL,"
        "level INTEGER NOT NULL,links BLOB NOT NULL,PRIMARY KEY(dim,slot));"
        "CREATE TRIGGER IF NOT EXISTS hnsw_insert AFTER INSERT ON chunks BEGIN UPDATE hnsw_state SET revision=revision+1; END;"
        "CREATE TRIGGER IF NOT EXISTS hnsw_delete AFTER DELETE ON chunks BEGIN UPDATE hnsw_state SET revision=revision+1; END;"
        "CREATE TRIGGER IF NOT EXISTS hnsw_update AFTER UPDATE ON chunks BEGIN UPDATE hnsw_state SET revision=revision+1; END;",
        NULL,NULL,NULL)==SQLITE_OK ? 0 : -1;
}
void store_hnsw_forget(crag_store_t *s) {
    hnsw_free(s->ann);s->ann=NULL;s->ann_revision=-1;
    sqlite3_finalize(s->ann_vec_stmt);s->ann_vec_stmt=NULL;
}
static long long revision(crag_store_t *s) {
    sqlite3_stmt *st=NULL;long long r=-1;
    if(sqlite3_prepare_v2(s->db,"SELECT revision FROM hnsw_state WHERE singleton=1",-1,&st,NULL)==SQLITE_OK &&
       sqlite3_step(st)==SQLITE_ROW) r=sqlite3_column_int64(st,0);
    sqlite3_finalize(st);return r;
}
static int load_vector(void *ctx,int id,float *out) {
    crag_store_t *s=ctx;
    if(!s->ann_vec_stmt && sqlite3_prepare_v2(s->db,
       "SELECT vec FROM chunks WHERE id=? AND dim=?",-1,&s->ann_vec_stmt,NULL)!=SQLITE_OK) return -1;
    sqlite3_stmt *st=s->ann_vec_stmt;
    sqlite3_reset(st);sqlite3_bind_int(st,1,id);sqlite3_bind_int(st,2,s->ann->dim);
    int ok=sqlite3_step(st)==SQLITE_ROW && sqlite3_column_bytes(st,0)==s->ann->dim*(int)sizeof(float);
    const void *v=ok ? sqlite3_column_blob(st,0) : NULL;
    if(v) memcpy(out,v,(size_t)s->ann->dim*sizeof(float));
    sqlite3_reset(st);return v ? 0 : -1;
}
static void put32(unsigned char *p,int v) {
    uint32_t u=(uint32_t)v;
    for(int j=0;j<4;j++) p[j]=(unsigned char)(u>>(8*j));
}
static uint32_t get32(const unsigned char *p) {
    return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
/* 0=current graph loaded, 1=missing/stale/corrupt, -1=SQLite error. */
static int load_graph(crag_store_t *s,int dim,long long rev) {
    sqlite3_stmt *st=NULL;
    if(sqlite3_prepare_v2(s->db,"SELECT revision,format,n,entry,max_level FROM hnsw_meta WHERE dim=?",-1,&st,NULL)!=SQLITE_OK) return -1;
    sqlite3_bind_int(st,1,dim);
    int rc=sqlite3_step(st), n=0,ep=-1,max=-1;
    if(rc==SQLITE_ROW) {
        if(sqlite3_column_int64(st,0)!=rev || sqlite3_column_int(st,1)!=HNSW_FORMAT) {sqlite3_finalize(st);return 1;}
        sqlite3_int64 count=sqlite3_column_int64(st,2);
        if(count<0 || count>INT_MAX) {sqlite3_finalize(st);return 1;}
        n=(int)count;ep=sqlite3_column_int(st,3);max=sqlite3_column_int(st,4);
    }
    sqlite3_finalize(st);
    if(rc==SQLITE_DONE) return 1;
    if(rc!=SQLITE_ROW) return -1;
    if((n==0 && (ep!=-1 || max!=-1)) || (n>0 && (ep<0 || ep>=n || max<0 || max>HNSW_LEVEL_MAX))) return 1;
    hnsw_t *g=hnsw_new(n,dim,load_vector,s);if(!g) return -1;
    if(sqlite3_prepare_v2(s->db,"SELECT slot,chunk_id,level,links FROM hnsw_nodes WHERE dim=? ORDER BY slot",-1,&st,NULL)!=SQLITE_OK) {hnsw_free(g);return -1;}
    sqlite3_bind_int(st,1,dim);int i=0,valid=1;
    while((rc=sqlite3_step(st))==SQLITE_ROW) {
        sqlite3_int64 id=sqlite3_column_int64(st,1);
        int level=sqlite3_column_int(st,2),bytes=sqlite3_column_bytes(st,3);
        const unsigned char *blob=sqlite3_column_blob(st,3);
        if(i>=n || sqlite3_column_int(st,0)!=i || id<INT_MIN || id>INT_MAX ||
           (i>0 && id<=g->nodes[i-1].id) || level<0 || level>max || !blob) {valid=0;break;}
        hnsw_node_t *node=&g->nodes[i];node->id=(int)id;node->level=level;
        node->links=calloc((size_t)(level+1)*HNSW_STRIDE,sizeof *node->links);
        if(!node->links) {valid=0;break;}
        int pos=0;
        for(int l=0;l<=level && valid;l++) {
            if(bytes-pos<4) {valid=0;break;}
            uint32_t count=get32(blob+pos);pos+=4;
            if(count>(uint32_t)(l ? HNSW_M : 2*HNSW_M) || bytes-pos<(int)count*4) {valid=0;break;}
            int *links=hnsw_links(g,i,l);links[0]=(int)count;
            for(int a=1;a<=links[0];a++,pos+=4) {
                uint32_t v=get32(blob+pos);
                if(v>=(uint32_t)n || v==(uint32_t)i) {valid=0;break;}
                links[a]=(int)v;
                for(int b=1;b<a;b++) if(links[b]==links[a]) valid=0;
            }
        }
        if(pos!=bytes) valid=0;
        if(!valid) break;
        i++;
    }
    sqlite3_finalize(st);
    if(rc!=SQLITE_DONE || i!=n) valid=0;
    for(int a=0;a<n && valid;a++) for(int l=0;l<=g->nodes[a].level;l++) {
        int *links=hnsw_links(g,a,l);
        for(int b=1;b<=links[0];b++) if(g->nodes[links[b]].level<l) valid=0;
    }
    if(n && g->nodes[ep].level!=max) valid=0;
    if(!valid) {hnsw_free(g);return 1;}
    g->n=n;g->entry=ep;g->max_level=max;s->ann=g;s->ann_revision=rev;
    return 0;
}
static int save_graph(crag_store_t *s,hnsw_t *g,long long rev) {
    sqlite3_stmt *st=NULL;
    if(sqlite3_prepare_v2(s->db,"DELETE FROM hnsw_nodes WHERE dim=?",-1,&st,NULL)!=SQLITE_OK) return -1;
    sqlite3_bind_int(st,1,g->dim);int rc=sqlite3_step(st);sqlite3_finalize(st);
    if(rc!=SQLITE_DONE) return -1;
    if(sqlite3_prepare_v2(s->db,"INSERT INTO hnsw_nodes VALUES(?,?,?,?,?)",-1,&st,NULL)!=SQLITE_OK) return -1;
    for(int i=0;i<g->n;i++) {
        unsigned char blob[(HNSW_LEVEL_MAX+1)*HNSW_STRIDE*4];int pos=0;
        for(int l=0;l<=g->nodes[i].level;l++) {
            int *links=hnsw_links(g,i,l);
            for(int j=0;j<=links[0];j++,pos+=4) put32(blob+pos,links[j]);
        }
        sqlite3_bind_int(st,1,g->dim);sqlite3_bind_int(st,2,i);sqlite3_bind_int(st,3,g->nodes[i].id);
        sqlite3_bind_int(st,4,g->nodes[i].level);sqlite3_bind_blob(st,5,blob,pos,SQLITE_TRANSIENT);
        rc=sqlite3_step(st);sqlite3_reset(st);
        if(rc!=SQLITE_DONE) {sqlite3_finalize(st);return -1;}
    }
    sqlite3_finalize(st);
    if(sqlite3_prepare_v2(s->db,"INSERT OR REPLACE INTO hnsw_meta VALUES(?,?,?,?,?,?)",-1,&st,NULL)!=SQLITE_OK) return -1;
    sqlite3_bind_int(st,1,g->dim);sqlite3_bind_int64(st,2,rev);sqlite3_bind_int(st,3,HNSW_FORMAT);
    sqlite3_bind_int(st,4,g->n);sqlite3_bind_int(st,5,g->entry);sqlite3_bind_int(st,6,g->max_level);
    rc=sqlite3_step(st);sqlite3_finalize(st);return rc==SQLITE_DONE ? 0 : -1;
}
static int rebuild(crag_store_t *s,int dim,long long rev) {
    sqlite3_stmt *st=NULL;
    if(sqlite3_prepare_v2(s->db,"SELECT COUNT(*) FROM chunks WHERE dim=?",-1,&st,NULL)!=SQLITE_OK) return -1;
    sqlite3_bind_int(st,1,dim);sqlite3_int64 count=-1;
    if(sqlite3_step(st)==SQLITE_ROW) count=sqlite3_column_int64(st,0);
    sqlite3_finalize(st);if(count<0 || count>INT_MAX) return -1;
    hnsw_t *g=hnsw_new((int)count,dim,load_vector,s);if(!g) return -1;
    if(sqlite3_prepare_v2(s->db,"SELECT id,vec FROM chunks WHERE dim=? ORDER BY id",-1,&st,NULL)!=SQLITE_OK) {hnsw_free(g);return -1;}
    sqlite3_bind_int(st,1,dim);int rc;
    while((rc=sqlite3_step(st))==SQLITE_ROW) {
        sqlite3_int64 id=sqlite3_column_int64(st,0);
        const float *v=sqlite3_column_blob(st,1);
        if(!v || id<INT_MIN || id>INT_MAX || sqlite3_column_bytes(st,1)!=dim*(int)sizeof(float) || hnsw_add(g,(int)id,v)!=0) {rc=SQLITE_ERROR;break;}
    }
    sqlite3_finalize(st);
    if(rc!=SQLITE_DONE || g->n!=count || save_graph(s,g,rev)!=0) {hnsw_free(g);return -1;}
    s->ann=g;s->ann_revision=rev;return 0;
}
/* Caller holds the savepoint, so revision, nodes and chunk vectors agree. */
static int ensure(crag_store_t *s,int dim) {
    long long rev=revision(s);if(rev<0) return -1;
    if(s->ann && s->ann->dim==dim && s->ann_revision==rev) return 0;
    store_hnsw_forget(s);
    int loaded=load_graph(s,dim,rev);
    return loaded==1 ? rebuild(s,dim,rev) : loaded;
}
int store_hnsw_prepare(crag_store_t *s,int dim) {
    if(!s || !s->db || dim<1 || dim>CRAG_EMBED_DIM_MAX) return -1;
    if(sqlite3_exec(s->db,"SAVEPOINT hnsw_prepare",NULL,NULL,NULL)!=SQLITE_OK) return -1;
    int rc=ensure(s,dim);
    if(rc<0) {store_hnsw_forget(s);sqlite3_exec(s->db,"ROLLBACK TO hnsw_prepare",NULL,NULL,NULL);}
    if(sqlite3_exec(s->db,"RELEASE hnsw_prepare",NULL,NULL,NULL)!=SQLITE_OK) {store_hnsw_forget(s);return -1;}
    return rc;
}
int store_search_hnsw(crag_store_t *s,const float *qvec,int dim,int k,crag_chunk_t *results,float *scores) {
    if(!s || !s->db || !qvec || !results || !scores || k<1 || k>1000000 || dim<1 || dim>CRAG_EMBED_DIM_MAX) return -1;
    if(sqlite3_exec(s->db,"SAVEPOINT hnsw_query",NULL,NULL,NULL)!=SQLITE_OK) return -1;
    int n=-1,*ids=NULL;sqlite3_stmt *st=NULL;
    if(ensure(s,dim)!=0) goto done;
    ids=malloc((size_t)k*sizeof *ids);if(!ids) goto done;
    n=hnsw_search(s->ann,qvec,k,ids,scores);if(n<0) goto done;
    if(sqlite3_prepare_v2(s->db,"SELECT source,text,vec FROM chunks WHERE id=? AND dim=?",-1,&st,NULL)!=SQLITE_OK) {n=-1;goto done;}
    for(int i=0;i<n;i++) {
        sqlite3_bind_int(st,1,ids[i]);sqlite3_bind_int(st,2,dim);
        if(sqlite3_step(st)!=SQLITE_ROW || sqlite3_column_bytes(st,2)!=dim*(int)sizeof(float)) {
            for(int j=0;j<i;j++) {free(results[j].source);free(results[j].text);}n=-1;goto done;
        }
        const char *source=(const char *)sqlite3_column_text(st,0),*text=(const char *)sqlite3_column_text(st,1);
        const void *vec=sqlite3_column_blob(st,2);
        results[i].source=source ? strdup(source) : NULL;results[i].text=text ? strdup(text) : NULL;
        if(!results[i].source || !results[i].text || !vec) {
            for(int j=0;j<=i;j++) {free(results[j].source);free(results[j].text);}n=-1;goto done;
        }
        results[i].id=ids[i];results[i].dim=dim;memcpy(results[i].vec,vec,(size_t)dim*sizeof(float));
        sqlite3_reset(st);
    }
done:
    free(ids);sqlite3_finalize(st);
    if(n<0) {store_hnsw_forget(s);sqlite3_exec(s->db,"ROLLBACK TO hnsw_query",NULL,NULL,NULL);}
    if(sqlite3_exec(s->db,"RELEASE hnsw_query",NULL,NULL,NULL)!=SQLITE_OK) {
        for(int i=0;i<n;i++) {free(results[i].source);free(results[i].text);}return -1;
    }
    return n;
}
