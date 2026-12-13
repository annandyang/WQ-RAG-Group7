# 正式留出实验和双人评估

原样真实测试从 [21 个正式测试组的名单和划分规则](../dev_study/real_split/README.md) 开始查看。

四个版本在同一个 Llama-3-8B 模型、同样的观测和同样的证据片段上比较。作者式原方法自由生成。三个结构化版本采用 Ollama 的 JSON Schema 约束、由程序固定的观测字段、证据短编号，以及模型生成的区间关系和正文。检查与纠错共用事实整理版初始稿。一次反馈之后重新核验，日志保留原始模型回复。

## 运行条件

在 D 盘的冻结 WQ-RAG 复现环境中进入 `team_improvement/`。最初的检索输入见[开发集接入说明](../dev_study/README.md)，同时准备真实冻结索引及本地 Ollama。本机实例使用 RTX 4060 及两路并发，记录的是各请求实际耗时。其他机器的耗时取决于硬件与并发。

- [受控用例配方](controlled_test_recipe.json)和[输入检查](controlled_input_audit.json)由冻结观测、可定位的站点描述性参考和独立算术产生。数值、边界、单位、证据删除各 4 对，对应 32 个输入、16 个不同的留出组。原始真实输入使用固定 MMR 检索，补充的描述性片段仅用于受控副本。
- [隔离和冻结说明](protocol.md)在看到任何正式输出之前写入封存包。[策略](policy.json)与 [开发双人试标记录](dev_calibration.json)保留在此。本地 `LOCK.json` 校验代码、模型、提示词、输入和证据摘要。
- 真实分组 21 组，受控输入经数据处理独立核查。站点资料给出的描述性范围只用于固定受控对照。正式封存的规则目录为空。

具体入口如下。所有输出目录为新建目录。先用现有复现脚本准备 `$Evidence`，再将 `$Run`、`$Index` 配置为自己的 D 盘路径。

```powershell
python -m test_study.build_controlled_spec --evidence "$Evidence\test.evidence.json" --provenance "$Evidence\retrieval_provenance.json" --index "$Index" --out "$Run\controlled_test.json" --recipe-out "$Run\controlled_recipe.json" --audit-out "$Run\controlled_input_audit.json"
python -m wqverify prepare --evidence "$Evidence\test.evidence.json" --catalog .\test_study\rules.json --out "$Run\test.cases.json"
python -m wqverify seal --split test --cases "$Run\test.cases.json" --spec "$Run\controlled_test.json" --policy .\test_study\policy.json --author-prompt "$Evidence\author_prompt.txt" --catalog .\test_study\rules.json --provenance "$Evidence\retrieval_provenance.json" --protocol-notes .\test_study\protocol.md --out "$Run\test_seal_v1"
python -m wqverify run --seal "$Run\test_seal_v1" --kind real --out "$Run\test_real_v1"
python -m wqverify run --seal "$Run\test_seal_v1" --kind controlled --out "$Run\test_controlled_v1"
python -m wqverify blind --seal "$Run\test_seal_v1" --kind real --run-dir "$Run\test_real_v1" --out "$Run\blind_test_real_v1"
python -m wqverify blind --seal "$Run\test_seal_v1" --kind controlled --run-dir "$Run\test_controlled_v1" --out "$Run\blind_test_controlled_v1"
python -m test_study.package_annotation --real-blind "$Run\blind_test_real_v1" --controlled-blind "$Run\blind_test_controlled_v1" --output "$Run\WQ-RAG_formal_annotation.zip"
```

## 报告口径

- 开发集裁决的 A 表只适用于已试标的一份回答。正式步骤仍由两位成员对同一份去标识陈述独立标注，分别保留 A/B，再记录裁决。建议先把数值、归因、适用性和后续建议拆成可分别验证的判断。
- [运行汇总](results/machine_results.json)给出自动通过、拦截、一次纠错恢复和成本。这里的放行状态由程序记账，机器通过率与人审事实支持指标实行不同分母。
- 最终人审使用 `python -m wqverify evaluate-real --help` 和 `python -m wqverify evaluate-pairs --help` 对照封存包进行统计。流程见[实施包手册](../README.zh-CN.md)。A/B 文件、长证据材料和隐藏版本映射来自本地实验档案，GitHub 保留程序、轻量结果和复现说明。

### 返回正式评分后的汇总

匿名包的机械清单有 1,245 个文本片段供复核。先按原文收敛为关键原子陈述，确保每个匿名候选都覆盖，再发给两位组员同一份清单。组员可以一人先检查一半候选的陈述切分，合并并锁定清单后，仍由两人独立评分全部同一范围。先保存独立原表，再讨论最后裁决。

把复核的清单另存为 claim_inventory.csv，字段为 claim_id、text_id、claim_text、claim_type，然后使用以下入口生成内容完全一致的 A、B 和裁决模板。组员只填写 label、reason。候选整体表与受控配对表使用匿名包自带模板。汇总命令应由保管私有配置映射的本机操作人使用。现在保留空白表，结果不填零。

```powershell
python -m wqverify claim-templates --blind-dir "$Run\blind_test_real_v1" --inventory "$Run\claim_inventory.csv" --out "$Run\locked_ratings"
python -m wqverify evaluate-real --seal "$Run\test_seal_v1" --run-dir "$Run\test_real_v1" --blind-dir "$Run\blind_test_real_v1" --rater-a "$Run\locked_ratings\rater_A.csv" --rater-b "$Run\locked_ratings\rater_B.csv" --adjudicated "$Run\locked_ratings\adjudicated.csv" --candidate-review "$Run\candidate_review_final.csv" --out "$Run\formal_real_evaluation"
python -m wqverify evaluate-pairs --seal "$Run\test_seal_v1" --run-dir "$Run\test_controlled_v1" --blind-dir "$Run\blind_test_controlled_v1" --labels "$Run\pair_review_final.csv" --out "$Run\formal_controlled_evaluation"
```
