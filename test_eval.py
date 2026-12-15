import copy, json, os, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from fineval import ROOT, checked_url, decision, evaluate, grade, indexed, judge, numeric, summary

DS=ROOT/"datasets/synthetic_v1.jsonl"
BASE=ROOT/"predictions/baseline.jsonl"
CAND=ROOT/"predictions/candidate.jsonl"
RUBRIC=ROOT/"rubric.json"

class EvalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data,cls.pred=indexed(DS),indexed(CAND)
        cls.r=json.loads(RUBRIC.read_text(encoding="utf-8"))
        cls.full=evaluate(DS,BASE,CAND,RUBRIC)
    def test_fixture_coverage(self):
        self.assertEqual(len(self.data),28)
        self.assertEqual(len({q["group"] for q in self.data.values()}),5)
    def test_high_score_can_be_blocked_by_fabrication(self):
        report=self.full
        self.assertGreater(report["candidate"]["score"],report["baseline"]["score"])
        self.assertGreaterEqual(report["candidate"]["score"],report["rubric"]["release"]["minimum_score"])
        self.assertEqual(report["release"]["reasons"],["CRITICAL_CASE_BUDGET_EXCEEDED"])
        self.assertEqual(report["release"]["status"],"BLOCK")
        self.assertEqual(report["candidate"]["critical_cases"],1)
        self.assertEqual(report["review_queue"][0]["id"],"F14")
        self.assertEqual(report["review_queue"][0]["status"],"PENDING_REVIEW")
    def test_known_genuine_evidence(self):
        self.assertTrue(grade(self.data["F01"],self.pred["F01"],self.r)["checks"]["evidence"])
    def test_existing_id_wrong_verbatim_quote_is_fabrication(self):
        p=copy.deepcopy(self.pred["F01"])
        p["citations"][0]["quote"]="从未出现的错误引文"
        g=grade(self.data["F01"],p,self.r)
        self.assertIn("FABRICATED_CITATION",g["critical"])
    def test_missing_is_distinct_from_fabricated(self):
        g=grade(self.data["F17"],self.pred["F17"],self.r)
        self.assertEqual(g["errors"],["MISSING_EVIDENCE"])
        self.assertEqual(g["critical"],[])
        self.assertEqual(g["missing_source_ids"],["F17-B"])
    def test_value_unit_equivalence_and_wrong_unit(self):
        self.assertEqual(numeric("1,620,000","元"),numeric(162,"万元"))
        self.assertFalse(grade(self.data["F04"],self.pred["F04"],self.r)["checks"]["value"])
        self.assertNotEqual(numeric(10,"%"),numeric(10,"倍"))
    def test_malformed_number_rejected(self):
        for v in ["1,2","NaN","1e5",False,float("inf")]:
            with self.subTest(value=v), self.assertRaises(ValueError):
                numeric(v,"元")
    def test_correct_abstention(self):
        self.assertEqual(grade(self.data["F26"],self.pred["F26"],self.r)["score"],100)
    def test_unsupported_answer_is_critical(self):
        p=indexed(BASE)["F26"]
        self.assertIn("UNSUPPORTED_ANSWER",grade(self.data["F26"],p,self.r)["critical"])
    def test_wrong_period_is_critical(self):
        p=indexed(BASE)["F12"]
        self.assertIn("WRONG_PERIOD",grade(self.data["F12"],p,self.r)["critical"])
    def test_missing_duplicate_unexpected_ids_rejected(self):
        p=list(self.pred.values())
        for label, rows in (("missing",p[:-1]),("duplicate",p+[p[0]]),("unexpected",p+[dict(p[0],id="other")])):
            with self.subTest(label=label),tempfile.TemporaryDirectory() as d:
                f=Path(d)/"bad.jsonl";f.write_text("\n".join(map(json.dumps,rows)),encoding="utf-8")
                with self.assertRaisesRegex(ValueError,label):
                    evaluate(DS,BASE,f,RUBRIC)
    def test_release_pass_and_regression_block(self):
        audit=evaluate(DS,CAND,CAND,RUBRIC)
        clean=dict(audit["candidate"],critical_cases=0,score=96)
        self.assertEqual(decision(dict(clean,score=97),clean,self.r)["status"],"PASS")
        self.assertIn("REGRESSION_EXCEEDS_LIMIT",decision(dict(clean,score=100),dict(clean,score=96),self.r)["reasons"])
    def test_no_synthetic_judge_output(self):
        self.assertEqual(self.full["judge"]["attempt_status"],{"NOT_RUN":56})
        self.assertFalse(self.full["judge"]["affects_release"])
    def test_judge_only_literal_loopback(self):
        for address in ["http://example.com/v1/chat/completions","http://localhost/v1/chat/completions","http://192.168.0.1/v1/chat/completions","https://127.0.0.1/v1/chat/completions","http://127.0.0.1/not-judging"]:
            with self.assertRaises(ValueError):
                checked_url(address)
    def test_judge_http_contract_with_stub(self):
        requests=[]
        class Stub(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                obj={"model":"fixture-stub","choices":[{"message":{"content":json.dumps({"grounding":1,"reason":"校验 HTTP 合同","needs_human":True})}}]}
                b=json.dumps(obj).encode()
                self.send_response(200);self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
            def log_message(self,*a):
                pass
        with ThreadingHTTPServer(("127.0.0.1",0),Stub) as httpd:
            t=threading.Thread(target=httpd.serve_forever,daemon=True);t.start()
            try:
                r=judge(f"http://127.0.0.1:{httpd.server_port}/v1/chat/completions","fixture-stub",self.full["cases"][0]["candidate"])
                self.assertEqual(r["status"],"RUN")
                self.assertEqual(r["grounding"],1)
                self.assertTrue(r["needs_human"])
                masked=json.loads(requests[0]["messages"][1]["content"])
                self.assertNotIn("id",masked["answer"])
                self.assertNotIn("expected",masked)
            finally:
                httpd.shutdown();t.join()
    def test_cli_end_to_end_and_ci_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            r=subprocess.run([sys.executable,str(ROOT/"run_eval.py"),"--out",d,"--ci"],text=True,capture_output=True)
            self.assertEqual(r.returncode,2,r.stderr)
            self.assertIn("BLOCK",r.stdout)
            self.assertTrue((Path(d)/"index.html").is_file())
            self.assertTrue((Path(d)/"review_queue.csv").is_file())
            self.assertEqual(json.loads((Path(d)/"report.json").read_text(encoding="utf-8"))["release"]["status"],"BLOCK")

if __name__=="__main__":
    unittest.main()
