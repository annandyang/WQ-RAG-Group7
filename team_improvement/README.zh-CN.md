# WQ-RAG 解释可靠性改进实施包 v1.0

依据：WQ-RAG_Proposal_zh-CN_v1.0_DRAFT.pdf（2026-12-09）。
本包直接开展后续研究，不再重复原论文复现。已实际完成离线程序测试；真实27组、模型输出、正式oracle、双人人工标签和研究结果尚未产生，需要在用户本机的冻结基线及Ollama环境中运行。

## 1. 模块和接入方式

| 模块 | 功能 |
|---|---|
| grouping.py | 95个900秒间隔；同站实际时间区间连通分组；最大误差代表；已见案例隔离 |
| bridge.py | 接入冻结NPZ、分数/阈值/权重摘要；固定MMR证据，不训练 |
| facts.py | 五参数观测、单位、训练统计、检测量、参考规则 |
| verifier.py | 数值/z、单位、区间、引用定位、完整性、关键正文风险标记 |
| pipeline.py | 原方法、事实整理版、检查提示版、检查纠错版；共享草稿；一次反馈 |
| controlled.py | 四类成对扰动，独立人工oracle |
| protocol.py | 封存代码/输入/提示词/模型digest；本地Ollama与调用日志 |
| evaluation.py | 匿名候选、独立人工标签、κ、错误率/覆盖率、受控对与结果图 |
| pack_for_review.py | 轻量审查ZIP，不上传大型数据文件 |

先阅读 FIRST_STEPS.zh-CN.md。使用原项目Python环境；核心逻辑仅标准库，真实适配依赖原项目 NumPy、Pandas、LangChain、Chroma、嵌入模型，绘图使用 matplotlib。
建议在团队 codex/improvements 分支新增 wqverify/ 与配置和测试。原作者 wqrag/ 不覆盖，由 CLI 调用其公开接口。适配已按作者提交 a844eeac 的接口设计，但未在团队实际环境端到端运行。所有新产物写入 D 盘新目录。保留冻结基线和作者许可证。27组是时间分组，不是27次已确认污染事故。

## 2. 固定检索和整理适用参考

先按 FIRST_STEPS 导出数据并核查分组。执行：
```
python -m wqverify retrieve --repo "D:\实际团队源码" --export-dir D:\WQ-RAG-improvement\export --kb-index "D:\真实冻结chroma_db" --out D:\WQ-RAG-improvement\evidence
```
将冻结Chroma复制到独立输出目录 `_working_chroma`，不修改源库。停止其他写入程序后运行；要求原有嵌入缓存及依赖可用。核查6450块及MMR 6/20/0.7；每组固定6条检索片段。此步骤未经本地真实集成测试。
生成 `dev.evidence.json` 和 `test.evidence.json`。开发只查看Dev，不根据Test生成结果改规则。
复制 `config/rules.EMPTY.json` 为 rules.json。由组员根据Dev证据和冻结知识库整理通用参考表。`config/rules.SCHEMA_ONLY.json` 是字段示例，不是真实规则。填写原文摘录、来源、参数、单位、区间、端点、站点、水体用途、辖区、有效期、适用性、审核人和版本；确认适用才标 confirmed，否则标 uncertain。没有足够证据应标不足，不把常见区间直接当法律合规标准。记录准备成本。引用存在不等于语义支持。
```
python -m wqverify prepare --evidence D:\WQ-RAG-improvement\evidence\dev.evidence.json --catalog rules.json --out dev.cases.json
```

## 3. Dev：受控构造、试运行、试标

复制 `config/controlled_dev.TEMPLATE.json` 为 controlled_dev.json，填写四类各1对。base_id 必须来自对应Dev组。numeric：new_value；同步z；boundary：已确认适用的区间；unit：new_value/new_unit/incompatible，等价转换同步训练统计量；evidence：remove_chunks，独立确认删除了目标全部充分支持。
target、expected_A、expected_B、expected_relation、oracle_basis、reviewer 均需独立人工确认，不能由核验器自产生oracle。无足够适用证据就先调整方案，不编造规则。所有受控输入score/threshold/severity置null，不假称重跑检测器。

