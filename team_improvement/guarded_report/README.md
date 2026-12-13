# 先报告实测事实，再附经核验的模型解释

这个入口接在 WQ-RAG 的冻结案例和生成链之后。五项观测、单位、异常统计和适用参考由程序读取并呈现。区间关系使用原始测量、量纲一致的换算和明确的开闭端点计算，保留参考来源、片段及适用范围。输入单位不相容时保留原始读数并明示无法比较。没有符合条件的参考时，显示缺少适用参考。没有检测评分时，该字段保持不可用。

- **FACTS_ONLY**。模型草稿未通过检查或没有可用草稿。输出可复核的实测事实及参考比较，现场原因仍需复核。阻断的原始草稿留在原运行日志。
- **MODEL_AUTO_PASSED**。解释已通过原有规则的复查，并与程序重算的区间关系一致。仍由独立人审评价证据是否支持正文。

两个状态分别统计。事实报告可用率和完整解释的有效覆盖率采用不同定义。正式留出实验沿用之前冻结的代码、输入、模型和结果。本入口的初步验证使用原 Dev 输入。

## 从本地终端运行

从仓库的 team_improvement 目录运行，将示例中的本机路径替换为你的实验输出目录。可使用现有封存目录，也可仅以 wqverify prepare 产生的案例列表读取事实。生成事实报告无需模型运行。提供 --generate-local 时，在本机调用原有 Llama，优先在缺少本次事件证据时明确保留判断。检测分数是否可用、区间比较、参考适用状态和复查建议均从程序产生。

```powershell
python -m guarded_report --seal "$Run\dev_seal_v4" --case-id 01646500-G010
python -m guarded_report --seal "$Run\dev_seal_v4" --run-dir "$Run\dev_real_v4" --case-id 01646500-G010 --version repair
python -m guarded_report --seal "$Run\dev_seal_v4" --case-id 01646500-G010 --generate-local
python -m guarded_report --cases "$Run\dev.cases.json" --case-id 01646500-G010 --format json
```

接入已完成的运行时会校验封存与运行结果的摘要，再重新检查可见的模型解释。对现有正式 Test 结果的分析继续使用 [正式实验记录](../test_study/README.md)。

## 开发验证

同一模型、同一证据、同一开发样本先改提示，再在实测草稿上接入程序计算和固定范围的说明。完整解释只有在自动核验通过后才附在事实报告上。复查建议限于核对记录与邻近测量。

| 开发数据 | 先前草稿通过 | 仅改提示通过 | 结合程序事实通过 |
| --- | ---: | ---: | ---: |
| 真实窗口组，首次／复跑 | 0/6 | 6/6、5/6 | 6/6、5/6 |
| 受控输入，首次／复跑 | 0/8 | 两轮均 5/8 | 两轮均 8/8 |

受控输入原有两次区间误判由程序化比较修复。每轮事实报告均覆盖全部 14 条。第二轮的 1 个真实案例因置信度说明不够明确，按预定规则仅报告实测事实。已有正式 Test 会保留原结果。当前改进在同一开发集上形成和检查，人工事实支持度、解释的具体程度和对新事件的泛化仍待独立验证。

- [本地提示试验](prompt_probe.py)一条输入只生成一次。使用和原封存 Dev 相同的模型和解码选项。
- [重放程序](replay_prompt.py)在实际模型草稿上接入确定字段，产出[首次机器摘要](dev_prompt_result.json)和[复跑摘要](dev_prompt_repeat.json)。首次试验之后改用直接环回连接，模型、提示和生成参数相同。
- [三个原痛点与已验证范围](findings.zh-CN.md)包括原代码和原始反例的链接。
- [事实报告核对](dev_facts_result.json)将新版事实报告接到旧版被拦截的草稿，检查两类场景五项观测及四对受控预期。

## 原 21 个真实窗口的复跑

[21 个正式测试组的完整名单与重算入口](../dev_study/real_split/README.md)记录了每组成员及代表窗口。

2026 年 12 月 13 日。在原正式汇总已公开后，用新版复查同一批 21 个真实留出窗口。保持冻结观测、证据和模型，先取每站最早两组共 8 组，预先要求至少 6 组自动通过且无传输错误才继续。首批 8 组均通过，随后补跑其余 13 组。新版相对旧核验和纠错的自动放行数量为 **21/21 对 2/21**。独立事实检查逐行核对了五项测量、单位、异常统计、参考范围和来源，**21/21** 与冻结输入一致。每例只调用本地模型一次，单次请求中位数约 **9.5 秒**。

**21 条解释都明确表示根因证据不足。** 自动放行及事实完整性不能给根因准确率或有用性评分。该批次是对既有事件的事后复跑，同一组的旧输出仍用于原正式研究。本机留存原始回复，仓库发布轻量摘要及校验摘要。[21 条复跑审计](real_recheck_20261213.json)

在 team_improvement 目录使用本机已有的模型和旧实验封存目录。以下运行目录必须为新目录。

