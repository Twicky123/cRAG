import copy,unittest
from finalize_financebench150 import attach_classifications
from run_quality import digest,context_hash
class FrozenClassificationTests(unittest.TestCase):
    def setUp(self):
        self.answers=[{'id':str(i),'answer':'reply','question':'q','sources':[]} for i in range(2)]
        self.rows=[{'id':a['id'],'answer_sha256':digest(a['answer'].encode()),'context_sha256':context_hash(a),'category':('correct','failed_to_answer')[i],'reason':'reviewed'} for i,a in enumerate(self.answers)]
    def test_hallucination_exclusion_does_not_change_answer_denominator(self):
        original={'accuracy':{'f1':.4},'hallucination':{'excluded_cases':1}}
        result=attach_classifications(copy.deepcopy(original),self.answers,self.rows)
        self.assertEqual(result['answer_classification']['accuracy'],.5);self.assertEqual(result['answer_classification']['total'],2)
        self.assertEqual(result['accuracy'],original['accuracy']);self.assertEqual(result['hallucination'],original['hallucination'])
    def test_stale_answer_judgment_is_rejected(self):
        self.rows[0]['answer_sha256']='stale'
        with self.assertRaises(ValueError):attach_classifications({},self.answers,self.rows)
    def test_missing_or_duplicate_judgment_is_not_failed_to_answer(self):
        with self.assertRaises(ValueError):attach_classifications({},self.answers,self.rows[:1])
        with self.assertRaises(ValueError):attach_classifications({},self.answers,[self.rows[0],self.rows[0]])
    def test_unknown_class_cannot_be_silently_counted_wrong(self):
        self.rows[0]['category']='judge_error'
        with self.assertRaises(ValueError):attach_classifications({},self.answers,self.rows)
if __name__=='__main__':unittest.main()