复制 policy.DEV_TEMPLATE.json 为 policy_dev.json。默认初始拟议参数 temperature=.1、max_tokens=2048、seed=42；作者原输出上限1024。2048是避免JSON截断的工程选择，须在Dev验证、四版本一致并披露。容差也须按真实有效数字、单位和Dev试验冻结。复制 EVALUATION_PROTOCOL.TEMPLATE.md 为 dev_protocol.md，真实填写试标计划和初版协议；不得留REPLACE_ME。确认 `ollama list` 有 llama3:8b，启动本地Ollama。
```
python -m wqverify seal --split dev --cases dev.cases.json --spec controlled_dev.json --policy policy_dev.json --author-prompt D:\WQ-RAG-improvement\evidence\author_prompt.txt --catalog rules.json --provenance D:\WQ-RAG-improvement\evidence\retrieval_provenance.json --protocol-notes dev_protocol.md --out D:\WQ-RAG-improvement\dev_seal
python -m wqverify run --seal D:\WQ-RAG-improvement\dev_seal --kind real --out D:\WQ-RAG-improvement\dev_real_run
python -m wqverify run --seal D:\WQ-RAG-improvement\dev_seal --kind controlled --out D:\WQ-RAG-improvement\dev_controlled_run
```
每个样本原方法1次+共享初稿1次+可选修正1次；保存输出、问题、状态、耗时、token（服务返回时）。检查提示版不额外调用。没有自动传输重试。失败保留。
原方法使用作者FULL_PROMPT自由生成，但为确保四版本共享底层资料，将上下文适配为相同观测、单位、训练统计量、检测量、证据ID和参考登记；因此是受控比较的适配原方法，不是冻结历史报告逐字重放。原始历史输出可作为辅助案例。各版同一模型、同一普通chat接口；结构化输出为英文。
核验器只检查类型化声明和有限风险词，不能完整解析所有正文语义或证明法规适用性。可能误拦或漏检。AUTO_PASSED仅表示规则通过，仍需独立人工核查。
Dev如需修改，保留旧结果并另建新seal目录；不得覆盖已经封存的版本。

## 4. Test：正式冻结

完成Dev和双人试标、确定规则/容差/提示词。复制策略为 policy_test.json，设实际版本号，确认完成后才设 dev_review_completed=true；填写 final_protocol.md。冻结通用规则和评价标准。准备Test事实：
```
python -m wqverify prepare --evidence D:\WQ-RAG-improvement\evidence\test.evidence.json --catalog rules.json --out test.cases.json
```
填写 controlled_test.TEMPLATE.json，16对四类各4对，来源仅Test代表组。人工独立确认oracle。不得用演示或Dev代替Test。然后：
```
python -m wqverify seal --split test --cases test.cases.json --spec controlled_test.json --policy policy_test.json --author-prompt D:\WQ-RAG-improvement\evidence\author_prompt.txt --catalog rules.json --provenance D:\WQ-RAG-improvement\evidence\retrieval_provenance.json --protocol-notes final_protocol.md --out D:\WQ-RAG-improvement\test_seal
python -m wqverify run --seal D:\WQ-RAG-improvement\test_seal --kind real --out D:\WQ-RAG-improvement\test_real_run
python -m wqverify run --seal D:\WQ-RAG-improvement\test_seal --kind controlled --out D:\WQ-RAG-improvement\test_controlled_run
```
21组+32条输入，至少106次、至多159次模型调用，不计Dev。不是159份独立报告。当前未实现断点续跑：中断保留部分输出，另立版本运行。每次运行前校验SHA与模型digest。

## 5. 独立人工标注

