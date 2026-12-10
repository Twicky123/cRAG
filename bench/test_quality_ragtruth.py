import json,unittest
from hallucination_judge import build_messages,validate_prediction,binary_metrics,PROMPT
from run_ragtruth import select_cases

class JudgeTests(unittest.TestCase):
    def test_model_input_does_not_include_labels_or_annotator_metadata(self):
        source={'task_type':'QA','source_info':{'question':'How many?','passages':'There are 3.'},'prompt':'LEAKED SECRET','labels':[{'text':'SECRET_LABEL'}]}
        messages=build_messages(source,'There are 7.')
        text=json.dumps(messages)
        self.assertNotIn('LEAKED SECRET',text);self.assertNotIn('SECRET_LABEL',text)
        self.assertIn('There are 3.',text);self.assertIn('There are 7.',text)

    def test_only_literal_response_spans_are_valid(self):
        valid={'hallucinations':[{'span':'7','type':'contradicted','reason':'source says 3'}]}
        self.assertEqual(validate_prediction(valid,'There are 7.')['hallucinations'][0]['start'],10)
        with self.assertRaises(ValueError):validate_prediction(valid,'There are 3.')
        with self.assertRaises(ValueError):validate_prediction({'hallucinations':'no'},'ok')
        with self.assertRaises(ValueError):validate_prediction({'hallucinations':[{'span':'ok','type':'supported','reason':'yes'}]},'ok')

    def test_failures_are_abstentions_not_negative_predictions(self):
        rows=[{'gold':True,'prediction':True},{'gold':False,'prediction':True},{'gold':True,'prediction':False},{'gold':False,'prediction':False},{'gold':True,'prediction':None}]
        m=binary_metrics(rows)
        self.assertEqual((m['tp'],m['fp'],m['fn'],m['tn']),(1,1,1,1))
        self.assertEqual(m['failed'],1);self.assertEqual(m['coverage'],.8)
        self.assertEqual(m['accuracy_all_cases'],.4);self.assertEqual(m['f1_valid'],.5)

    def test_sampling_is_fixed_test_only_balanced_and_source_unique(self):
        sources={};responses=[]
        for task in ('QA','Summary','Data2txt'):
            for i in range(12):
                sid=task+str(i);sources[sid]={'task_type':task,'source_info':'evidence'}
                for bad in (False,True):
                    responses.append({'id':sid+str(bad),'source_id':sid,'split':'test','quality':'good','response':'Answer','labels':[{'text':'Answer'}] if bad else []})
        responses.append(dict(responses[0],id='train-leak',split='train'))
        a,stats=select_cases(responses,sources,12,20261206)
        b,_=select_cases(list(reversed(responses)),sources,12,20261206)
        self.assertEqual([r['id'] for r in a],[r['id'] for r in b])
        self.assertEqual(sum(bool(r['labels']) for r in a),6)
        self.assertEqual(len({r['source_id'] for r in a}),12)
        self.assertTrue(all(r['split']=='test' for r in a))

    def test_oversized_inputs_are_excluded_not_truncated(self):
        s={'task_type':'Summary','source_info':'x'*13000}
        with self.assertRaises(ValueError):build_messages(s,'answer')

if __name__=='__main__':unittest.main()
