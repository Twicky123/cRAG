import unittest
from types import SimpleNamespace
from server import Chat
from agents import HierarchicalAgents

class RetrievalPolicyTests(unittest.TestCase):
    def chat(self, reply):
        chat=Chat(SimpleNamespace(),None)
        calls=[]
        chat.ollama=lambda *args: calls.append(args) or reply
        return chat,calls

    def test_model_false_cannot_veto_financial_query(self):
        chat,_=self.chat('{"needs_fiqa":false,"query":"AMCOR quick ratio FY2023 FY2022"}')
        self.assertEqual(chat.search_plan('',[],'Has AMCOR quick ratio improved?'),'AMCOR quick ratio FY2023 FY2022')

    def test_empty_or_invalid_rewrite_falls_back_to_question(self):
        for reply in ('{"needs_fiqa":false,"query":""}','not JSON','{"query":null}'):
            with self.subTest(reply=reply):
                chat,_=self.chat(reply)
                self.assertEqual(chat.search_plan('',[],'What is FY2019 fixed asset turnover?'),'What is FY2019 fixed asset turnover?')

    def test_only_clear_greetings_and_translations_skip_without_model(self):
        for question in ('你好！',' Hello! ','Translate into French: hello','請翻譯成英文：你好','請幫我將以下內容翻譯成英文：你好'):
            with self.subTest(question=question):
                chat,calls=self.chat('{"query":"unexpected"}')
                self.assertIsNone(chat.search_plan('',[],question))
                self.assertEqual(calls,[])

    def test_mixed_and_memory_requests_retrieve_by_default(self):
        for question in ('Hello, what is a bond?','Translate and explain this company revenue','How much did I say?','Summarize attachment','Translate into English: 你好. Also calculate AMCOR revenue.','請翻譯成英文：你好，並且查詢 AMCOR 財報'):
            with self.subTest(question=question):
                chat,_=self.chat('{"needs_fiqa":false,"query":""}')
                self.assertEqual(chat.search_plan('',[],question),question)

    def test_attachment_rewriter_cannot_veto_or_return_empty_tasks(self):
        engine=HierarchicalAgents(None,lambda *args:'{"needs_retrieval":false,"tasks":[]}',None,lambda *args:None)
        self.assertEqual(engine.plan('',[],'Read this attachment',{'sources':[{'name':'a','text':'budget','rewrite':'budget'}],'attachments':[]}),[{'query':'Read this attachment'}])

    def test_legacy_none_cannot_veto_non_exempt_request(self):
        engine=HierarchicalAgents(None,None,None,lambda *args:None)
        self.assertEqual(engine.plan('',[],'What did I say?',{'sources':[]}),[{'query':'What did I say?'}])

if __name__=='__main__':unittest.main()
