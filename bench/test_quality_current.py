import json,unittest
from unittest.mock import patch
from hallucination_judge import binary_metrics
from quality_metrics import hallucination_summary

class ExclusionTests(unittest.TestCase):
    def test_excluded_predictions_are_absent_from_primary_denominator(self):
        rows=[{'gold':True,'prediction':True}]*44+[{'gold':False,'prediction':True}]*13+[{'gold':True,'prediction':False}]*4+[{'gold':False,'prediction':False}]*33+[{'gold':True,'prediction':None}]*6
        m=binary_metrics(rows)
        self.assertEqual((m['scored'],m['excluded']),(94,6))
        self.assertAlmostEqual(m['accuracy_scored'],77/94)
        self.assertEqual(m['accuracy_all_cases'],.77)

    def test_invalid_ledgers_are_excluded_not_no_claim_answers(self):
        rows=[{'claims':[{'label':'supported'},{'label':'unsupported'}]}, {'claims':[],'no_claim_reason':'refusal'}, {'status':'excluded','exclusion_reason':'invalid_span','claims':[]}]
        m=hallucination_summary(rows)
        self.assertEqual(m['total_claims'],2);self.assertEqual(m['hallucination_rate'],.5)
        self.assertEqual(m['scored_cases'],2);self.assertEqual(m['excluded_cases'],1)
        self.assertEqual(m['cases_without_verifiable_claims'],1)
        self.assertEqual(m['excluded_reasons'],{'invalid_span':1})

class ClaimJudgeTests(unittest.TestCase):
    def setUp(self):
        self.case={'question':'Revenue?','answer':'Revenue is 7. Profit is 2.', 'sources':[{'label':'S1','text':'Revenue is 3. Profit is 2.'}], 'reference_answers':['DO_NOT_LEAK_GOLD']}

    def test_judge_input_excludes_gold_and_uses_only_actual_sources(self):
        from claim_judge import build_claim_messages
        text=json.dumps(build_claim_messages(self.case))
        self.assertNotIn('DO_NOT_LEAK_GOLD',text)
        self.assertIn('Revenue is 3.',text);self.assertIn('Revenue is 7.',text)

    def test_claim_and_quote_validation_prevents_invented_support(self):
        from claim_judge import validate_claims
        valid={'claims':[{'claim':'Revenue is 7.','span':'Revenue is 7.','label':'contradicted','reason':'3 vs 7','evidence':[{'source':'S1','quote':'Revenue is 3.'}]}],'no_claim_reason':''}
        validate_claims(self.case,valid)
        valid['claims'][0]['span']='revenue is 7.'
        with self.assertRaisesRegex(ValueError,'invalid_span'):validate_claims(self.case,valid)
        valid['claims'][0]['span']='Revenue is 7.'
        valid['claims'][0]['evidence'][0]['quote']='Revenue is 9.'
        with self.assertRaises(ValueError):validate_claims(self.case,valid)

    def test_custom_transport_preserves_usage_and_validates_complete_ledger(self):
        from groq_judge import groq_completion
        from claim_judge import CLAIM_SCHEMA,build_claim_messages,validate_claims
        from test_quality_groq import Reply,response
        import os
        result={'claims':[],'no_claim_reason':'No factual claim'}
        class Opener:
            def open(inner,request,**kwargs):
                payload=json.loads(request.data)
                self.assertEqual(payload['response_format']['json_schema']['schema'],CLAIM_SCHEMA)
                return Reply(response(json.dumps(result)))
        with patch.dict(os.environ,{'GROQ_API_KEY':'TEST_ONLY'}),patch('groq_judge.urllib.request.build_opener',return_value=Opener()):
            r,u=groq_completion(build_claim_messages(self.case),lambda r:validate_claims(self.case,r),schema=CLAIM_SCHEMA,max_completion_tokens=4096)
        self.assertEqual(r,result);self.assertEqual(u['total_tokens'],30)


