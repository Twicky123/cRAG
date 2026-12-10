"""Secure Windows stdin envelope; credentials remain in the child environment."""
import json,os,runpy,sys
from pathlib import Path
configuration=json.load(sys.stdin)
key=configuration.pop('api_key','')
if not key or '\n' in key or '\r' in key:raise SystemExit('Groq key is missing or malformed')
os.environ['GROQ_API_KEY']=key
del key,configuration
root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root/'bench'));os.chdir(root)
sys.argv=[str(root/'bench/run_claim_review.py'),*sys.argv[1:]]
runpy.run_path(sys.argv[0],run_name='__main__')
