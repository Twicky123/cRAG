"""PowerShell-to-WSL key bridge; the key arrives over stdin, never argv or disk."""
from pathlib import Path
import json,os,runpy,sys

root=Path(__file__).resolve().parents[1]
if '--score-only' not in sys.argv:
    configuration=json.load(sys.stdin)
    key=configuration.pop('api_key','')
    if not isinstance(key,str) or not key.strip() or '\n' in key or '\r' in key:
        raise SystemExit('Groq API key is missing or malformed')
    os.environ['GROQ_API_KEY']=key.strip()
    del key,configuration
sys.path.insert(0,str(root/'bench'));os.chdir(root)
sys.argv=['bench/run_ragtruth.py',*sys.argv[1:]]
try:
    runpy.run_path(str(root/'bench/run_ragtruth.py'),run_name='__main__')
except Exception as error:
    print(f'{type(error).__name__}: {error}',flush=True)
    raise SystemExit(2)
