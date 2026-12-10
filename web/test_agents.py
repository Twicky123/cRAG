import json
import unittest
from agents import HierarchicalAgents
from parsers import DocumentError

class Library:
    def context(self,owner,ids):
        return {'attachments':[{'id':'a','name':'note.md','kind':'text','truncated':False}], 'sources':[{'label':'A1','name':'note.md','text':'Original budget 450','rewrite':'Budget 450','key':'attachment:a:1','kind':'text'}]} if ids else {'attachments':[],'sources':[]}

class AgentTests(unittest.TestCase):
    def engine(self,plan):
        calls=[]
        def search(q,m):
            calls.append((q,m))
            if 'fail' in q:raise OSError('timeout')
            return [{'key':'fiqa:1','name':'FiQA','text':'Knowledge evidence','kind':'text'}]
        engine=HierarchicalAgents(Library(),lambda *args:json.dumps(plan),search,lambda *args:args[-1])
        return engine,calls

    def test_attachments_rewrite_but_only_existing_knowledge_db_is_searched(self):
        engine,calls=self.engine({'needs_retrieval':True,'tasks':[{'query':'monthly budget 450'}]})
        result=engine.run('alice','',[],'Compare attached budget','hnsw',attachment_ids=['a'])
        self.assertEqual(calls,[('monthly budget 450','hnsw')])
        self.assertEqual([s['label'] for s in result['sources']],['S1'])
        self.assertEqual(result['attachment_sources'][0]['text'],'Original budget 450')
        self.assertEqual(result['attachment_sources'][0]['label'],'A1')
        self.assertEqual(result['agents'][0]['kind'],'knowledge')

    def test_no_attachment_does_not_use_old_uploads(self):
        engine,calls=self.engine({});result=engine.run('alice','',[],'What is a bond?','bm25')
        self.assertEqual(result['attachment_sources'],[]);self.assertEqual(len(calls),1)

    def test_attachment_only_retrieves_under_default_policy(self):
        engine,calls=self.engine({'needs_retrieval':False,'tasks':[]})
        result=engine.run('alice','',[],'Summarize attachment','bm25',attachment_ids=['a'])
        self.assertEqual(calls,[('Summarize attachment','bm25')]);self.assertTrue(result['attachment_sources'])

    def test_invalid_tasks_cannot_select_modal_index_or_tools(self):
        engine,calls=self.engine({'needs_retrieval':True,'tasks':[{'kind':'shell','query':'bad'}]*10})
        result=engine.run('alice','',[],'question','bm25',attachment_ids=['a'])
        self.assertEqual(len(calls),1);self.assertEqual(result['agents'][0]['kind'],'knowledge')

    def test_explicit_knowledge_request_cannot_be_vetoed_by_small_model(self):
        engine,calls=self.engine({'needs_retrieval':False,'tasks':[]})
        engine.legacy_plan=lambda *args:None
        result=engine.run('alice','',[],'Use FiQA to define an emergency fund','hnsw',attachment_ids=['a'])
        self.assertTrue(calls);self.assertTrue(result['sources'])

    def test_partial_and_total_failure(self):
        engine,calls=self.engine({'needs_retrieval':True,'tasks':[{'query':'good'},{'query':'fail'}]})
        result=engine.run('alice','',[],'question','hnsw',attachment_ids=['a'])
        self.assertEqual([a['status'] for a in result['agents']],['ok','failed'])
        engine,calls=self.engine({'needs_retrieval':True,'tasks':[{'query':'fail'}]})
        with self.assertRaises(DocumentError):engine.run('alice','',[],'question','hnsw',attachment_ids=['a'])

class ChatAttachmentTests(unittest.TestCase):
    def test_original_attachment_reaches_prompt_and_is_saved_only_on_selected_turn(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Lock
        from types import SimpleNamespace
        from documents import DocumentLibrary
        from parsers import LlamaParse
        from server import Chat,Memory
        with TemporaryDirectory() as d:
            memory=Memory(Path(d)/'chat.db');cid=memory.create('alice')
            chat=Chat(SimpleNamespace(),memory)
            lib=DocumentLibrary(Path(d)/'files',LlamaParse(''),lambda task,data,tokens:data['original'],Lock(),autostart=False)
            doc=lib.create('alice','note.md',b'Budget 450 USD');lib.process(doc['id'])
            prompts=[]
            chat.ollama=lambda messages,tokens:prompts.append(messages) or '450 USD [A1]'
            chat.agents=HierarchicalAgents(lib,lambda *args:'{"needs_retrieval":false,"tasks":[]}',lambda *args:[],lambda *args:None)
            turn=chat.send('alice',cid,'Read attached budget','hnsw',attachment_ids=[doc['id']])
            self.assertEqual(turn['attachments'][0]['id'],doc['id'])
            self.assertEqual(turn['sources'],[])
            self.assertIn('Budget 450 USD',prompts[0][1]['content'])
            self.assertNotIn('rewrite',prompts[0][1]['content'])
            later=chat.send('alice',cid,'Thanks','hnsw')
            self.assertEqual(later['attachment_sources'],[])
            self.assertEqual(memory.read('alice',cid)['turns'][0]['attachments'][0]['id'],doc['id'])

if __name__=='__main__':unittest.main()
