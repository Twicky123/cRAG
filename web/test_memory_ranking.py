from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest

from server import Memory,Chat
from types import SimpleNamespace
from memory_ranking import MemoryRanker, normalized


class RankingTests(unittest.TestCase):
    def setup_memory(self,d):
        memory=Memory(Path(d)/'chat.db');cid=memory.create('alice')
        for question,answer in [('budget','Budget is 450 USD.'),('weather','It is sunny.'),('boundary','Boundary memory.')]:
            session,_,_=memory.read('alice',cid,for_model=True)
            memory.save(session,question,answer,{},'',0)
        return memory,cid

    def embed(self,texts):
        result=[]
        for text in texts:
            if text=='latest':v=[1,0]
            elif 'budget' in text:v=[0.9,math.sqrt(1-0.9**2)]
            elif 'boundary' in text:v=[0.7,math.sqrt(1-0.7**2)]
            elif 'summary' in text:v=[0.1,math.sqrt(.99)]
            else:v=[0.2,math.sqrt(.96)]
            result.append(v)
        return result

    def test_threshold_is_inclusive_and_primary_gets_80_percent(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            result=MemoryRanker(memory,self.embed,'test-model').select('alice',cid,'latest','',0)
            self.assertEqual({m['id'] for m in result['primary']},{'turn:1','turn:3'})
            self.assertEqual(result['primary'][1]['similarity'],.7)
            self.assertAlmostEqual(sum(m['weight'] for m in result['primary']),.8,places=5)
            self.assertAlmostEqual(sum(m['weight'] for m in result['secondary']),.2,places=5)
            self.assertTrue(all(m['similarity']<.7 for m in result['secondary']))

    def test_vectors_persist_but_latest_query_is_always_recomputed(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d);calls=[]
            def embed(texts):calls.append(texts);return self.embed(texts)
            first=MemoryRanker(memory,embed,'test-model').select('alice',cid,'latest','',0)
            self.assertEqual(first['trace']['cache_misses'],3)
            calls.clear()
            second=MemoryRanker(Memory(memory.path),embed,'test-model').select('alice',cid,'latest','',0)
            self.assertEqual(second['trace']['cache_misses'],0)
            self.assertEqual(calls,[['latest']])

    def test_no_cross_owner_or_cross_conversation_memory(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d);ranker=MemoryRanker(memory,self.embed,'test-model')
            with self.assertRaises(Exception):ranker.select('bob',cid,'latest','',0)
            other=memory.create('alice')
            self.assertEqual(ranker.select('alice',other,'latest','',0)['trace']['candidate_count'],0)

    def test_no_high_similarity_never_promotes_low_memory(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            ranker=MemoryRanker(memory,lambda texts:[[1,0] if t=='latest' else [0,1] for t in texts],'unrelated')
            result=ranker.select('alice',cid,'latest','',0)
            self.assertEqual(result['primary'],[])
            self.assertLessEqual(len(result['secondary']),2)
            self.assertTrue(all(m['group']=='secondary' for m in result['secondary']))
            self.assertLessEqual(sum(m['weight'] for m in result['secondary']),.200001)
            self.assertLessEqual(sum(len(m['content']) for m in result['secondary']),480)

    def test_invalid_vectors_do_not_become_relevant(self):
        for value in ([0,0],[float('nan'),1],[float('inf'),1]):
            with self.assertRaises(ValueError):normalized(value)

    def test_model_change_invalidates_cache_and_context_is_bounded(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            MemoryRanker(memory,self.embed,'old-model').select('alice',cid,'latest','',0)
            result=MemoryRanker(memory,self.embed,'new-model').select('alice',cid,'latest','',0)
            self.assertEqual(result['trace']['cache_misses'],3)
            self.assertLessEqual(sum(len(m['content']) for m in result['primary']+result['secondary']),2400)

    def test_generation_uses_ranked_context_and_records_scores(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            chat=Chat(SimpleNamespace(),memory)
            chat.memory_ranker=MemoryRanker(memory,self.embed,'test-model')
            chat.search_plan=lambda *args:None
            prompts=[]
            chat.ollama=lambda messages,tokens:prompts.append(messages) or '450 USD'
            turn=chat.send('alice',cid,'latest','hybrid-hnsw')
            self.assertEqual(turn['memory_ranking']['primary_count'],2)
            self.assertIn('primary_memory',prompts[0][1]['content'])
            self.assertIn('450 USD',prompts[0][1]['content'])
            self.assertEqual(prompts[0][-1],{'role':'user','content':'latest'})
            self.assertEqual(len([m for m in prompts[0] if m['role']=='system']),1)

    def test_embedding_failure_retains_previous_memory_behavior(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            chat=Chat(SimpleNamespace(),memory)
            def fail(texts):raise OSError('offline')
            chat.memory_ranker=MemoryRanker(memory,fail,'test-model')
            chat.search_plan=lambda *args:None
            prompts=[];chat.ollama=lambda messages,tokens:prompts.append(messages) or '450 USD'
            turn=chat.send('alice',cid,'latest','hybrid-hnsw')
            self.assertEqual(turn['memory_ranking']['status'],'fallback')
            self.assertTrue(any('450 USD' in m['content'] for m in prompts[0]))

    def test_relevant_old_memory_can_outlive_recent_turn_window(self):
        with TemporaryDirectory() as d:
            memory,cid=self.setup_memory(d)
            for i in range(8):
                session,_,_=memory.read('alice',cid,for_model=True)
                memory.save(session,f'weather topic {i}','Sunny.',{},'',0)
            result=MemoryRanker(memory,self.embed,'test-model').select('alice',cid,'latest','',0)
            self.assertEqual(result['trace']['candidate_count'],11)
            self.assertIn('turn:1',[u['id'] for u in result['primary']])

if __name__=='__main__':unittest.main()
