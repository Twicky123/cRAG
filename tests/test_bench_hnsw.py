"""Benchmark contract: executable-only peak memory, separate methods, CSV completeness."""
import csv
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent

class BenchmarkTest(unittest.TestCase):
    def test_peak_excludes_parent_and_metrics_are_complete(self):
        held=bytearray(80*1024*1024)
        with tempfile.TemporaryDirectory(prefix="crag-bench-test-") as tmp:
            db=Path(tmp)/"test.db"
            cmd=[str(ROOT/"bench/bench_hnsw"),"build",str(db),"100","24","5","10","clustered","42","0"]
            result=json.loads(subprocess.check_output(cmd,text=True))
            self.assertLess(result["peak_rss_kib"],len(held)//1024)
            subprocess.run(["python3",str(ROOT/"bench/run_hnsw.py"),"--out",str(Path(tmp)/"metrics"),
                            "--sizes","100","--dim","24","--queries","5","--trials","1"],check=True)
            out=Path(tmp)/"metrics"
            with (out/"queries.csv").open() as f: queries=list(csv.DictReader(f))
            with (out/"runs.csv").open() as f: runs=list(csv.DictReader(f))
            self.assertEqual(len(queries),20)
            self.assertEqual(len(runs),4)
            self.assertTrue(all(float(q["recall_at_k"])==1 for q in queries))
            self.assertTrue(json.loads((out/"metadata.json").read_text())["completed_utc"])

if __name__=="__main__": unittest.main(verbosity=2)
