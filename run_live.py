"""Build/replay the v2 blind audit."""
import argparse, csv, html, json, sys
from collections import Counter
from pathlib import Path
from live_eval import (ROOT,RUBRIC_VERSION,answers,calibration,decision,digest,emit,grade,indexed,make_packet,packet_files,require,strict_json,summary,validate_judge)

def render(r):
    def h(x):
        return html.escape(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False))
    def cell(x):
        j=x["judge"]
        if not j:
            return "未运行"
        return f"{j['grounding']}/2 · {j['completeness']}/2"
    def desc(x):
        return "｜".join(x.get("review",[])) or "通过"
    def cards(cases):
        acc=[]
        for z in cases:
            a,b=z["baseline"],z["candidate"]
            details=h({"问题":a["question"],"披露":a["sources"],"基线":a["prediction"],"候选":b["prediction"],
                       "基线裁判":a["judge"],"候选裁判":b["judge"],"人工复核依据":{"基线":desc(a),"候选":desc(b)}})
            acc.append(f"<details><summary>{h(z['id'])} · {h(a['question'])} · {a['score']} → {b['score']} 分</summary><pre>{details}</pre></details>")
        return "".join(acc)
    a,b=r["baseline"],r["candidate"]; gate=r["release"]["status"]
    judge=r["judge"]; facts=r["provenance"]
    anchors="".join(f"<tr><td>{h(x['case_id'])}</td><td>{h(x['kind'])}</td><td>{x['structured_score']}</td><td>{h(x['judge']['reason']) if x['judge'] else '未评'}</td></tr>" for x in r["anchors"])
    gc="".join(f"<tr><td>{h(c['id'])}</td><td>{c['baseline']['score']}</td><td>{c['candidate']['score']}</td><td>{cell(c['baseline'])}</td><td>{cell(c['candidate'])}</td></tr>" for c in r["cases"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>FinEval V2 金融评测</title>
<style>body{{background:#0c1424;color:#edf3ff;font:16px/1.6 system-ui,"Microsoft YaHei";margin:0}} main{{max-width:1000px;margin:auto;padding:32px 20px}} section{{border:1px solid #29415c;border-radius:14px;background:#13223a;padding:16px;margin:14px 0}} h1{{font-size:clamp(25px,5vw,43px);margin:0}} h2{{font-size:20px}} .top{{color:#7eead7;letter-spacing:.14em}} small{{color:#b2c4df}} table{{width:100%;border-collapse:collapse}} td,th{{text-align:left;border-bottom:1px solid #29415c;padding:8px}} pre{{white-space:pre-wrap;overflow-wrap:anywhere}} summary{{cursor:pointer;padding:5px}} .metric{{display:flex;gap:20px;flex-wrap:wrap}} .metric b{{font-size:25px;color:#7eead7}}</style>
<body><main><div class="top">LIVE SYNTHETIC EVALUATION</div><h1>金融问答评测 V2</h1><p>真实推理输出 · 合成数据 · 独立盲评 · 非线上验收结论</p>
<section class="metric"><div>题数<br><b>{b['cases']}</b></div><div>确定性均分<br><b>{a['score']:.2f} → {b['score']:.2f}</b></div><div>本次规则闸门<br><b>{h(gate)}</b></div><div>人工校准<br><b>{h(r['calibration']['status'])}</b></div></section>
<section><h2>运行与独立性</h2><p>{h(facts.get('summary',''))}</p><p>裁判状态：{h(judge['status'])}；规则：{h(judge['rubric_version'])}；A/B 盲评分 {judge['arm_review_count']} 条。裁判只做辅助诊断，不能覆盖规则闸门。</p><small>PASS 仅说明本轮合成题通过配置阈值，不是可以部署生产的授权。</small></section>
<section><h2>逐题总览</h2><table><tr><th>ID</th><th>基线规则分</th><th>候选规则分</th><th>基线语义（支持 / 完整）</th><th>候选语义（支持 / 完整）</th></tr>{gc}</table></section>
<section><h2>注入对照（排除在 A/B 之外）</h2><table><tr><th>ID</th><th>故障</th><th>规则分</th><th>语义裁判诊断</th></tr>{anchors}</table><small>注入对照检查裁判能否看出规则可能漏掉的错误，不代表人工校准或检出率泛化。</small></section>
<section><h2>逐题证据、答案及裁判理由</h2>{cards(r['cases'])}</section>
<section><h2>校准和复核</h2><p>正常 A/B 待复核 {r['review_count']} 条。人工标注 {r['calibration']['human_items']} 条。</p><p>下载或打开本报告同目录的 <code>human_labels.csv</code>，独立盲标后可给 <code>--human-labels</code> 重新运行，输出逐维一致率、混淆矩阵、加权 κ 和关键错误召回。</p></section>
</main></body></html>"""

def live(args):
    proc=Path(args.packet_dir); dest=Path(args.out); dest.mkdir(parents=True,exist_ok=True)
    metadata=strict_json(proc/"packet_manifest.json")
    for file,key in {"judge_packet.json":"packet_sha256","private_mapping.json":"mapping_sha256"}.items():
        require(digest(proc/file)==metadata[key],f"{file}: linked artifact checksum changed")
    for p,k in [(args.baseline,"baseline"),(args.candidate,"candidate"),(args.questions,"questions")]:
        require(digest(p)==metadata[f"{k}_sha256"],f"{k}: differs from blinded run")
    require(metadata["rubric_version"]==RUBRIC_VERSION,"semantic rubric version changed")
    mapping=strict_json(proc/"private_mapping.json"); packet=strict_json(proc/"judge_packet.json")
    status="NOT_RUN"; reviews={}; validation_error=None
    if args.judge:
        try:
            reviews=validate_judge(strict_json(args.judge),mapping)
            status="RUN"
        except (ValueError,OSError,KeyError,TypeError) as exc:
            status="INVALID";validation_error=str(exc)
    else:
        require(not args.human_labels,"human metrics need valid judge")
    rub=strict_json(args.rules); gold=indexed(args.gold)
    q_items=strict_json(args.questions);ids=[q["id"] for q in q_items]
    for q in q_items:
        row=gold[q["id"]]
        require(q["question"]==row["question"] and q["docs"]==row["docs"],f"{q['id']}: blinded evidence differs from gold")
    input_a=answers(args.baseline,ids);input_b=answers(args.candidate,ids)
    report_rows={"baseline":[],"candidate":[]}; anchors=[]; pending=[]
    for q in packet:
        for item in q["answers"]:
            k=item["blind_id"]; arm=mapping[k]["arm"]; row_id=q["case_id"]; result=reviews.get(k)
            actual={"id":row_id,**item["answer"]}
            if arm in ("baseline","candidate"):
                require(actual==(input_a if arm=="baseline" else input_b)[row_id],"masked answer mismatch")
            rr=grade(gold[row_id],actual,rub); rr["judge"]=result; rr["blind_id"]=k
            if arm.startswith("anchor"):
                anchors.append({"case_id":row_id,"blind_id":k,"kind":arm,"structured_score":rr["score"],"judge":result,
                                "fault_detected":result is not None and result["grounding"]==0})
                continue
            flags=list(rr["errors"])
            if status!="RUN":
                flags.append("语义裁判未运行或未通过校验")
            elif result["needs_human"] or min(result["grounding"],result["completeness"])<=1:
                flags.append("语义裁判要求人工复核")
            rr["review"]=flags; report_rows[arm].append(rr)
            if flags:
                pending.append({"blind_id":k,"case_id":row_id,"reason":"；".join(flags),"human_grounding":"","human_completeness":"","notes":""})
    ab_ids={z["blind_id"] for z in report_rows["baseline"]+report_rows["candidate"]}
    baseline=summary(report_rows["baseline"]); candidate=summary(report_rows["candidate"])
    for k in report_rows:
        report_rows[k].sort(key=lambda z:z["id"])
    cals=calibration(args.human_labels,{k:v for k,v in reviews.items() if k in ab_ids})
    provenance=strict_json(args.provenance) if args.provenance else {}
    res={"baseline":baseline,"candidate":candidate,"release":decision(baseline,candidate,rub),"anchors":anchors,"provenance":provenance,
         "judge":{"status":status,"error":validation_error,"rubric_version":RUBRIC_VERSION,"arm_review_count":len(reviews.keys() & ab_ids),
                  "sha256":digest(args.judge) if args.judge and Path(args.judge).is_file() else None},
         "calibration":cals,"review_count":len(pending),"packet_manifest":metadata,
         "cases":[{"id":a["id"],"baseline":a,"candidate":b} for a,b in zip(report_rows["baseline"],report_rows["candidate"])]}
    emit(dest/"report.json",res);(dest/"index.html").write_text(render(res),encoding="utf-8")
    columns=["blind_id","case_id","reason","human_grounding","human_completeness","notes"]
    with (dest/"review_queue.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=columns);w.writeheader();w.writerows(pending)
    # Do not include model scores, versions, gold, or rule flags on the blind labeling form.
    with (dest/"human_labels.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["blind_id","case_id","human_grounding","human_completeness"])
        for k in sorted(ab_ids):
            w.writerow([k,mapping[k]["case_id"],"",""])
    print(f"{res['release']['status']} | {candidate['cases']} actual inference cases | {baseline['score']:.2f}->{candidate['score']:.2f} | judge {status} ({res['judge']['arm_review_count']}) | anchors {sum(x['fault_detected'] for x in anchors)}/{len(anchors)} | {cals['status']}")
    return 1 if status=="INVALID" else 0

def main():
    top=argparse.ArgumentParser()
    sp=top.add_subparsers(dest="step",required=True)
    for key in ("packet","report"):
        p=sp.add_parser(key)
        p.add_argument("--questions",type=Path,default=ROOT/"datasets/blind_questions_v2.json")
        p.add_argument("--baseline",type=Path,default=ROOT/"real/raw/direct.answer.json")
        p.add_argument("--candidate",type=Path,default=ROOT/"real/raw/verified.answer.json")
        p.add_argument("--packet-dir",type=Path,default=ROOT/"real/blind")
        if key=="packet":
            p.add_argument("--seed",type=int,default=716351)
            p.add_argument("--anchors",action=argparse.BooleanOptionalAction,default=True)
        else:
            p.add_argument("--out",type=Path,default=ROOT/"reports/live")
            p.add_argument("--gold",type=Path,default=ROOT/"datasets/synthetic_v1.jsonl")
            p.add_argument("--rules",type=Path,default=ROOT/"rubric.json")
            p.add_argument("--judge",type=Path)
            p.add_argument("--human-labels",type=Path)
            p.add_argument("--provenance",type=Path,default=ROOT/"real/provenance.json")
    a=top.parse_args()
    try:
        if a.step=="packet":
            print(packet_files(a.packet_dir,a.questions,a.baseline,a.candidate,a.seed,a.anchors))
            return 0
        return live(a)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 1
if __name__=="__main__":
    sys.exit(main())
