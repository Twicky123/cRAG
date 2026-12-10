import unittest
from quality_metrics import answer_scores,macro_scores,percentile,hallucination_summary,validate_annotation

class QualityMetricTests(unittest.TestCase):
    def test_duplicate_tokens_use_multiset_intersection(self):
        r=answer_scores('cash cash debt',['cash debt debt'])
        self.assertEqual((r['tp'],r['fp'],r['fn']),(2,1,1))
        self.assertAlmostEqual(r['precision'],2/3);self.assertAlmostEqual(r['recall'],2/3);self.assertAlmostEqual(r['f1'],2/3)
    def test_citations_are_not_answer_tokens_and_decimals_survive(self):
        self.assertEqual(answer_scores('$1,577.00 [S1]',['$1577'])['f1'],1)
        self.assertEqual(answer_scores('-2.5',['2.5'])['f1'],0)
        self.assertEqual(answer_scores('5.4',['54'])['f1'],0)
    def test_multiple_references_use_same_best_triplet(self):
        r=answer_scores('alpha beta',['alpha','alpha beta'])
        self.assertEqual(r['reference_index'],1);self.assertEqual(r['f1'],1)
    def test_empty_refusal_and_zero_overlap_are_zero(self):
        for prediction,reference in [('', '450'),('unknown','450'),('', '')]:
            r=answer_scores(prediction,[reference]);self.assertEqual(r['f1'],0)
    def test_macro_f1_is_mean_of_question_f1(self):
        rs=[answer_scores('alpha beta',['alpha']),answer_scores('no overlap',['correct'])]
        r=macro_scores(rs);self.assertAlmostEqual(r['f1'],1/3);self.assertEqual(r['questions'],2)
    def test_percentiles_follow_nearest_rank(self):
        self.assertEqual(percentile(list(range(1,51)),.9),45)
        self.assertIsNone(percentile([], .9))
    def test_claim_rate_and_no_claim_denominator(self):
        r=hallucination_summary([{'claims':[{'label':'supported'},{'label':'unsupported'},{'label':'contradicted'}]}, {'claims':[]}])
        self.assertEqual(r['total_claims'],3);self.assertAlmostEqual(r['hallucination_rate'],2/3)
        self.assertIsNone(hallucination_summary([{'claims':[]}])['hallucination_rate'])
    def test_pending_is_not_implicitly_supported(self):
        with self.assertRaises(ValueError):hallucination_summary([{'claims':[{'label':'pending'}]}])
    def test_support_quote_must_be_present_in_actual_visible_context(self):
        case={'answer':'Revenue was 450 USD.','sources':[{'label':'S1','text':'Revenue was 450 USD in 2020.'}]}
        ann={'claims':[{'span':'Revenue was 450 USD.','claim':'Revenue was 450 USD.','label':'supported','reason':'Direct text','evidence':[{'source':'S1','quote':'Revenue was 450 USD'}]}]}
        validate_annotation(case,ann)
        ann['claims'][0]['evidence'][0]['quote']='Revenue was 900 USD'
        with self.assertRaises(ValueError):validate_annotation(case,ann)
    def test_formula_explicitly_supplied_in_question_is_visible_context(self):
        case={'question':'Define working capital as assets minus liabilities.','answer':'Working capital is assets minus liabilities.','sources':[]}
        annotation={'claims':[{'span':'assets minus liabilities','claim':'Working capital uses the supplied formula','label':'supported','reason':'Explicit question definition','evidence':[{'source':'Q','quote':'Define working capital as assets minus liabilities.'}]}]}
        validate_annotation(case,annotation)

    def test_claims_cannot_be_invented_by_judge(self):
        case={'answer':'450 USD','sources':[]}
        with self.assertRaises(ValueError):validate_annotation(case,{'claims':[{'span':'900 USD','claim':'Wrong','label':'unsupported','reason':'No evidence','evidence':[]}]})

class CachedScoringTests(unittest.TestCase):
    def test_cached_scoring_needs_no_model_and_recomputes_from_frozen_reference(self):
        import hashlib,json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        import run_quality
        with TemporaryDirectory() as directory:
            root=Path(directory);out=root/'report';out.mkdir()
            data=root/'data/evaluation/financebench';data.mkdir(parents=True)
            dataset=b'{"financebench_id":"q1","question":"amount?","answer":"450"}\n'
            (data/'financebench_open_source.jsonl').write_bytes(dataset)
            raw=root/'data/evaluation/runs/report';raw.mkdir(parents=True)
            record={'id':'q1','question':'amount?','reference_answers':['450'],'answer':'450 [S1]','sources':[],'scores':{'f1':0}}
            (raw/'answers.jsonl').write_text(json.dumps(record)+'\n')
            meta={'signature':{'sample_ids':['q1'],'mode':'hnsw','model':'local-test','seed':1,'dataset_sha256':hashlib.sha256(dataset).hexdigest()}}
            (out/'metadata.json').write_text(json.dumps(meta))
            (root/'bench').mkdir()
            for name in ('quality_metrics.py','run_quality.py'):(root/'bench'/name).write_text('test')
            args=SimpleNamespace(out=out,samples=1,seed=1,mode='hnsw',model='local-test')
            with patch.object(run_quality,'ROOT',root),patch.object(run_quality,'DATASET_SHA256',hashlib.sha256(dataset).hexdigest()),patch.object(run_quality,'export') as export,patch('urllib.request.OpenerDirector.open',side_effect=AssertionError('No model/network allowed')):
                run_quality.score_cached(args)
            self.assertEqual(export.call_args.args[1][0]['scores']['f1'],1)

if __name__=='__main__':unittest.main()
