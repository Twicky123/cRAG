import json,unittest
from financebench_claim_ids import build_h_messages,H_SCHEMA,validate_h_batch,resolve_claims
class ExplicitClaimIDTests(unittest.TestCase):
    def setUp(self):self.case={'id':'q','question':'amount?','answer':'Revenue was 7.\nProfit was 2.','sources':[{'label':'S1','text':'Revenue was 3.\n Profit was 2.'}],'reference_answers':['GOLD_CANARY']}
    def test_input_explicitly_numbers_every_answer_line(self):
        messages=build_h_messages([self.case]);data=json.loads(messages[1]['content'])
        self.assertEqual(data['cases'][0]['answer_spans'][0],{'id':0,'text':'Revenue was 7.'})
        self.assertNotIn('GOLD_CANARY',json.dumps(messages));self.assertNotIn('category',json.dumps(H_SCHEMA))
    def test_only_grounded_claim_schema_is_accepted(self):
        r={'results':[{'id':'q','claims':[{'a':0,'c':'Revenue was7','v':'contradicted','e':[1],'r':'Source says3'}],'no_claim_reason':''}]}
        validate_h_batch(r,['q']);a=resolve_claims(self.case,r['results'][0]);self.assertEqual(a['claims'][0]['span'],'Revenue was 7.')
        r['results'][0]['claims'][0]['a']=99
        with self.assertRaisesRegex(ValueError,'invalid_span'):resolve_claims(self.case,r['results'][0])
if __name__=='__main__':unittest.main()
