import copy,json,unittest
from run_quality import sample
from financebench_judge import build_h_messages,build_a_messages,resolve_claims,classification_summary,validate_batch

class FinanceBench150Tests(unittest.TestCase):
    def setUp(self):
        self.case={'id':'q1','question':'Revenue?','answer':'Revenue was 7.\nProfit was 2.', 'sources':[{'label':'S1','name':'ACME 2022','text':'Revenue was 3.\n   Profit was 2.'}],'reference_answers':['GOLD_CANARY'],'justification':'JUSTIFICATION_CANARY'}

    def test_all150_selected_once_and_all_question_types_present(self):
        rows=[{'financebench_id':str(i),'question_type':('domain','metrics','novel')[i//50]} for i in range(150)]
        selected=sample(rows,150,20261206)
        self.assertEqual(len({r['financebench_id'] for r in selected}),150)

    def test_hallucination_phase_never_sees_gold(self):
        text=json.dumps(build_h_messages([self.case]))
        self.assertNotIn('GOLD_CANARY',text);self.assertNotIn('JUSTIFICATION_CANARY',text)
        self.assertIn('Revenue was 3.',text);self.assertIn('Revenue was 7.',text)

    def test_accuracy_reuses_exact_h_prefix_without_h_decisions(self):
        h=build_h_messages([self.case]);a=build_a_messages([self.case],{'q1':{'answer':'GOLD_CANARY','justification':'JUSTIFICATION_CANARY'}})
        self.assertEqual(a[:-1],h)
        self.assertIn('GOLD_CANARY',a[-1]['content']);self.assertIn('JUSTIFICATION_CANARY',a[-1]['content'])
        self.assertEqual([r['role'] for r in a],['system','user','user'])

    def test_ids_resolve_original_literal_spans_and_evidence(self):
        row={'id':'q1','category':'not_scored','reason':'','claims':[{'a':0,'c':'Revenue was7','v':'contradicted','e':[1],'r':'Source says3'}]}
        resolved=resolve_claims(self.case,row)
        self.assertEqual(resolved['claims'][0]['span'],'Revenue was 7.')
        self.assertEqual(resolved['claims'][0]['evidence'][0]['quote'],self.case['sources'][0]['text'])
        self.assertEqual(resolved['claims'][0]['evidence'][0]['source'],'S1')
        row['claims'][0]['a']=99
        with self.assertRaisesRegex(ValueError,'invalid_span'):resolve_claims(self.case,row)

    def test_unknown_evidence_and_unsupported_support_are_rejected(self):
        row={'id':'q1','category':'not_scored','reason':'','claims':[{'a':0,'c':'Revenue was7','v':'supported','e':[],'r':'Direct'}]}
        with self.assertRaises(ValueError):resolve_claims(self.case,row)
        row['claims'][0]['e']=[7]
        with self.assertRaisesRegex(ValueError,'invalid_evidence'):resolve_claims(self.case,row)

    def test_no_claim_refusal_has_reason_and_no_zero_rate(self):
        result=resolve_claims(self.case,{'id':'q1','category':'not_scored','reason':'Pure refusal','claims':[]})
        self.assertEqual(result['claims'],[]);self.assertEqual(result['no_claim_reason'],'Pure refusal')

    def test_three_categories_use_full_cohort_and_ungraded_is_separate(self):
        m=classification_summary([{'category':'correct'},{'category':'incorrect'},{'category':'failed_to_answer'}],4)
        self.assertEqual(m['correct'],1);self.assertEqual(m['incorrect'],1);self.assertEqual(m['failed_to_answer'],1)
        self.assertEqual(m['ungraded'],1);self.assertEqual(m['accuracy'],.25);self.assertFalse(m['complete'])

    def test_wrong_phase_or_duplicate_ids_never_score(self):
        r={'results':[{'id':'q1','category':'failed_to_answer','claims':[],'reason':'Refusal'}]}
        validate_batch(r,['q1'],'A')
        with self.assertRaises(ValueError):validate_batch(r,['q1'],'H')
        r['results'].append(copy.deepcopy(r['results'][0]))
        with self.assertRaises(ValueError):validate_batch(r,['q1'],'A')

if __name__=='__main__':unittest.main()
