"""HTTPS Groq transport; credentials are process-only and never part of model input."""
import json,os,re,time
import urllib.error,urllib.request
from hallucination_judge import build_messages,validate_prediction,SCHEMA

MODEL='openai/gpt-oss-120b'
SETTINGS={'temperature':0,'seed':20261206,'max_completion_tokens':2048,'reasoning_effort':'low','include_reasoning':False}
ENDPOINT='https://api.groq.com/openai/v1/chat/completions'

class ConfigurationError(RuntimeError):pass
class ServiceDeferred(RuntimeError):pass
class InvalidPrediction(ValueError):
    def __init__(self,message,usage,content):
        super().__init__(message)
        self.usage=usage
        self.content=content[:16000]


def make_payload(messages,model=MODEL):
    return {'model':model,'messages':messages,'stream':False,**SETTINGS,
        'response_format':{'type':'json_schema','json_schema':{'name':'grounded_hallucinations','strict':True,'schema':SCHEMA}}}

def parse_response(raw,answer,validator=None):
    choice=raw['choices'][0]
    usage={**raw.get('usage',{}),'returned_model':raw.get('model'),'system_fingerprint':raw.get('system_fingerprint'),'request_id':raw.get('id')}
    content=choice.get('message',{}).get('content') or ''
    try:
        if choice.get('finish_reason')!='stop':raise ValueError('Groq did not finish a complete judge response')
        result=(validator or (lambda r:validate_prediction(r,answer)))(json.loads(content))
    except ValueError as error:raise InvalidPrediction(str(error),usage,content) from None
    return result,usage

def wait_seconds(value):
    try:return max(0,float(value))
    except (TypeError,ValueError):
        units={'ms':.001,'s':1,'m':60,'h':3600}
        return sum(float(n)*units[u] for n,u in re.findall(r'(\d+(?:\.\d+)?)(ms|s|m|h)',str(value)))

def wait(delay):
    if delay>180:raise ServiceDeferred('Groq quota wait exceeds 180 seconds; checkpoint preserved')
    while delay>0:
        chunk=min(30,delay)
        print(f'Groq rate limit: waiting {chunk:.2f}s before retry.',flush=True)
        time.sleep(chunk);delay-=chunk

def groq_judge(source,answer,model=MODEL):
    return groq_completion(build_messages(source,answer),lambda r:validate_prediction(r,answer),model=model)

def groq_completion(messages,validator,model=MODEL,*,schema=SCHEMA,max_completion_tokens=None):
    key=os.environ.get('GROQ_API_KEY','').strip()
    if not key:raise ConfigurationError('GROQ_API_KEY is not configured')
    payload=make_payload(messages,model)
    payload['response_format']['json_schema']['schema']=schema
    if schema is not SCHEMA:payload['response_format']['json_schema']['name']='atomic_claim_review'
    if max_completion_tokens is not None:payload['max_completion_tokens']=max_completion_tokens
    body=json.dumps(payload).encode()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    began=time.perf_counter()
    for attempt in range(7):
        req=urllib.request.Request(ENDPOINT,body,{'Content-Type':'application/json','Authorization':'Bearer '+key,'User-Agent':'Mozilla/5.0 (compatible; cRAG-evaluation/1.0)'})
        try:
            with opener.open(req,timeout=180) as response:
                headers={k.lower():v for k,v in response.headers.items() if k.lower().startswith('x-ratelimit-')}
                raw=json.load(response)
            try:
                result,usage=parse_response(raw,None,validator)
            except InvalidPrediction as error:
                error.usage.update(retries=attempt,rate_limits=headers,provider_round_trip_ms=(time.perf_counter()-began)*1000)
                raise
            usage.update(retries=attempt,rate_limits=headers,provider_round_trip_ms=(time.perf_counter()-began)*1000)
            return result,usage
        except urllib.error.HTTPError as error:
            error_body=error.read()
            error.close()
            if error.code in (401,403):raise ConfigurationError(f'Groq HTTP {error.code}: check API key/model access') from None
            if error.code==429:
                try:message=json.loads(error_body).get('error',{}).get('message','')
                except (ValueError,AttributeError):message=''
                if 'tokens per day' in message.lower() or re.search(r'\bTPD\b',message):
                    raise ServiceDeferred('Groq daily token quota reached; checkpoint preserved') from None
                if attempt==6:raise ServiceDeferred('Groq rate limit persisted after bounded retries; checkpoint preserved') from None
                delay=wait_seconds(error.headers.get('retry-after')) or wait_seconds(error.headers.get('x-ratelimit-reset-tokens')) or min(30,2**attempt)
                wait(delay);continue
            if 500<=error.code<600:
                if attempt==6:raise ServiceDeferred('Groq service unavailable; checkpoint preserved') from None
                wait(min(30,2**attempt));continue
            if error.code==400:
                try:message=json.loads(error_body).get('error',{}).get('message','')
                except (ValueError,AttributeError):message=''
                safe=re.sub(r'gsk_[A-Za-z0-9_-]+','[redacted]',message.replace(key,'[redacted]'))[:350]
                raise ConfigurationError(f'Groq HTTP 400: {safe}') from None
            raise ConfigurationError(f'Groq HTTP {error.code}') from None
        except urllib.error.URLError:
            if attempt==6:raise ServiceDeferred('Groq network unavailable; checkpoint preserved') from None
            wait(min(30,2**attempt))
