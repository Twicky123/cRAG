"""Resume identical requests while respecting Groq's daily-quota Retry-After."""
import io,json,os,re,runpy,sys,time,urllib.error,urllib.request
from pathlib import Path
from datetime import datetime,timezone,timedelta
cfg=json.load(sys.stdin);secret=cfg.pop('api_key','')
if not secret or '\n' in secret or '\r' in secret:raise SystemExit('Groq key missing or malformed')
os.environ['GROQ_API_KEY']=secret;del cfg,secret
root=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(root/'bench'));os.chdir(root)
import groq_judge
from run_quality import save,digest
out=Path(sys.argv[sys.argv.index('--out')+1]).resolve()
meta_path=out/'claims-review-v2-metadata.json'
meta=json.loads(meta_path.read_text());meta['transport_wrapper_sha256']=digest(Path(__file__).read_bytes());save(meta_path,meta)
prior_truncation='max completion tokens reached' in meta.get('deferred_reason','').lower()
retry_prior_truncation=[prior_truncation]
stats={'retries':0,'wait_seconds':0.0};factory=urllib.request.build_opener
def observed_factory(*args,**kwargs):
    opener=factory(*args,**kwargs);original_open=opener.open
    def open_with_quota_wait(*a,**kw):
        while True:
            try:return original_open(*a,**kw)
            except urllib.error.HTTPError as error:
                if error.code!=429:raise
                raw=error.read();error.close()
                try:message=json.loads(raw).get('error',{}).get('message','')
                except (ValueError,AttributeError):message=''
                if 'tokens per day' not in message.lower() and not re.search(r'\bTPD\b',message):
                    raise urllib.error.HTTPError(error.url,error.code,error.msg,error.headers,io.BytesIO(raw)) from None
                delay=groq_judge.wait_seconds(error.headers.get('retry-after'))
                match=re.search(r'try again in\s+([\dhms.]+)',message,re.I)
                if not delay and match:delay=groq_judge.wait_seconds(match.group(1).rstrip('.'))
                delay=max(1,delay or 300)+1;data={'retry_seconds':delay,'retry_utc':(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()}
                for name in ('Limit','Used','Requested'):
                    found=re.search(r'\b'+name+r'\s*:?\s*([\d.]+)',message,re.I)
                    if found:data[name.lower()]=float(found.group(1).rstrip('.'))
                latest=json.loads(meta_path.read_text());latest.update(status='waiting_for_quota',quota_wait=data);save(meta_path,latest)
                print('Daily quota reached; respecting provider Retry-After: '+json.dumps(data),flush=True);stats['retries']+=1
                while delay>0:
                    chunk=min(30,delay);time.sleep(chunk);stats['wait_seconds']+=chunk;delay-=chunk
                    print(f'Daily-quota wait remaining: {delay:.0f}s',flush=True)
    opener.open=open_with_quota_wait
    return opener
urllib.request.build_opener=observed_factory
original_completion=groq_judge.groq_completion
def completion_with_wait_usage(*args,**kwargs):
    before=dict(stats)
    cap_retries=0
    if retry_prior_truncation[0]:
        kwargs['max_completion_tokens']=6144;cap_retries=1;retry_prior_truncation[0]=False
    try:
        try:result,usage=original_completion(*args,**kwargs)
        except groq_judge.ConfigurationError as error:
            if 'max completion tokens reached' not in str(error).lower() or kwargs.get('max_completion_tokens',0)>=6144:raise
            kwargs['max_completion_tokens']=6144;cap_retries+=1
            print('Retrying identical H input with completion cap6144 after truncated JSON; no verdict was scored.',flush=True)
            result,usage=original_completion(*args,**kwargs)
    except groq_judge.InvalidPrediction as error:
        error.usage.update(daily_quota_retries=stats['retries']-before['retries'],daily_quota_wait_seconds=stats['wait_seconds']-before['wait_seconds']);raise
    usage.update(requested_max_completion_tokens=kwargs.get('max_completion_tokens'),completion_cap_retries=cap_retries,daily_quota_retries=stats['retries']-before['retries'],daily_quota_wait_seconds=stats['wait_seconds']-before['wait_seconds'])
    return result,usage
groq_judge.groq_completion=completion_with_wait_usage
sys.argv=[str(root/'bench/run_financebench_claims.py'),*sys.argv[1:]]
runpy.run_path(sys.argv[0],run_name='__main__')

