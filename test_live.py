import copy, csv, json, tempfile, unittest
from pathlib import Path
from live_eval import ROOT, answers, calibration, make_packet, strict_json, validate_judge, weighted_kappa

class LiveTests(unittest.TestCase):
    def setUp(self):
        self.questions=strict_json(ROOT/"datasets/blind_questions_v2.json")
        ids=[r["id"] for r in self.questions]
        self.a=answers(ROOT/"real/raw/direct.answer.json",ids)
        self.b=answers(ROOT/"real/raw/verified.answer.json",ids)
        self.packet,self.mapping=make_packet(self.questions,self.a,self.b,11,True)
        self.stub=[{"case_id":x["case_id"],"blind_id":k,"grounding":2,"completeness":2,
                    "unsupported_claims":[],"needs_human":False,"reason":"接口测试占位"} for k,x in self.mapping.items()]
    def test_blinding_and_anchor_count(self):
        raw=json.dumps(self.packet,ensure_ascii=False)
        for word in ("baseline","candidate","anchor","expected","gold","score"):
            self.assertNotIn(word,raw)
        self.assertEqual(len(self.mapping),14)
        self.assertEqual(sum(x["arm"].startswith("anchor") for x in self.mapping.values()),2)
    def test_complete_judge_passes(self):
        self.assertEqual(len(validate_judge(self.stub,self.mapping)),14)
    def test_incomplete_unknown_duplicate_wrong_case_invalid_type(self):
        bad1=copy.deepcopy(self.stub);bad1[0]["blind_id"]="not-mapped"
        bad2=copy.deepcopy(self.stub);bad2[0]["case_id"]="F99"
        bad3=copy.deepcopy(self.stub);bad3[0]["grounding"]=True
        for bad in (self.stub[:-1], self.stub+[self.stub[0]],bad1,bad2,bad3):
            with self.assertRaises(ValueError):
                validate_judge(bad,self.mapping)
    def test_schema_rejects_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.json";p.write_text('{"a":1,"a":2}',encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"duplicate"):
                strict_json(p)
    def test_kappa_supports_perfect_inverted_and_degenerate(self):
        self.assertEqual(weighted_kappa([(0,0),(1,1),(2,2)]),1.0)
        self.assertLess(weighted_kappa([(0,2),(2,0)]),0.0)
        self.assertIsNone(weighted_kappa([(2,2),(2,2)]))
    def test_human_calibration_stays_pending(self):
        self.assertEqual(calibration(None,{})["status"],"HUMAN_PENDING")
    def test_metrics_computation_with_fixture_labels_not_real(self):
        k=self.stub[0]["blind_id"];l=self.stub[1]["blind_id"]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"human.csv"
            p.write_text("blind_id,human_grounding,human_completeness\n"+k+",2,2\n"+l+",0,2\n",encoding="utf-8")
            out=calibration(p,{x["blind_id"]:x for x in self.stub})
            self.assertEqual(out["metrics"]["grounding"]["agreements"],1)
            self.assertEqual(out["metrics"]["grounding"]["n"],2)
            self.assertEqual(out["metrics"]["critical_unsupported_recall"],{"hits":0,"n_gold_critical":1,"recall":0.0})
if __name__=="__main__":
    unittest.main()
