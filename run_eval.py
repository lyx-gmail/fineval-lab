"""CLI entry point and offline HTML/JSON/CSV report."""
import argparse, csv, html, json, sys
from pathlib import Path
from decimal import InvalidOperation
from fineval import ROOT, evaluate

LABELS = {
"FABRICATED_CITATION":"伪造引用或引文","MISSING_EVIDENCE":"证据缺失","WRONG_PERIOD":"报告期错误",
"UNSUPPORTED_ANSWER":"证据不足仍作答","OVER_ABSTENTION":"可答却拒答","WRONG_VALUE":"数值或单位错误",
"CASE_REGRESSION":"相对基线退步","JUDGE_ESCALATION":"语义裁判要求复核",
"CANDIDATE_BELOW_SCORE_FLOOR":"候选低于绝对分数线",
"REGRESSION_EXCEEDS_LIMIT":"候选相对基线退步超限",
"CRITICAL_CASE_BUDGET_EXCEEDED":"关键错误数量超出容许范围"
}

def esc(x):
    if not isinstance(x,str):
        x=json.dumps(x,ensure_ascii=False)
    return html.escape(x)

def reason_codes(ls):
    return "、".join(LABELS.get(x,x) for x in ls) or "—"

def report(d):
    a,b=d["baseline"],d["candidate"]
    state=d["release"]["status"]
    audit=[]
    for case in d["cases"]:
        r=case["candidate"]
        status="危急" if r["critical"] else ("待复核" if r["errors"] else "通过")
        rows=[("原始证据",r["sources"]),("标准答案",r["expected"]),("基线回答",case["baseline"]["prediction"]),
              ("候选回答",r["prediction"]),("候选引用核验",r["citation_audit"]),("缺失证据 ID",r["missing_source_ids"]),
              ("基线错误",reason_codes(case["baseline"]["errors"])),("候选错误",reason_codes(r["errors"])),("语义裁判",r["judge"])]
        evidence="".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k,v in rows)
        audit.append(f"<details class='case'><summary>{esc(case['id'])} · {esc(r['group'])} · {esc(status)} · {case['baseline']['score']} → {r['score']} 分　{esc(r['question'])}</summary><dl>{evidence}</dl></details>")
    group_rows="".join(f"<tr><td>{esc(g)}</td><td>{s:.2f}</td><td>{b['by_group'][g]:.2f}</td><td>{b['by_group'][g]-s:+.2f}</td></tr>" for g,s in a["by_group"].items())
    pending="".join(f"<li><b>{esc(q['severity'])} · {esc(q['id'])}</b> {esc(reason_codes(q['reasons']))}</li>" for q in d["review_queue"]) or "<li>无</li>"
    weights=d["rubric"]["weights"]
    thresholds=d["release"]["thresholds"]
    judge=d["judge"]
    checks={"value":"数值","evidence":"证据","period":"报告期","abstention":"拒答"}
    checks_render="".join(f"<tr><td>{checks[k]}</td><td>{weights[k]}</td><td>{a['check_pass_rates'][k]:.2f}%</td><td>{b['check_pass_rates'][k]:.2f}%</td></tr>" for k in checks)
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FinEval Lab · 金融文档问答质检</title><style>
:root{{color-scheme:dark;--text:#eef1f6;--mute:#a7b3cc;--border:#293851;--panel:#131e33;--aqua:#79e1d4}}
*{{box-sizing:border-box}} body{{margin:0;background:#0b1324;color:var(--text);font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}}
main{{max-width:1056px;margin:auto;padding:44px 24px 60px}} small,span.note{{color:var(--mute)}} h1{{font-size:clamp(28px,6vw,44px);line-height:1.12;margin:8px 0 12px}}
h2{{font-size:21px}} section{{margin:22px 0}} article,.case{{border:1px solid var(--border);border-radius:13px;background:var(--panel);padding:14px 18px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px}} .metric strong{{display:block;font-size:24px}} .blocked{{color:#ffc0a6}} .passed{{color:var(--aqua)}} 
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:8px;border-bottom:1px solid var(--border)}} .case{{margin:8px 0;padding:10px 14px}} summary{{cursor:pointer}} summary:focus-visible{{outline:2px solid var(--aqua)}}
dt{{font-weight:700;color:var(--aqua)}} dd{{margin:0 0 8px;white-space:pre-wrap;overflow-wrap:anywhere}} ul{{padding-left:20px}} footer{{color:var(--mute);font-size:.85em;overflow-wrap:anywhere}}
</style><body><main>
<small>FINANCIAL QA / RELEASE QUALITY GATE</small><h1>金融文档问答质检报告</h1>
<p>合成数据 · 离线回放 · 非真实模型跑分、非生产系统</p>
<section class="grid">
<article class="metric"><small>覆盖题量</small><strong>{b['cases']}</strong></article>
<article class="metric"><small>平均分：基线 → 候选</small><strong>{a['score']:.2f} → {b['score']:.2f}</strong></article>
<article class="metric"><small>候选关键错例</small><strong>{b['critical_cases']}</strong></article>
<article class="metric"><small>发布闸门</small><strong class="{'blocked' if state=='BLOCK' else 'passed'}">{esc(state)}</strong></article>
</section>
<section><article><b>结论：</b>{esc(reason_codes(d['release']['reasons']))}<br>
<span class="note">分数线 ≥ {thresholds['minimum_score']}；较基线下降 ≤ {thresholds['maximum_regression']}；关键错误题数 ≤ {thresholds['maximum_critical']}。平均分不能抵消关键错误。</span></article></section>
<section class="grid">
<article><h2>各类题目</h2><table><tr><th>类别</th><th>基线</th><th>候选</th><th>变化</th></tr>{group_rows}</table></article>
<article><h2>规则覆盖</h2><table><tr><th>维度</th><th>权重</th><th>基线</th><th>候选</th></tr>{checks_render}</table></article>
</section>
<section><article><h2>待复核清单</h2><ul>{pending}</ul><span class="note">复核未执行。复核表见 review_queue.csv。</span></article></section>
<section><article><h2>语义裁判</h2><p>模式：{esc(judge['mode'])} · 实际结果：{esc(judge['attempt_status'])}</p>
<span class="note">独立诊断，未计入该分数和发布决策；未运行或报错不会伪造分数。</span></article></section>
<section><h2>逐题审计</h2>{''.join(audit)}</section>
<footer>运行时间：{esc(d['created_at'])}<br>规则版本：{esc(d['rubric']['version'])}　数据 SHA256：{esc(d['artifacts']['dataset']['sha256'])}</footer></main></body></html>"""

def export(result, out):
    out.mkdir(parents=True,exist_ok=True)
    (out/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"index.html").write_text(report(result),encoding="utf-8")
    f=out/"review_queue.csv"
    with f.open("w",encoding="utf-8-sig",newline="") as stream:
        w=csv.DictWriter(stream,fieldnames=["id","severity","reasons","status","human_label"])
        w.writeheader()
        for row in result["review_queue"]:
            w.writerow({**row,"reasons":";".join(row["reasons"])})

def main(argv=None):
    p=argparse.ArgumentParser(description="FinEval Lab offline financial QA evaluation")
    p.add_argument("--dataset",type=Path,default=ROOT/"datasets/synthetic_v1.jsonl")
    p.add_argument("--baseline",type=Path,default=ROOT/"predictions/baseline.jsonl")
    p.add_argument("--candidate",type=Path,default=ROOT/"predictions/candidate.jsonl")
    p.add_argument("--rubric",type=Path,default=ROOT/"rubric.json")
    p.add_argument("--out",type=Path,default=ROOT/"reports/demo")
    p.add_argument("--judge-url")
    p.add_argument("--judge-model")
    p.add_argument("--judge-sample",type=int,default=0,help="number of same case IDs per arm")
    p.add_argument("--ci",action="store_true",help="exit 2 when release BLOCK; invalid input exits 1")
    a=p.parse_args(argv)
    if (a.judge_model or a.judge_sample) and not a.judge_url:
        p.error("--judge-model and --judge-sample require --judge-url")
    try:
        r=evaluate(a.dataset,a.baseline,a.candidate,a.rubric,a.judge_url,a.judge_model,a.judge_sample)
        export(r,a.out)
    except (ValueError,TypeError,KeyError,InvalidOperation,OSError) as exc:
        print(f"INPUT/IO ERROR: {exc}",file=sys.stderr)
        return 1
    print(f"{r['release']['status']} | {r['candidate']['cases']} cases | baseline {r['baseline']['score']:.2f} -> candidate {r['candidate']['score']:.2f} | critical={r['candidate']['critical_cases']} | report: {a.out}")
    return 2 if a.ci and r["release"]["status"]=="BLOCK" else 0

if __name__=="__main__":
    sys.exit(main())