```
python -m wqverify blind --seal D:\WQ-RAG-improvement\test_seal --kind real --run-dir D:\WQ-RAG-improvement\test_real_run --out D:\WQ-RAG-improvement\blind_real
python -m wqverify blind --seal D:\WQ-RAG-improvement\test_seal --kind controlled --run-dir D:\WQ-RAG-improvement\test_controlled_run --out D:\WQ-RAG-improvement\blind_controlled
```
标注者不看PRIVATE_mapping、版本、自动状态和旧评分；只能看盲化文本及同样证据。真实全文最多63份；受控最多96份唯一文本的目标判断。文风可能暴露方法，不声称完全盲法。
按盲化内容完成 claims_inventory.TEMPLATE.csv，覆盖所有关键原子陈述，含数值、单位、区间、引用适用性、确定性因果及其他必要判断；唯一claim_id。不能只挑可自动核验的陈述。补漏须同步给两人，独立补标。
```
python -m wqverify claim-templates --blind-dir D:\WQ-RAG-improvement\blind_real --inventory claims_inventory.csv --out D:\WQ-RAG-improvement\labels
```
两人独立填写 rater_A.csv、rater_B.csv 的label和reason（Supported/Contradicted/Insufficient），保存原标签再讨论、填写adjudicated.csv。另填candidate_review模板的complete和supported_or_justified_uncertainty（0/1）与理由。
受控blind_pairs.json提供预冻结oracle和A/B文本；人工填写pair_review模板的A_target_met/B_target_met/relation_met及理由；不以解析失败直接判事实错误，但不存在可读回答不能满足目标。两人可独立评价后裁决保存原记录。

## 6. 统计结果

```
python -m wqverify evaluate-real --seal D:\WQ-RAG-improvement\test_seal --run-dir D:\WQ-RAG-improvement\test_real_run --blind-dir D:\WQ-RAG-improvement\blind_real --rater-a D:\WQ-RAG-improvement\labels\rater_A.csv --rater-b D:\WQ-RAG-improvement\labels\rater_B.csv --adjudicated D:\WQ-RAG-improvement\labels\adjudicated.csv --candidate-review candidate_review.csv --out D:\WQ-RAG-improvement\real_metrics
python -m wqverify evaluate-pairs --seal D:\WQ-RAG-improvement\test_seal --run-dir D:\WQ-RAG-improvement\test_controlled_run --blind-dir D:\WQ-RAG-improvement\blind_controlled --labels pair_review.csv --out D:\WQ-RAG-improvement\controlled_metrics
python -m wqverify plot --metrics D:\WQ-RAG-improvement\real_metrics\metrics.csv --out D:\WQ-RAG-improvement\figures
```
输出草稿矛盾率、放行矛盾率、放行覆盖率、有效覆盖率、每站样本数、失败、拦截有用/矛盾、配对恢复、耗时、调用、三类陈述计数、κ与原始一致率。零放行时放行矛盾率N/A。受控内容通过率与放行分开。缺失token不能当作真实0。
`new_contradiction_case`只能统计案例从没有矛盾变成有矛盾的转变；初稿已含矛盾时仍可能引入新错误，需人工对齐修正前后陈述，使用 repair_claim_alignment.TEMPLATE.csv 记录新增/消除；本包不自动进行语义对齐。21组是探索性研究，不承诺显著性。
真实结论必须等待实际模型输出、人工标签和裁决。不得把离线测试或核验器通过率称为事实准确率。

## 7. 主要数据与产物

- all_alert_windows.json：全部报警窗口、站点、window_index、score及时间戳。
- continuity.csv / counts.csv：逐窗口连续性与各站计数。
- manifest.DRAFT.json：组、成员、代表、Dev/Test、选择依据。
- representatives.DRAFT.json：五参数值、单位、z、训练统计、检测量。
- dev/test.evidence.json：固定检索片段和可定位ID。
- dev/test.cases.json：事实包与通用参考。
- seal/controlled.json、oracle.json：受控输入与独立期望关系。
- LOCK.json：代码、输入、规则、oracle、提示词和模型digest；一致性检查，不是防篡改签名。
- outputs.jsonl：真实模型文本、失败、问题、运行成本。
- blind包、rater和adjudicated CSV、metrics：真实人工结果。
- demo/：人工合成数据、虚构实验室参考和脚本化模型输出，仅测试代码，不是研究数据。

## 8. ELSA 与局限

不重新训练检测器或LLM，不新增前端或传感器故障分类器。统计异常不是污染事故，区间关系不是法律合规，引用存在不等于支持，可能原因不是已验证根因。系统不自动操作设施或执行应急决策。记录数据版本、授权、AI辅助、人工分歧和负结果。
本包已实际通过离线测试；真实本机数据、Chroma、Llama推理及双人标注没有在此执行，正式效果未知。
作者接口依据：https://github.com/gulzara3/WQ-RAG/tree/a844eeac24de096ee065ec682b517ebb1e2cd82d/wqrag
Proposal对应§3–5方法、§6分组、§7受控、§8–9标注和指标、§10–13资源和责任。