class CurrentExportTests(unittest.TestCase):
    def test_complete_export_excludes_invalid_ledger_but_keeps_all_answer_scores(self):
        import csv,hashlib,tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from run_quality import export,context_hash
        from quality_metrics import answer_scores
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory);records=[];judgments=[]
            for i in range(2):
                r={'id':str(i),'question_type':'unit','question':'amount?','answer':'Cannot answer','reference_answers':['450'],'sources':[],'status':'ok','http_elapsed_ms':1,'query':'amount'}
                r['scores']=answer_scores(r['answer'],r['reference_answers']);records.append(r)
                a={'id':str(i),'answer_sha256':hashlib.sha256(r['answer'].encode()).hexdigest(),'context_sha256':context_hash(r),'judge_model':'openai/gpt-oss-120b','claims':[]}
                if i:a.update(status='excluded',exclusion_reason='invalid_span')
                else:a.update(status='ok',no_claim_reason='refusal')
                judgments.append(a)
            path=out/'judgments.jsonl';path.write_text(''.join(json.dumps(r)+'\n' for r in judgments))
            args=SimpleNamespace(out=out,judgments=path,score_only=False,seed=1,model='qwen2.5:3b',mode='hybrid-hnsw')
            with patch('builtins.print'):s=export(args,records,out,{'corpus':{}})
            self.assertEqual(s['status'],'complete_with_exclusions');self.assertEqual(s['accuracy']['questions'],2)
            self.assertEqual(s['hallucination']['scored_cases'],1);self.assertEqual(s['hallucination']['excluded_cases'],1)
            self.assertIsNone(s['hallucination']['hallucination_rate']);self.assertEqual(s['hallucination']['cases_without_verifiable_claims'],1)
            self.assertIn('openai/gpt-oss-120b',s['hallucination']['annotation_method'])
            with (out/'cases.csv').open() as f:rows=list(csv.DictReader(f))
            self.assertEqual(rows[1]['claim_review_status'],'excluded');self.assertEqual(rows[1]['total_claims'],'')


class PartialReviewTests(unittest.TestCase):
    def test_quota_pending_is_not_excluded_or_no_claim_refusal(self):
        m=hallucination_summary([{'claims':[{'label':'supported'}]}, {'status':'pending','claims':[],'pending_reason':'quota'}])
        self.assertEqual(m['total_claims'],1);self.assertEqual(m['scored_cases'],1)
        self.assertEqual(m['pending_cases'],1);self.assertEqual(m['excluded_cases'],0)
        self.assertEqual(m['cases_without_verifiable_claims'],0);self.assertEqual(m['claim_review_coverage'],.5)

    def test_partial_export_requires_explicit_flag_and_keeps_missing_case_pending(self):
        import csv,hashlib,tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from run_quality import export,context_hash
        from quality_metrics import answer_scores
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            r={'id':'1','question_type':'unit','question':'amount?','answer':'Cannot answer','reference_answers':['450'],'sources':[],'status':'ok','http_elapsed_ms':1,'query':'amount'}
            r['scores']=answer_scores(r['answer'],r['reference_answers']);records=[r,dict(r,id='2')]
            a={'id':'1','answer_sha256':hashlib.sha256(r['answer'].encode()).hexdigest(),'context_sha256':context_hash(r),'judge_model':'openai/gpt-oss-120b','claims':[],'no_claim_reason':'refusal','status':'ok'}
            path=out/'judgments.jsonl';path.write_text(json.dumps(a)+'\n')
            args=SimpleNamespace(out=out,judgments=path,score_only=False,seed=1,model='qwen2.5:3b',mode='hybrid-hnsw')
            with self.assertRaises(ValueError):export(args,records,out,{'corpus':{}})
            args.allow_partial_judgments=True
            with patch('builtins.print'):s=export(args,records,out,{'corpus':{}})
            self.assertEqual(s['status'],'partial_claim_review');self.assertEqual(s['accuracy']['questions'],2)
            self.assertEqual(s['hallucination']['pending_cases'],1);self.assertEqual(s['hallucination']['cases_without_verifiable_claims'],1)
            with (out/'cases.csv').open() as f:rows=list(csv.DictReader(f))
            self.assertEqual(rows[1]['claim_review_status'],'pending');self.assertEqual(rows[1]['total_claims'],'')

if __name__=='__main__':unittest.main()
