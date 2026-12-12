# WQ-RAG 小组项目课程要求与交付位置

课程：Artificial Intelligence for Software Engineering（AI4SE，MIAE10）。小组 7。核对日期：2026 年 12 月 12 日（北京时间）。这里记录已核实的成果和仍需要完成的人工作业，方便组内检查与答辩。

## 课程原文与考核边界

- Chapter 1《AI for SE》（2026-09-07）PDF 第 6 页规定，2–3 人一组的课程项目占总评 **90%**，出勤另占 **10%**（WeMUST 及课堂点名）。项目包括 **2–3 次展示、2–3 次报告、设计／实现／评价，以及伦理、社会、法律和安全责任**。
- Chapter 2《AI for SE》（2026-09-14）PDF 第 2 页列出下方十项任务，并指定用 **GitHub 组织小组项目**。选题应为 2026 年发表的 full paper 或 regular paper，来源为教师给定论文集，或符合要求的 AI／SE A 档会议／期刊。
- 选用论文是 Gulzar Alam 与 I. Ihsanullah 的 *AI-enabled root-cause diagnosis of water quality anomalies in continuous monitoring networks using a retrieval-augmented generation (RAG) approach*，发表于 *Journal of Environmental Management* 416（2026），文章号 130753。[论文 DOI](https://doi.org/10.1016/j.jenvman.2026.130753)。论文首页确认年份与文章类型。教师给定名单和会议／期刊分档依据需以课堂发布为准。
- 本组按 **12 月 15 日**准备第二次展示。两份上述课程 PDF 没有写这个日期或本组汇报时长。报告和展示的实际次数、老师接收或评分状态应以现场及课程平台记录为准。

## 十项任务及证据

### 1. 阅读并理解论文

**已形成材料。** 整理了论文的四站五参数监测、异常检测、检索、解释和评估流程，逐项对照论文表图和作者代码。这份对照也能帮助讲清原文的假设和本组工作边界。[论文和代码对照](../PAPER_ALIGNMENT.md) · [传感器相关范围澄清](../SENSOR_SCOPE.zh-CN.md)

### 2. 准备论文展示

**第一次展示材料已备齐。** 本机课题目录包含 `WQ-RAG_Group7.pptx`、32 页的 `WQ-RAG_Group7.pdf` 和 `WQ-RAG 最终PDF对应中文讲稿.docx`。封面注明论文及两位组员。第一次展示贡献说明位于 `presentation_contributions_20261209/output/WQ-RAG_Group7_Contributions_First_Presentation.pptx`。这些本机材料证明演示文档已准备，现场交付记录见第 9 项。

### 3. 复现论文

**已完成原方法复现并保留差异。** 在四个实际站点完成 16 项检测实验、25 份文档的检索库、154 条本地生成解释、四配置消融、双模型比较和九张结果图。已审计报告明确记录主文 03351000 和补充 03353200 站号差异、生成样本不足和数据／知识库版本不一致。[原方法复现报告](../../team_reproduction/runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md) · [检测结果 CSV](../../team_reproduction/runs/full_reproduction_20261202/results/tables/table3_detection_performance.csv) · [产物审计](../../team_reproduction/runs/full_reproduction_20261202/provenance/final_audit.json)

### 4. 从现有方法发现问题

**已形成可核查的研究问题。** 原复现的 Potomac 案例中，观测 pH 约为 7.5，模型将它解释为超出自己引用的 6.5–8.5。开发试标还发现，只指出一般文献里常见的高浊度成因，不能充分支持某次现场异常的具体归因。由此提出：在统一观测及证据的前提下，如何减少数值、单位、区间和引用方面的无据结论，同时保留可用解释？[原输出记录](../../team_reproduction/runs/full_reproduction_20261202/results/explanations/explanations_01646500.json) · [研究方案与已见案例隔离](../superpowers/specs/2026-12-09-wqrag-reliability-scope.md)

### 5. 设计解决方案

**已形成方案。** 保留原检测器和固定证据，新解释层采用结构化事实、自动声明核验、风险拦截和最多一次反馈修正。四版本分别为原方法、事实整理版、检查提示版和检查纠错版。四站 249 个报警候选窗中 226 个通过连续性检查，形成 27 个不重叠组，按组留出 6 组 Dev 与 21 组 Test。主比较还设计 16 对受控输入。开发集用于调参，留出测试用于验证。[详细设计](../superpowers/specs/2026-12-09-wqrag-reliability-scope.md) · [实际分组统计](../../team_improvement/dev_study/pilot_results/station_counts.csv)

### 6. 实现方案

**已实现并跑通开发及正式测试链路。** 本地 CLI 支持导出固定证据、构造蜕变测试、封存输入和配置、四版本生成、核验和一次修正、去标识评分材料以及审计。田同学提供的原型和后续本地验证分别留有 Git 记录。[实施入口](../../team_improvement/README.md) · [CLI 源码](../../team_improvement/wqverify/__main__.py) · [生成流程](../../team_improvement/wqverify/pipeline.py) · [自动核验](../../team_improvement/wqverify/verifier.py) · [自动测试](../../team_improvement/tests/test_workflow.py)

### 7. 用实验验证

**正式机器实验完成，正式独立人工核查待完成。** 冻结后使用本机 Llama-3-8B 跑完 21 个真实留出组与 16 对受控输入（32 条）。真实组核验版与纠错版各自动放行 2/21，纠错挽回 0 条。受控组由 1/32 增至 2/32，挽回 1 条。合计 156 次模型调用均返回，36 项自动测试通过。人工事实矛盾率、有效回答覆盖率和受控关系通过率有待两位组员分别完成正式匿名评分并裁决。Dev 试标 13 条，裁决前一致 10/13（76.9%，Cohen’s κ = 0.4507）；该候选的最终裁决按小组决定采用 A 表。[逐项状态](../../team_improvement/test_study/results/case_status.csv) · [正式运行审计](../../team_improvement/test_study/results/machine_results.json) · [重放与人审](../../team_improvement/test_study/README.md)

### 8. 分析伦理、社会、法律和安全责任

**已形成责任分析。**

- **伦理**：明确区分模型可核验陈述、独立人审标签和未证实的真实污染根因。保留两份原始评判、分歧和裁决记录，披露 AI 辅助，报告失败和漏拦均不删例。
- **社会**：错误归因或过度报警可能误导公众和运营人员。展示中明确哪些是统计异常、哪些是候选根因，并同时报告拦截后的回答覆盖率。
- **法律**：核对标准的管辖范围、用途、地点、时间、单位和采样条件。无法验证适用性时报告证据不足。核对论文、知识库资料、USGS 数据和第三方模型的许可、归属和再分发条件。仓库保存可重放摘要及设计记录，证据原文依其许可处理。
- **安全**：把输出作为人工复核线索。禁止模型替代现场采样、法定判定或应急处置。法规依据、数值或引用有疑点时标记需复核。数值边界、单位和证据删除的受控案例覆盖典型误报风险。

[方案边界和限制](../superpowers/specs/2026-12-09-wqrag-reliability-scope.md) · [实施包风险说明](../../team_improvement/README.zh-CN.md)

### 9. 展示本组成果

**第一次展示材料已备齐，第二次展示材料已准备，现场展示待完成。** 第二次按小组计划于 12 月 15 日进行。课件和讲稿覆盖复现、pH 案例、实现代码、正式机器结果、限制和责任。讲稿按约 30 分钟准备，并有约 10 分钟问答。现场讲解和老师答问由组员完成。[第二次展示 PPT](WQ-RAG_Second_Presentation.pptx) · [分段讲稿与答问](PRESENTATION_GUIDE.zh-CN.md)

### 10. 撰写论文或报告总结方法

**书面报告已完成至机器实验阶段，正式人审结果与课程提交待完成。** 报告给出复现差异、研究问题、四版本方案、冻结协议、运行数据、局限以及伦理、社会、法律和安全责任。独立评分返回后补入一致性、分歧裁决与人工效果指标，再按课程安排交付。[项目报告](PROJECT_REPORT.zh-CN.md) · [原方法复现报告](../../team_reproduction/runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)

## GitHub 与本机资料

团队仓库是 [annandyang/WQ-RAG-project](https://github.com/annandyang/WQ-RAG-project)。原作者版本在 `master`，已归档复现见 `codex/reproduction-baseline`，方案、实现、验证和交付清单在 `codex/improvements`。[起步说明](../../START_HERE.zh-CN.md) · [版本控制说明](../VERSION_CONTROL.zh-CN.md)

课程 PDF、论文原文及未公开的完整实验产物留在本机 D 盘。助教或老师如需核对评分、规定的提交次数和选题来源，由课题组按课程平台要求提供记录。
