# 第 7 组 WQ-RAG 项目与课程十项要求对照

MIAE10 · Artificial Intelligence for Software Engineering · 核对日期 2026 年 12 月 13 日（北京时间）

**最终交付版本为 V2.1。** 本机生成时在 guarded_report 的命令中使用 --generate-local --clarify-confidence。V1 和 V2 作为对照及历史实测保留。V2.1 已实现可运行，已报告的 144/144 来自对现有草稿的离线核验。

**当前进度。** 论文理解、首次展示准备、原方法复现、问题分析、方案设计、代码实现及责任分析均已有材料。实验已完成初版正式对照、V2 逐窗口补测及 V2.1 离线重放。正式人工评价、第二次课堂展示和课程提交待完成。

## 课程依据

- Chapter 1《AI for SE》（2026-09-07）第 6 页规定，2–3 人组队，项目占总评 **90%**，出勤占 **10%**。项目包括 **2–3 次展示、2–3 次报告**、方案设计与实现、实验评价和伦理、社会、法律及安全责任。
- Chapter 2《AI for SE》（2026-09-14）第 2 页列出下面十项任务，并要求用 GitHub 组织小组项目。关于论文来源，以老师给定论文集和课堂公布的选题口径为准。
- 本组选择 Alam 与 Ihsanullah 于 2026 年发表的 *AI-enabled root-cause diagnosis of water quality anomalies in continuous monitoring networks using a retrieval-augmented generation (RAG) approach*。第二次汇报日期按小组安排为 **12 月 15 日**。实际上课展示和提交状态以现场或课程平台记录为准。[选题论文](https://doi.org/10.1016/j.jenvman.2026.130753)

## 十项任务

### 1. 阅读并理解论文

**已完成。** 整理了 USGS 水质监测、PatchTST 等检测方法、文献检索、生成解释和评分流程。逐项记录了论文表图、配置和作者实现的对应关系，以及主文和补充资料对站点的不同记载。[论文和代码对照](../PAPER_ALIGNMENT.md)

### 2. 准备论文展示

**第一次展示材料已备齐。** 本机课题目录中保存了 WQ-RAG_Group7.pptx、32 页的 WQ-RAG_Group7.pdf 和中文讲稿，介绍论文目标、方法、数据与实验。两位成员的分工另有首次汇报贡献记录。

### 3. 复现论文

**已完成原方法流程复现。** 四站四种检测器共 16 项检测实验，建立了包含 25 份文档的检索库，实际生成 154 条解释，并保留原方法的消融、双模型比较和九张图。复现报告记录了主文站号 03351000 与补充材料所用 03353200 的差异，以及样本数量和资料版本的差异。[复现报告](../../team_reproduction/runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md) · [产物审计](../../team_reproduction/runs/full_reproduction_20261202/provenance/final_audit.json)

### 4. 从现有方法找出问题

**已明确三个问题并找到证据。**

1. 数值、单位、区间可能出现矛盾。Potomac 案例的 pH 约为 7.50，原解释却称它超出自己引用的 6.5–8.5。
2. 原关键词评分会漏掉事实错误。同一份有上述矛盾的解释仍得到整体分约 0.9167、监管线索分 1.0。
3. 原流程直接保存生成结果，缺少生成后的核验、分流和有限修正。研究问题是如何减少可核对的错误，并保留能够安全提供的信息。

[三个问题及原始证据](../../team_improvement/guarded_report/findings.zh-CN.md)

### 5. 设计解决方案

**已完成。** 提出基于固定证据的 WQ-RAG 报警解释改进方法。原检测器负责出报警，解释层读取真实观测，用程序计算单位和区间，用规则核验模型正文。证据不足时保留原因判断，正文未通过时仍提供事实报告。V2.1 只在符合限定条件时澄清置信度措辞并重新核验。

从 249 个报警窗口筛出 226 个连续窗口，按同站时间重叠合为 27 组。6 组用于开发，21 组用于正式测试。原方法、事实版、核验版和一次纠错版构成初版四配置对照。单因素受控实验另设 4 对开发输入、16 对正式留出输入，覆盖数值、边界、单位和证据删除。[研究方案](../superpowers/specs/2026-12-09-wqrag-reliability-scope.md) · [分组统计](../../team_improvement/dev_study/pilot_results/station_counts.csv) · [新版流程](../../team_improvement/guarded_report/README.md)

### 6. 实现方案

**已完成可运行实现。** 初版实现了固定证据、声明核验、一次反馈和全量复查。V2 将数值关系、参考适用说明和检测分数是否可用交给程序，按核验结果附上模型解释或仅提供事实。V2.1 增加可选的置信度澄清，只有此前唯一问题是标准弃答的措辞不清时才触发，并重走原核验。代码覆盖单位换算、区间边界、证据删除、拦截与逐窗口统计。[本地运行入口](../../team_improvement/guarded_report/README.md) · [确定性事实报告](../../team_improvement/guarded_report/report.py) · [V2.1 澄清代码](../../team_improvement/guarded_report/confidence_clarification.py) · [测试](../../team_improvement/tests/)

### 7. 用实验验证

**机器验证和复核已完成到下列范围，正式人工评价待完成。**

| 样本与版本 | 实际结果 |
| --- | --- |
| V1 正式留出，21 个代表窗口 | 核验和单次纠错均自动通过 2/21。 |
| V1 正式受控，16 对共 32 条输入 | 核验自动通过 1/32，单次纠错后 2/32。这是逐输入放行状态，整对是否满足预期关系尚待评价。 |
| V2 真实开发，6 组 | 首次 6/6，复跑 5/6 自动通过。 |
| V2／V2.1 受控开发，4 对共 8 条输入 | V2 两轮均自动通过 8/8，结构化结果两轮均满足 4/4 对预期关系。V2.1 对既有草稿离线复查，结果保持。 |
| V2 正式组内逐窗口复跑 | 21/21 个代表、122/123 个非代表自动通过，合计 **143/144**。20/21 组所有窗口通过，144/144 份实测字段与冻结输入一致。 |
| V2 Eagle Creek 新时段检查 | 2024 年第一季度、同站另一浊度记录序列，5/5 自动通过且实测字段一致。规模较小，结果单列。 |
| V2.1 对同一批 144 份草稿离线重放 | **144/144** 自动通过。唯一改变的是窗口 186 的置信度措辞，模型新增调用为 0。 |

144 个原样窗口属于 21 个时间组。143/144 是 V2 本地推理的原始结果，144/144 是事后离线重放的结果。它们分别反映逐窗口放行和修补效果。实测字段保真有独立程序检查。根因正确率、正文的证据支持度和有效回答覆盖率仍缺人工结果。最终交付版 V2.1 在既有 **16 对正式受控输入**上的专门运行及配对评价待补。两位成员已完成一轮开发试标，13 条在裁决前一致 10 条，Cohen’s κ 为 0.4507；正式匿名评分尚待完成。

[V1 正式运行](../../team_improvement/test_study/results/machine_results.json) · [V2 开发结果](../../team_improvement/guarded_report/dev_prompt_repeat.json) · [受控预期核对](../../team_improvement/guarded_report/dev_facts_result.json) · [真实窗口逐条记录](../../team_improvement/guarded_report/window_recheck_20261213.csv) · [V2.1 离线重放](../../team_improvement/guarded_report/confidence_replay_20261213.json) · [新时段检查](../../team_improvement/guarded_report/eagle_q1_2024_result.json) · [正式评分流程](../../team_improvement/test_study/README.md)

### 8. 分析伦理、社会、法律和安全责任

**已完成书面分析，并落实到输出和评价。**

- **伦理**。报告区分实测数据、程序核验和人工判定。保留原始失败、独立评分和裁决。记录工具使用范围与组员分工。
- **社会**。对可能影响公众及运营人员的归因保留不确定性，分别报告自动放行和证据支持。
- **法律**。参考材料必须核对测站、水体用途、时间、管辖范围、单位和采样条件。站点描述性范围和监管标准分别解释。
- **安全**。现场原因未确定时先说明证据不足，报告供人员复核。现场采样、合规判断和应急处置由相应责任方执行。

[项目报告的 ELSA 分析](PROJECT_REPORT.zh-CN.md#6-elsa-与研究责任) · [信心澄清及保留事实](../../team_improvement/guarded_report/README.md)

### 9. 展示本组成果

**第二次汇报材料已完成，课堂展示待完成。** 本组按 12 月 15 日准备。新版可编辑 PPT 共 22 页，包括 19 页主讲、两页 References 和一页问答。前 15 分钟由杨同学讲复现与问题，后 15 分钟由田同学讲代码改进、实验与责任分析。逐页中文讲者备注已放入 PPT。现场展示与问答由两位组员完成。[第二次汇报 PPT](WQ-RAG_Second_Presentation.pptx) · [汇报分工和计时](PRESENTATION_GUIDE.zh-CN.md)

### 10. 撰写论文或报告总结方法

**原复现报告和项目报告已成文，最新证据已有独立记录。** 现有项目报告记录了复现、研究问题、V1 正式对照方法及结果和责任分析。V2 逐窗口结果及 V2.1 离线重放放在当前清单和实验记录中。最终课程报告需引用这些新版结果，标记正式受控和人工评价状态，并按课程安排提交。[现有项目报告](PROJECT_REPORT.zh-CN.md) · [新版实验与重放说明](../../team_improvement/guarded_report/README.md)

## 交付位置

项目在 [annandyang/WQ-RAG-Group7](https://github.com/annandyang/WQ-RAG-Group7) 的 improvements 分支。仓库保存代码、实验摘要、证据来源和本清单，课程讲义、论文全文和完整匿名评分材料保存在本机 D 盘。[仓库起步说明](../../START_HERE.zh-CN.md)
