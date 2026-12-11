# WQ-RAG 开发集接入与验证

2026 年 12 月 11 日。使用 12 月 2 日的冻结实验、原作者代码和本机 `llama3:8b`，在田同学的 [实施包](../README.md) 上接通数据、检索、推理和盲化。Llama 输出的独立人工评价属于下一阶段。

## 样本和共同证据

| 站点 | 报警窗 | 连续窗 | 重叠组 | 开发组 | 待测组 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Potomac 01646500 | 110 | 108 | 12 | 2 | 10 |
| Eagle Creek 03353200 | 85 | 68 | 9 | 2 | 7 |
| Sacramento 11447650 | 34 | 34 | 3 | 1 | 2 |
| Clackamas 14211010 | 20 | 16 | 3 | 1 | 2 |
| 合计 | 249 | 226 | 27 | 6 | 21 |

现有候选池按 95 个 900 秒间隔检查。在同站，实际采样区间相交或接触的完整连通组只选一个代表。Potomac 窗口 265 在开发组 `01646500-G010`。此前讨论的 Clackamas 窗口 11、12、13、14 均跨过 2024-05-30 10:15 至 13:45 的缺口，筛选时已剔除。27 组是时间窗口分组。详见 [已见案例](seen_windows.json)。

开发集和待测组的共同证据均已从正式的 6,450 条冻结 Chroma 数据中导出。使用原 MMR 参数 `k=6, fetch_k=20, lambda=0.7`，每个代表窗口固定六条证据片段。开发使用原数据与原观察值。正式测试生成和标注尚未开展。

## 实跑结果

| 阶段 | 输入 | 成功返回／调用 | 检查提示版放行 | 检查纠错版放行 |
| --- | ---: | ---: | ---: | ---: |
| 第一轮，真实开发组 | 6 | 18／18 | 0／6 | 0／6 |
| 第二轮，真实开发组 | 6 | 18／18 | 0／6 | 0／6 |
| 第二轮，受控开发输入 | 8 | 24／24 | 0／8 | 0／8 |

初轮的真实开发草稿有 5 份因 JSON 包装等问题解析失败，修正稿 6 份均未通过解析。Ollama 日志还记录了 4,096 token 窗口的上下文挤压。第二轮为各版本统一使用 8,192 token 上下文，修订输出说明，并允许一层固定格式的 JSON 围栏。仍检查重复键、附加正文和结构。第二轮的 14 个草稿与 14 个修正候选均未触发 JSON 解析错误。

第二轮真实组的修正候选有 6 例引用定位问题、6 例无适用依据却给出参考判断的问题。受控修正候选有 8 例在检测评分缺失时仍给出统计严重性，7 例有引用定位问题。Potomac 受控区间的 A 侧在反馈后仍触发区间错误。这一轮的反馈没有恢复自动放行。放行后矛盾率没有可用分母。以上是自动核验观察，人工证据支持率、有效回答覆盖率与受控配对通过率等正式指标等待双人标注。

[按输入记录的状态](pilot_results/case_status.csv)和[聚合及输入输出摘要](pilot_results/observations.json)可用于核对。第二轮真实候选去重后 17 份，受控配对匿名材料去重后 9 项。原始回复、检索全文和隐藏版本的映射另存于本机，避免解盲。

另在已用过的两个真实开发案例上做了小型后续探针，保持相同模型、证据和核验规则。预先填入观测字段的报告模板在普通生成下为 0／2 通过。结合 Ollama 原生 JSON 模式后，Potomac 首次通过，Eagle Creek 两次仍因引用编号被拦截，合计 1／2。该模式作为独立方法候选保留，未用于上述四版本数据。见 [探针状态](pilot_results/prompt_followup.json) 与 [复现入口](probe_json_mode.py)。

## 第二轮开发试跑如何重放

在 D 盘建立新输出目录，并在原复现环境中进入仓库的 `team_improvement/`。按照 [导出和固定检索步骤](../FIRST_STEPS.zh-CN.md) 生成 export 和 evidence，用本目录的 `seen_windows.json`。该文件的 `complete` 表示已核查当前已知设计案例。若发现此前额外使用的例子，先补登记后重导出。原电脑的有效索引是 `D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76`，其余目录参数用实际文件位置。

```powershell
# $Output = new D-drive directory; $Index = valid frozen index; $Evidence = retrieval output
python .\dev_study\materialize_controlled.py --recipe .\dev_study\controlled_recipe.json --index "$Index" --out "$Output\controlled_dev.json"
python -m wqverify prepare --evidence "$Evidence\dev.evidence.json" --catalog .\dev_study\rules.json --out "$Output\dev.cases.json"
python -m wqverify seal --split dev --cases "$Output\dev.cases.json" --spec "$Output\controlled_dev.json" --policy .\dev_study\policy.json --author-prompt "$Evidence\author_prompt.txt" --catalog .\dev_study\rules.json --provenance "$Evidence\retrieval_provenance.json" --protocol-notes .\dev_study\protocol.md --out "$Output\dev_seal"
python -m wqverify run --seal "$Output\dev_seal" --kind real --out "$Output\dev_real"
python -m wqverify run --seal "$Output\dev_seal" --kind controlled --out "$Output\dev_controlled"
python -m wqverify blind --seal "$Output\dev_seal" --kind real --run-dir "$Output\dev_real" --out "$Output\blind_real"
python -m wqverify blind --seal "$Output\dev_seal" --kind controlled --run-dir "$Output\dev_controlled" --out "$Output\blind_controlled"
python .\dev_study\prepare_annotation.py --input "$Output\blind_real\blind_texts.json" --output "$Output\rater_packet"
```

模型使用本机 Ollama。真实开发试跑使用六组且不指定本机数据未能证实的适用参考。开发受控测试四类各一对，使用四个实际开发组作为基例。区间边界和证据删除仅对受控副本附加一个来自冻结索引的本站描述性片段，然后做成对扰动。这些区间用于比较观测与本站资料中的范围。真实输入保持原来各组的检索证据。配对目标及取值由 [配方](controlled_recipe.json) 预先列出，两个新增片段按内容哈希重建。

## 双人试标和正式验证

两位组员先一起检查陈述拆分和标签口径，再分别填写原始评分表。受控组使用 `blind_pairs.json` 和分别填写的配对表。先保存两份原始结果，再讨论分歧和裁决。匿名材料可以部分暴露输出文风，判断依据应采用随附观测和证据。为了控制上手时间，可先各做同一开发组的候选，再扩展。

正式测试需要确认独立试标、通用参考、区间和证据扰动的独立判定依据，再按 [实施包原说明](../README.zh-CN.md) 封存待测的 21 个真实组和 16 对受控输入。真实效果和 Cohen’s κ 需要两位真实标注者的原始结果。程序状态和标签完整性属于两种不同的证据。
