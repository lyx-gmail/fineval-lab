# FinEval Lab V2｜真实推理与匿名裁判

这是金融文档问答评测的可运行作品集原型，不是生产平台、不使用真实客户数据，也不做投资判断。

## 直接打开

- 双击 `open_live.cmd`，用已保存的真实推理和裁判回放重新生成并打开报告。无需模型账号、下载或再次推理。
- 或直接打开 `reports/live/index.html`。`report.json`、`review_queue.csv`、`human_labels.csv` 与 HTML 同目录。
- Python 3.10+，标准库依赖。`python -B -m unittest -v` 跑测试。`reports/demo` 是 v1 的 28 题模拟演示，不是 v2 真实推理分数。

## 真正运行的三个阶段

1. 答题：官方 Codex CLI 0.177.4，在独立的、无上下文继承的只读会话中，分别用直答和先核验两种提示。只发送 6 道合成题以及提供的披露证据，不发送参考答案、真实客户信息或模版之外文件。
2. 裁判：另开只读会话，按固定中文 rubric 给支持度和完整度各 0–2 分，保留理由、无证断言和需人审标记。只见全新盲 ID、题目、证据和回答；不见候选身份、金标或规则得分。
3. 审计：规则单独算数值、引用、期间、拒答，并按阈值给出规则闸门。语义裁判不修改规则分数、只排查结构字段未覆盖的问题。分数、裁判、输入哈希、盲映射和待审项分开落盘。

满足这些只是**不同运行、角色和输入边界**，不等于底模独立。两答题臂与裁判使用同一官方 CLI 的默认模型配置，不能把比较称为两个不同模型测试。实际模型标识未假定，也没有使用另外的计费 API。样本小且全为合成，不能外推到线上或带有真实风险的金融任务。

## 可复验和复用

```powershell
python -B run_live.py packet
python -B run_live.py report --judge real/raw/judge.answer.json
python -B -m unittest -v
```

`packet` 从原始回答搭匿名包，默认种子重现本次盲 ID，保留案卷和映射的 SHA-256。`real/blind/judge_packet.json` 可交裁判；`private_mapping.json` 不可交裁判。`judge_prompt.txt` 是实际语义裁判输入；`real/raw` 下保留供验真的回答、裁判与两个答题提示。重跑时改种子会改变所有盲 ID，不可混用下一次结果。

## 检测锚点和人工复核

另注入两条坏答案做裁判检错对照：F01 结构数值和引用都正确、但正文错用前一年数字；F14 两段信息齐备、却谎称不能算。这两项不计入 A/B、发布闸门或人工一致率。裁判器的检错示例不是人工校准结论。

人工复核当前为 HUMAN_PENDING。把 `real/blind/judge_packet.json` 给独立标注人，`reports/live/human_labels.csv` 填两维金标（每维 0、1、2）。正式校准先盲标 12–20 条有正有反的边界样本，至少双人独立标注再仲裁；本工具输入仲裁后的汇总表，不替代上述流程。填完另存文件，别让回放覆盖表单。

```powershell
python -B run_live.py report --judge real/raw/judge.answer.json --human-labels my_adjudicated_labels.csv --out reports/calibrated
```

工具报告逐维一致计数、混淆矩阵、线性加权 κ 与关键无证回答召回分子分母，遇到全为同一档等退化情况，κ 保持无定义而非捏造 1.0。无真实标注不填一致率，也不承诺能泛化。规则中的引文仅做原文子串和覆盖验证，不证明语义蕴含；数值比对看结构化字段，正文与字段冲突由裁判补查。默认错数/错单位扣分，不是独立硬拦；伪造引用、错期间、材料不足硬答才是默认关键错误。

## 参考

- [OpenAI 评测最佳实践](https://developers.openai.com/api/docs/guides/evaluation-best-practices)
- [Anthropic Agent 评测](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
- [FinanceBench 原论文](https://arxiv.org/abs/2311.11944)

没有下载任何外部语料；样例文本都是合成的。
