"""Cosine-ranked conversation memory with a persistent, owner-scoped vector cache."""
from array import array
from contextlib import closing
from hashlib import sha256
import math
from time import perf_counter


def normalized(values):
    if not isinstance(values,(list,tuple,array)) or not 1<=len(values)<=4096:
        raise ValueError('invalid embedding dimensions')
    vector=[float(v) for v in values]
    if not all(math.isfinite(v) for v in vector):
        raise ValueError('non-finite embedding')
    norm=math.sqrt(math.fsum(v*v for v in vector))
    if norm<=0:
        raise ValueError('zero embedding')
    return [v/norm for v in vector]


class MemoryRanker:
    def __init__(self,memory,embed,model,threshold=.70):
        if not 0<=threshold<=1:
            raise ValueError('threshold must be between 0 and 1')
        self.memory,self.embed,self.model,self.threshold=memory,embed,model,threshold
        with closing(memory.connect()) as db,db:
            db.execute('''CREATE TABLE IF NOT EXISTS memory_vectors (
                conversation TEXT NOT NULL REFERENCES conversations(id),
                unit_id TEXT NOT NULL, model TEXT NOT NULL, digest TEXT NOT NULL,
                dim INTEGER NOT NULL, vector BLOB NOT NULL,
                PRIMARY KEY(conversation,unit_id,model)
            )''')

    def select(self,owner,cid,question,summary,covered):
        began=perf_counter()
        # Authorization is checked before reading or embedding any conversation data.
        self.memory.read(owner,cid,for_model=True)
        with closing(self.memory.connect()) as db:
            rows=db.execute('''SELECT t.id,t.question,t.answer,t.details FROM turns t
                               JOIN conversations c ON c.id=t.conversation
                               WHERE c.browser=? AND c.id=? ORDER BY t.id''',(owner,cid)).fetchall()
            cache={r['unit_id']:r for r in db.execute(
                'SELECT * FROM memory_vectors WHERE conversation=? AND model=?',(cid,self.model))}
        units=[{'id':f"turn:{r['id']}",'kind':'turn','order':r['id'],
                'content':'User: '+r['question']+'\nAssistant: '+r['answer'],'row':dict(r)} for r in rows]
        if summary:
            units.append({'id':'summary','kind':'summary','order':covered,
                          'content':summary,'row':None})
        trace={'status':'ok' if units else 'empty','metric':'cosine','threshold':self.threshold,
               'candidate_count':len(units),'cache_misses':0,'cache_hits':0,
               'primary_budget_ratio':.8,'secondary_budget_ratio':.2}
        if not units:
            trace.update(duration_ms=round((perf_counter()-began)*1000),scores=[],primary_count=0,secondary_count=0)
            return {'primary':[],'secondary':[],'planner_turns':[],'planner_summary':'','trace':trace}
        query_vectors=self.embed([question])
        if len(query_vectors)!=1:
            raise ValueError('invalid query embedding response')
        query=normalized(query_vectors[0]);dim=len(query)
        pending=[]
        for unit in units:
            digest=sha256(unit['content'].encode()).hexdigest()
            unit['digest']=digest
            cached=cache.get(unit['id'])
            if cached and cached['digest']==digest and cached['dim']==dim:
                try:
                    vector=array('f');vector.frombytes(cached['vector'])
                    if len(vector)!=dim:raise ValueError
                    unit['vector']=normalized(vector);trace['cache_hits']+=1
                    continue
                except (ValueError,TypeError,OverflowError):
                    pass
            pending.append(unit)
        trace['cache_misses']=len(pending)
        # Cache historical vectors once; each subsequent query embeds only new units.
        for start in range(0,len(pending),16):
            batch=pending[start:start+16]
            vectors=self.embed([u['content'] for u in batch])
            if len(vectors)!=len(batch):raise ValueError('embedding count mismatch')
            with closing(self.memory.connect()) as db,db:
                for unit,raw in zip(batch,vectors):
                    vector=normalized(raw)
                    if len(vector)!=dim:raise ValueError('embedding dimension mismatch')
                    unit['vector']=vector
                    db.execute('''INSERT INTO memory_vectors VALUES(?,?,?,?,?,?)
                                  ON CONFLICT(conversation,unit_id,model) DO UPDATE SET
                                  digest=excluded.digest,dim=excluded.dim,vector=excluded.vector''',
                               (cid,unit['id'],self.model,unit['digest'],dim,array('f',vector).tobytes()))
        for unit in units:
            # Six decimals make a 0.70 boundary stable across float32 cache reloads.
            unit['similarity']=round(max(-1.0,min(1.0,math.fsum(a*b for a,b in zip(query,unit['vector'])))),6)
        primary=sorted([u for u in units if u['similarity']>=self.threshold],
                       key=lambda u:(-u['similarity'],-u['order']))[:3]
        lower=[u for u in units if u['similarity']<self.threshold]
        recent=sorted([u for u in lower if u['kind']=='turn'],key=lambda u:-u['order'])
        low_summary=next((u for u in lower if u['kind']=='summary'),None)
        secondary=recent[:1]+[low_summary] if low_summary else recent[:2]
        def package(group,name,mass,budget):
            total=math.fsum(max(u['similarity'],.05) for u in group)
            result=[]
            for unit in group:
                share=max(unit['similarity'],.05)/total
                result.append({'id':unit['id'],'kind':unit['kind'],'group':name,
                               'similarity':unit['similarity'],'weight':round(mass*share,6),
                               'content':unit['content'][:max(1,int(budget*share))]})
            return result
        # Unused primary quota stays unused; unrelated history never inherits it.
        primary_result=package(primary,'primary',.8,1920)
        secondary_result=package(secondary,'secondary',.2,480)
        selected={u['id']:u for u in primary_result+secondary_result}
        trace['scores']=[{'id':u['id'],'kind':u['kind'],'similarity':u['similarity'],
                          'group':selected.get(u['id'],{}).get('group','omitted'),
                          'weight':selected.get(u['id'],{}).get('weight',0)} for u in units]
        trace.update(primary_count=len(primary_result),secondary_count=len(secondary_result),
                     duration_ms=round((perf_counter()-began)*1000))
        selected_turns=[u for u in primary+secondary if u['kind']=='turn']
        selected_summary=next((u for u in primary_result+secondary_result if u['kind']=='summary'),None)
        return {'primary':primary_result,'secondary':secondary_result,
                'planner_turns':[u['row'] for u in sorted(selected_turns,key=lambda u:u['order'])],
                'planner_summary':selected_summary['content'] if selected_summary else '', 'trace':trace}
