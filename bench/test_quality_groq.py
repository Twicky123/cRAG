import io,json,os,unittest,urllib.error
from unittest.mock import patch
from groq_judge import make_payload,parse_response,groq_judge,ConfigurationError

SOURCE={'task_type':'QA','source_info':{'question':'How many?','passages':'There are 3.'}}
def response(content='{"hallucinations":[]}',finish='stop'):
    return {'id':'test-call','model':'openai/gpt-oss-120b','system_fingerprint':'fp-test',
        'choices':[{'finish_reason':finish,'message':{'content':content,'reasoning':'PRIVATE_REASONING'}}],
        'usage':{'prompt_tokens':20,'completion_tokens':10,'total_tokens':30}}

class Reply(io.BytesIO):
    headers={}
    def __init__(self,data):super().__init__(json.dumps(data).encode())

class GroqTests(unittest.TestCase):
    def test_payload_keeps_prompt_and_schema_without_credentials(self):
        from hallucination_judge import build_messages
        p=make_payload(build_messages(SOURCE,'There are 7.'),'openai/gpt-oss-120b')
        self.assertEqual(p['messages'],build_messages(SOURCE,'There are 7.'))
        self.assertTrue(p['response_format']['json_schema']['strict'])
        self.assertFalse(p['include_reasoning'])
        self.assertEqual(p['reasoning_effort'],'low')
        self.assertNotIn('api_key',json.dumps(p));self.assertNotIn('options',p)

    def test_response_validation_discards_reasoning_and_preserves_usage(self):
        p,u=parse_response(response(), 'There are 7.')
        self.assertEqual(p,{'hallucinations':[]})
        self.assertEqual(u['total_tokens'],30)
        self.assertNotIn('PRIVATE_REASONING',json.dumps((p,u)))
        with self.assertRaises(ValueError):parse_response(response(finish='length'),'text')
        bad='{"hallucinations":[{"span":"invented","type":"unsupported","reason":"missing"}]}'
        with self.assertRaises(ValueError):parse_response(response(bad),'text')

    def test_missing_key_fails_before_network(self):
        with patch.dict(os.environ,{},clear=True),patch('groq_judge.urllib.request.build_opener') as network:
            with self.assertRaises(ConfigurationError):groq_judge(SOURCE,'There are 7.')
            network.assert_not_called()

    def test_authentication_error_is_sanitized_and_not_retried(self):
        class Opener:
            calls=0
            def open(self,*args,**kwargs):
                self.calls+=1
                raise urllib.error.HTTPError('https://api.groq.com',401,'PRIVATE_SECRET',{},io.BytesIO(b'PRIVATE_SECRET'))
        opener=Opener()
        with patch.dict(os.environ,{'GROQ_API_KEY':'FAKE_SECRET'}),patch('groq_judge.urllib.request.build_opener',return_value=opener):
            with self.assertRaises(ConfigurationError) as error:groq_judge(SOURCE,'There are 7.')
        self.assertNotIn('PRIVATE_SECRET',str(error.exception));self.assertNotIn('FAKE_SECRET',str(error.exception))
        self.assertEqual(opener.calls,1)

    def test_rate_limit_retries_same_payload_then_succeeds(self):
        class Opener:
            requests=[]
            def open(self,request,**kwargs):
                assert request.get_header('User-agent'), 'API client must identify itself to Groq'
                self.requests.append(request.data)
                if len(self.requests)==1:raise urllib.error.HTTPError(request.full_url,429,'limit',{'retry-after':'0.01'},io.BytesIO(b'{"error":{"message":"TPM limit"}}'))
                return Reply(response())
        opener=Opener();waits=[]
        with patch.dict(os.environ,{'GROQ_API_KEY':'FAKE_SECRET'}),patch('groq_judge.urllib.request.build_opener',return_value=opener),patch('groq_judge.time.sleep',side_effect=waits.append):
            p,u=groq_judge(SOURCE,'There are 7.')
        self.assertEqual(opener.requests[0],opener.requests[1]);self.assertEqual(len(waits),1)
        self.assertEqual(u['retries'],1)


    def test_invalid_spans_still_preserve_token_usage(self):
        bad='{"hallucinations":[{"span":"invented","type":"unsupported","reason":"missing"}]}'
        with self.assertRaises(ValueError) as error:parse_response(response(bad),'text')
        self.assertEqual(error.exception.usage['total_tokens'],30)
        self.assertNotIn('PRIVATE_REASONING',error.exception.content)

    def test_legacy_frozen_scoring_needs_no_key_or_network(self):
        import tempfile,hashlib
        from pathlib import Path
        from types import SimpleNamespace
        import run_ragtruth as runner
        from hallucination_judge import build_messages,PROMPT
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);out=root/'docs/benchmarks/legacy';out.mkdir(parents=True)
            private=root/'data/evaluation/runs/legacy';private.mkdir(parents=True)
            rows=[];sources={};records=[]
            for i in range(6):
                sid=str(i);source=dict(SOURCE);sources[sid]=source
                rows.append({'id':sid,'source_id':sid,'split':'test','quality':'good','response':'There are 7.','labels':[{'text':'7'}] if i%2 else []})
                inp=hashlib.sha256(json.dumps(build_messages(source,'There are 7.'),ensure_ascii=False).encode()).hexdigest()
                records.append({'id':sid,'source_id':sid,'input_sha256':inp,'status':'ok','result':{'hallucinations':[]},'elapsed_ms':1})
            meta={'signature':{'ids':[str(i) for i in range(6)],'seed':20261206,'model':'qwen2.5:3b'},'sampling':{},'prompt':PROMPT}
            (out/'metadata.json').write_text(json.dumps(meta))
            (private/'predictions.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
            args=SimpleNamespace(out=out,samples=6,seed=20261206,model=None,provider=None)
            with patch.object(runner,'ROOT',root),patch.object(runner,'load_dataset',return_value=(rows,sources)),patch.dict(os.environ,{},clear=True),patch('urllib.request.build_opener',side_effect=AssertionError('No network during frozen scoring')):
                with patch('builtins.print'):
                    runner.score_cached(args)
            result=json.loads((out/'summary.json').read_text())
            self.assertEqual(result['model'],'qwen2.5:3b')
            self.assertEqual(result['metrics']['accuracy_all_cases'],.5)
            self.assertEqual(json.loads((out/'metadata.json').read_text()),meta)


    def test_daily_quota_stops_without_retrying_or_returning_negative(self):
        from groq_judge import ServiceDeferred
        class Opener:
            calls=0
            def open(self,request,**kwargs):
                self.calls+=1
                raise urllib.error.HTTPError(request.full_url,429,'quota',{},io.BytesIO(b'{"error":{"message":"tokens per day (TPD) exceeded"}}'))
        opener=Opener()
        with patch.dict(os.environ,{'GROQ_API_KEY':'FAKE_SECRET'}),patch('groq_judge.urllib.request.build_opener',return_value=opener),patch('groq_judge.time.sleep') as wait:
            with self.assertRaises(ServiceDeferred):groq_judge(SOURCE,'There are 7.')
        self.assertEqual(opener.calls,1);wait.assert_not_called()

    def test_persistent_rate_limit_has_bounded_attempts(self):
        from groq_judge import ServiceDeferred
        class Opener:
            calls=0
            def open(self,request,**kwargs):
                self.calls+=1
                raise urllib.error.HTTPError(request.full_url,429,'quota',{'retry-after':'0.01'},io.BytesIO(b'{}'))
        opener=Opener()
        with patch.dict(os.environ,{'GROQ_API_KEY':'FAKE_SECRET'}),patch('groq_judge.urllib.request.build_opener',return_value=opener),patch('groq_judge.time.sleep'),patch('builtins.print'):
            with self.assertRaises(ServiceDeferred):groq_judge(SOURCE,'There are 7.')
        self.assertEqual(opener.calls,7)

    def test_provider_duration_headers_are_parsed(self):
        from groq_judge import wait_seconds
        self.assertEqual(wait_seconds('1m3.5s'),63.5)
        self.assertEqual(wait_seconds('500ms'),.5)
        self.assertEqual(wait_seconds('2'),2)

if __name__=='__main__':unittest.main()
