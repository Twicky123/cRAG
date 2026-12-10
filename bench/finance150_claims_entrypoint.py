import json,os,runpy,sys
from pathlib import Path
cfg=json.load(sys.stdin);secret=cfg.pop('api_key','')
if not secret or '\n' in secret or '\r' in secret:raise SystemExit('Groq key missing or malformed')
os.environ['GROQ_API_KEY']=secret;del cfg,secret
root=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(root/'bench'));os.chdir(root)
sys.argv=[str(root/'bench/run_financebench_claims.py'),*sys.argv[1:]]
runpy.run_path(sys.argv[0],run_name='__main__')