```powershell
python -m guarded_report.batch_compare --seal "$Previous\test_seal_v1" --old-run "$Previous\test_real_v1" --out "$Run\real_pilot"
python -m guarded_report.batch_compare --seal "$Previous\test_seal_v1" --old-run "$Previous\test_real_v1" --after-pilot "$Run\real_pilot" --out "$Run\real_remaining"
python -m guarded_report.audit_batch --seal "$Previous\test_seal_v1" --pilot "$Run\real_pilot" --remaining "$Run\real_remaining" --out "$Run\real_recheck.json"
```

## Eagle Creek 的独立日期检查

使用以前下载但未进入旧解释实验的 2024 年第一季度档案。旧测试段结束于 2023 年 7 月。站点相同，浊度记录序列换为同参数编码的 247903_63680，因此这个检查包含时间与记录序列差异。保留原 Eagle Creek PatchTST 权重、训练均值和标准差及旧阈值。CPU 对旧 493 个窗口复算时分数存在设备差异，85 次报警的二元决定完全一致。本季度也没有分数落在已观察设备差值所覆盖的阈值邻域。

356 个窗口出现 27 次模型报警，经连续性要求剩 23 个，按时间重叠合并成 5 组。5 组全部进入分析，代表位置的五项观测均有原始读数。老阈值触发的是统计报警。由于缺少确认事件标签，检验范围是面对新时段输入时，报告是否保持数据和证据边界。保留索引快照，以 CPU 从同一 6,450 片段离线检索并封存后，每组只调用本机 Llama 一次。

```powershell
python -m guarded_report.eagle_holdout --repo "$Source" --baseline "$Baseline" --out "$Run\eagle_q1_inputs"
python -m guarded_report.temporal_eval prepare --candidates "$Run\eagle_q1_inputs\candidates.json" --selection "$Run\eagle_q1_inputs\selection.json" --reference-seal "$Previous\test_seal_v1" --repo "$Source" --index "$Index" --out "$Run\eagle_q1_frozen"
python -m guarded_report.temporal_eval run --packet "$Run\eagle_q1_frozen" --out "$Run\eagle_q1_result"
```

5 组均通过自动核验，5 组实测字段经独立检查与冻结输入一致。5 组的解释均明确根因证据不足。人工证据支持度和解释可用性仍待评估。[新时段抽样与运行摘要](eagle_q1_2024_result.json)

## 原正式测试组内的 123 个其他窗口

原 21 个测试组共有 144 个连续报警窗口。固定原组归属、权重、分数和阈值后，逐一排除已跑的 21 个代表。其余 123 个窗口保留各自的观测和检测结果，以原索引及 MMR 设置取得六个片段。提示词、模型、报告构造和核验沿用 21 个代表窗口的 V2 复跑。每个窗口只请求一次本地模型。首批取每站时间最早的两个非代表窗口，后续补齐剩余窗口。代表和其他成员的自动状态分别记录，组内每个窗口都通过时才将全组计为全部通过。共享观测的窗口保留原组归属。批次同时记录实测事实保真和模型正文的自动状态，未取得根因真值或人工解释质量标签。

```powershell
python -m guarded_report.window_inputs --repo "$TeamRepo" --baseline "$Baseline" --export-dir "$PreviousDev\export_draft" --reference-seal "$Previous\test_seal_v1" --out "$Run\other_windows"
python -m guarded_report.window_evidence --candidates "$Run\other_windows\candidates.json" --selection "$Run\other_windows\selection.json" --reference-seal "$Previous\test_seal_v1" --manifest "$PreviousDev\export_draft\manifest.DRAFT.json" --repo "$TeamRepo" --index "$Index" --out "$Run\other_windows_frozen"
python -m guarded_report.window_check --packet "$Run\other_windows_frozen" --reference-seal "$Previous\test_seal_v1" --representative-summary "$OldV2Run\real_remaining\summary.json" --out "$Run\other_windows_run" --through 8
python -m guarded_report.window_check --packet "$Run\other_windows_frozen" --reference-seal "$Previous\test_seal_v1" --representative-summary "$OldV2Run\real_remaining\summary.json" --out "$Run\other_windows_run" --through 123
```

实际补测 123 个非代表窗口，122 个自动通过，1 个只保留事实。独立实测字段核对通过 123/123。合并先前已跑代表，143/144 个窗口通过，20/21 组的全部窗口都通过。[逐窗口状态](window_recheck_20261213.csv) · [完整机器汇总](window_recheck_20261213.json)

## 可选的置信度措辞澄清

当唯一核验问题是置信度未说明不确定性、因果段使用冻结提示中的标准证据不足句、置信度只有通用求证措辞，且这两段无引用时，可以用程序澄清需要的现场资料。仅替换置信度说明，沿用原核验与区间一致性检查。包含其他问题、非标准因果正文或已绑定引用的情况沿用原审核结果。实时入口可在现有 --generate-local 命令加 --clarify-confidence。正式 V2 原始运行和 143/144 结果继续保留。

[离线重放](confidence_replay_20261213.json)复用旧草稿，模型调用为 0。21 个代表保持 21/21，其他 123 个窗口从 122/123 变为 123/123，实际只有一个置信度说明发生变化。结果只验证事后修改对既有草稿的自动核验影响。
