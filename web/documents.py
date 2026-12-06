"""Owner-scoped question attachments. Parsed text never enters the knowledge index."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import logging
import queue
import secrets
import sqlite3
import threading
from time import perf_counter

from parsers import DocumentError, split_blocks, rewrite_text, validate_upload


class DocumentLibrary:
    def __init__(self, root, parser, instruction, model_lock, autostart=True):
        self.root, self.parser, self.instruction = root, parser, instruction
        self.model_lock = model_lock
        self.root.mkdir(parents=True,exist_ok=True)
        self.path = root/'catalog.db'
        self.queue = queue.Queue(maxsize=3)
        self.submit_lock = threading.Lock()
        self.process_lock = threading.Lock()
        with closing(self.connect()) as db, db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
                    kind TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
                    error TEXT NOT NULL DEFAULT '', chunks INTEGER NOT NULL DEFAULT 0,
                    provider_job TEXT, metrics TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS document_owner ON documents(owner,created_at);
                CREATE TABLE IF NOT EXISTS evidence (
                    source TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    block_id TEXT NOT NULL, original_text TEXT NOT NULL,
                    rewritten_text TEXT NOT NULL, page INTEGER, rewrite_status TEXT NOT NULL
                );
            ''')
            db.execute("UPDATE documents SET status='failed',error='服務曾中斷；請重新上傳。原始附件保留。' WHERE status NOT IN ('ready','failed')")
        if autostart:
            threading.Thread(target=self.worker,daemon=True,name='crag-attachments').start()

    def connect(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    @staticmethod
    def public(row):
        return {key:row[key] for key in ('id','name','kind','status','error','chunks','created_at')} | {'metrics':json.loads(row['metrics'])}

    def get(self,owner,doc_id):
        with closing(self.connect()) as db:
            row=db.execute('SELECT * FROM documents WHERE owner=? AND id=?',(owner,doc_id)).fetchone()
        if row is None:
            raise DocumentError(404,'找不到這份文件。')
        return self.public(row)

    def list(self,owner):
        with closing(self.connect()) as db:
            return [self.public(row) for row in db.execute('SELECT * FROM documents WHERE owner=? ORDER BY created_at DESC,rowid DESC',(owner,))]

    def original(self,owner,doc_id):
        doc=self.get(owner,doc_id)
        return self.root/'originals'/(doc_id+Path(doc['name']).suffix.lower()), doc['name']

    def create(self,owner,name,data):
        kind=validate_upload(name,data)
        if kind!='text' and not self.parser.key:
            raise DocumentError(503,'尚未設定 LLAMA_CLOUD_API_KEY，PDF／圖片暫時不能解析；Markdown 可直接使用。')
        digest=sha256(data).hexdigest()
        with self.submit_lock, closing(self.connect()) as db, db:
            existing=db.execute("SELECT * FROM documents WHERE owner=? AND digest=? AND kind=? AND status!='failed' ORDER BY rowid DESC LIMIT 1",(owner,digest,kind)).fetchone()
            if existing:
                return self.public(existing)
            if self.queue.full():
                raise DocumentError(409,'已有多份文件待處理，請稍後再上傳。')
            if db.execute('SELECT count(*) FROM documents WHERE owner=?',(owner,)).fetchone()[0]>=40:
                raise DocumentError(409,'目前每個瀏覽器最多保存 40 份文件。')
            doc_id=secrets.token_urlsafe(16)
            directory=self.root/'originals';directory.mkdir(exist_ok=True)
            original=directory/(doc_id+Path(name).suffix.lower())
            original.write_bytes(data)
            db.execute('INSERT INTO documents(id,owner,name,kind,digest,status) VALUES(?,?,?,?,?,?)',
                       (doc_id,owner,name,kind,digest,'queued'))
            db.commit()
            self.queue.put_nowait(doc_id)
        return self.get(owner,doc_id)

    def update(self,doc_id,**values):
        allowed={'status','error','provider_job','metrics'}
        assert values.keys()<=allowed
        with closing(self.connect()) as db, db:
            db.execute('UPDATE documents SET '+','.join(key+'=?' for key in values)+' WHERE id=?',(*values.values(),doc_id))

    def worker(self):
        while True:
            doc_id=self.queue.get()
            try: self.process(doc_id)
            finally: self.queue.task_done()

    def process(self,doc_id):
        began=perf_counter();metrics={}
        with self.process_lock:
            try:
                with closing(self.connect()) as db:
                    row=db.execute('SELECT * FROM documents WHERE id=?',(doc_id,)).fetchone()
                path,_=self.original(row['owner'],doc_id)
                self.update(doc_id,status='parsing')
                if row['kind']=='text':
                    blocks=[{'page':None,'text':path.read_text(encoding='utf-8-sig'),'kind':'text'}]
                else:
                    blocks=self.parser.parse(path,row['name'],lambda job:self.update(doc_id,provider_job=job))
                chunks=split_blocks(blocks)
                metrics['parse_ms']=round((perf_counter()-began)*1000)
                # A single local model budget is shared with conversation generation.
                self.update(doc_id,status='waiting_model')
                with self.model_lock:
                    rewrite_began=perf_counter();self.update(doc_id,status='rewriting')
                    for chunk in chunks:
                        rewritten,status=rewrite_text(chunk['original_text'],self.instruction)
                        chunk.update(rewritten_text=rewritten,rewrite_status=status,
                                     source=f"cragdoc:{doc_id}:{chunk['block_id']}")
                    metrics['rewrite_ms']=round((perf_counter()-rewrite_began)*1000)
                    metrics['rewrite_fallbacks']=sum(c['rewrite_status']=='original_fallback' for c in chunks)
                metrics['total_ms']=round((perf_counter()-began)*1000)
                with closing(self.connect()) as db, db:
                    for c in chunks:
                        db.execute('INSERT INTO evidence VALUES(?,?,?,?,?,?,?)',
                                   (c['source'],doc_id,c['block_id'],c['original_text'],c['rewritten_text'],c['page'],c['rewrite_status']))
                    db.execute("UPDATE documents SET status='ready',chunks=?,metrics=? WHERE id=?",(len(chunks),json.dumps(metrics),doc_id))
            except Exception as error:
                logging.warning('Document processing failed (%s)',type(error).__name__)
                message=str(error) if isinstance(error,DocumentError) else '文件處理失敗；原始附件保留。'
                metrics['total_ms']=round((perf_counter()-began)*1000)
                self.update(doc_id,status='failed',error=message,metrics=json.dumps(metrics))

    def context(self,owner,ids):
        """Return only explicitly selected attachments, with a strict prompt budget.

        Old indices tables/files are retained for recovery, never opened or searched.
        A1..An denotes user attachments; S1..Sn is reserved for knowledge retrieval.
        """
        import re
        if (not isinstance(ids,list) or len(ids)>3 or
            any(not isinstance(i,str) or not re.fullmatch(r'[A-Za-z0-9_-]{22}',i) for i in ids) or
            len(set(ids))!=len(ids)):
            raise DocumentError(400,'每則問題最多選取 3 份附件，附件 ID 不可重複。')
        sources=[];attachments=[]
        # Divide equally so a long PDF cannot crowd every other attachment out.
        per_file=6000//max(1,len(ids))
        with closing(self.connect()) as db:
            for doc_id in ids:
                doc=self.get(owner,doc_id)
                if doc['status']!='ready':
                    raise DocumentError(409,'附件仍在處理或解析失敗，請完成處理後再送出。')
                remaining=per_file;included=0;partial=False
                for row in db.execute('SELECT * FROM evidence WHERE document_id=? ORDER BY rowid',(doc_id,)):
                    if remaining<=0:break
                    original=row['original_text'];text=original[:remaining];remaining-=len(text);included+=1
                    partial=partial or len(text)<len(original)
                    page=row['page'];url=f'/api/documents/{doc_id}/original'
                    if page and doc['kind']=='pdf':url+=f'#page={page}'
                    sources.append({'label':f'A{len(sources)+1}','key':row['source'],
                        'document_id':doc_id,'name':doc['name']+(f' · 第 {page} 頁' if page else ''),
                        'kind':doc['kind'],'page':page,'text':text,
                        'rewrite':row['rewritten_text'][:len(text)],'url':url,'origin':'user_attachment'})
                if not included:raise DocumentError(409,'附件沒有可使用的解析內容，請重新上傳。')
                omitted=max(0,doc['chunks']-included)
                attachments.append({'id':doc_id,'name':doc['name'],'kind':doc['kind'],
                                    'truncated':partial or omitted>0,'omitted_chunks':omitted})
        return {'sources':sources,'attachments':attachments}
