> 归档说明：这是 2026-12-02 原机实验材料的 Git 轻量副本。环境、权重、原始数据和完整 PDF 未随包分发；文中原机执行路径及审计哈希描述原始 D 盘运行。本副本仅调整 Markdown 导航，打包前后哈希见打包清单。本机回放请使用 team_reproduction/replay-local-baseline.ps1，勿直接在 runner_snapshot 中启动实验。

# WQ-RAG 原方法复现最终报告

报告生成时间（北京时间，Asia/Shanghai）：2026-12-02T03:55:14.639860+08:00。本次范围为原 WQ-RAG 方法重新运行。

已完成四个作者实际使用站点的 16 项检测实验、25 文档检索库、本地解释生成、四配置消融、双 LLM 比较、原自动评价和九张真实结果图。实际主解释为 154/200 条，双模型实际配对 N=20/50。完成指流程及可验证产物齐全；不代表发表数字逐项对齐。

主文 03351000 的五参数历史水质数据仍不可得。按官方补充 S1.2 使用 03353200，并显式标注实际为 Eagle Creek；没有把两个测站称为同一地点。测试窗口、统计标签和知识库文件版本未与发表实验完全对齐，因此下面数字只作描述性对照，不能据此声称优于原论文。

## 1. 代码、数据及运行环境

- 固定作者提交：a844eeac24de096ee065ec682b517ebb1e2cd82d；重新计算并核对全部 61 个受跟踪文件的 Git blob SHA，核心作者源码未改。外部runner/runtime adapter另有明确适配：补充站号映射、运行/产物核验、Chroma的D盘ASCII持久化位置；不把源码未改说成零适配。
- 四站2021–2024共192个月下载响应由独立数据审计核验。主结果Torch=2.15.0+cu132，CUDA=13.2，使用本机NVIDIA GeForce RTX 4060 Laptop GPU（8GB级显存，用户已授权GPU）；四站运行环境一致，按实际环境JSON读取。深度检测器使用本机GPU，主Llama3生成有GPU驻留证据；IF/OC-SVM与embedding使用CPU。
- Ollama实际接口为http://127.0.0.1:11434（本机loopback，127.0.0.1）；运行证据中Llama3驻留显存5,557,452,799 bytes。没有使用付费或云端LLM API，没有租用GPU。初始CPU单站实验单独保留，不能把本次四站主结果称为整体无GPU完成。
- 原仓库测试本次运行：14 passed，退出码 0，耗时 15.32 秒。命令：python -m pytest source/WQ-RAG-master/tests -q。
- 最终审计状态：validated_with_shortfalls；复核209个产物哈希，并再次从保存向量计算P/R/F1/CSI/AUC。同GPU加载8份保存权重重放全部测试窗口，rtol=1e-5/atol=1e-7下逐元素完全相等、最大绝差0；外层观察重放进程退出0。
- CPU独立工作进程退出0，完成8模型结构/分类审计与16个模型-站点结果的保存向量指标复核；8/8的阈值分类、F1和混淆计数完全一致。连续scores原rtol=0.0001/atol=1e-06检查仅0/8通过，严格数值等价失败，最大绝差0.00126981735，最大AUC绝差0.000540357987；没有扩大容差或改模型来抹去差异。
- 初始CPU严格失败证明及随后完整8项差异审计分别保留；同GPU精确重放和CPU分类一致不等于跨CPU/GPU连续分数相同。[PyTorch 2.15数值精度说明](https://docs.pytorch.org/docs/2.15/notes/numerical_accuracy.html)指出跨平台/后端浮点结果不保证逐位相同；这不构成对本次差异根因的证明，也不把原容差失败改称通过。
- 初始失败JSON本身完整保留，但其引用的helper SHA为8fe9606dbbedaf2f7345076cd61f4920a60fcea18a820b0caa8250c3488cc40b；与保留的初始helper快照匹配状态为False。本次未找到匹配源码，不能声称已完整还原初始失败脚本版本；它只作为历史失败记录。当前成功依据是另行核验helper SHA及相同24份输入哈希的正式GPU/CPU证据。
- 运行时限制：GPU检测主结果落盘后曾发生0xC0000409；独立小规模含LSTM训练的进程复现该退出，而仅Patch/保存权重推理进程正常退出。故障与这些观测相关，但底层原因尚未定位或修复。V2只在同GPU严格重放、CPU分类/结构审计和原检查点复用均有证据时接受检测产物；不忽略任意非零退出，其他阶段没有此例外。
- 所有 3σ/4σ 指标沿用原统计定义，不能解释为污染事件或实际根因真值。重叠窗口可能对应同一峰值。

[GPU与新测试证据](provenance/gpu_environment.json)；[14项测试原始日志](provenance/gpu_environment_tests_torch215.txt)；[本机Llama显存驻留证据](provenance/ollama_gpu_runtime_llama3.json)；[最终产物审计](provenance/final_audit.json)；[同GPU严格权重重放](provenance/gpu_weight_forward_verification.json)；[CPU完整差异/分类审计](provenance/cpu_weight_forward_verification.json)；[保留的初始CPU严格失败](provenance/cpu_weight_forward_verification.initial_strict_failed_7a5e3e597b00.json)；[独立原生退出诊断](provenance/native_runtime_diagnosis.json)；[原生退出警告与证据](provenance/native_shutdown_warning.json)；[独立数据审计](../../DATA_REPRODUCTION_AUDIT.json)。

## 2. 实际站点、样本和标签

主文→补充映射为 03351000→03353200。USGS 03353200 的官方实体为 EAGLE CREEK AT ZIONSVILLE, IN，NAD83 纬度 39.94642217、经度 -86.260249。主文 White River 03351000 与该实体不同。下文 White 发表参考数值只通过这一显式作者映射连接，不能假设原主文数据身份已解决。

[官方站名与坐标证据](provenance/station_metadata_03353200.json)；[本次Table1原始CSV](results/tables/table1_stations.csv)。
Table1的SC_range_uScm保留作者代码中的站点背景范围，不是本次观测的最小值和最大值；Eagle沿用的原White背景字段不能当作该测站的实测化学范围。图1的范围另按本次清洗后观测值计算。

### 五项输入参数与实际配置

论文Table2是输入参数、USGS代码和单位，不是模型超参数表。下表来自实际运行配置，代码前导0保留。

| 序号 | 参数 | USGS代码 | 单位 | 内部列名 |
| --- | --- | --- | --- | --- |
| 1 | Temperature | 00010 | °C | Temperature_C |
| 2 | SC | 00095 | µS/cm | Conductivity_uScm |
| 3 | DO | 00300 | mg/L | DO_mgL |
| 4 | pH | 00400 | — | pH |
| 5 | Turbidity | 63680 | FNU | Turbidity_FNU |

实际分窗96步、stride=24，train/val/test=0.7/0.15/0.15；最大epochs=100、early-stop patience=10，seed=42。实际模型、阈值、RAG和LLM完整配置另列，不称为论文Table2。
[实际Table2输入参数CSV](results/tables/table2_input_parameters.csv)；[Table2来源及JSON](results/tables/table2_input_parameters.json)；[实际runtime配置快照](results/tables/actual_run_config.json)；[实际超参数CSV](results/tables/actual_hyperparameters.csv)。

| 实际站号 | 站点 | tidy后原始行 | 清洗行 | 本次test N | 本次正例 | 发表参考N/正例 |
| --- | --- | --- | --- | --- | --- | --- |
| 01646500 | Potomac River | 139507 | 134624 | 838 | 137 | 841/458 |
| 03353200 | Eagle Creek（作者补充称 White） | 139568 | 79431 | 493 | 70 | 356/217 |
| 11447650 | Sacramento River | 140240 | 138488 | 862 | 62 | 866/477 |
| 14211010 | Clackamas River | 139851 | 139793 | 870 | 27 | 874/479 |

实际有效清洗时间范围（本地墙钟）：

- 01646500：2021-01-01 00:00:00 至 2024-12-31 23:45:00。
- 03353200：2021-01-01 00:00:00 至 2023-07-19 11:30:00。
- 11447650：2021-01-01 00:00:00 至 2024-12-31 23:45:00。
- 14211010：2021-01-01 00:00:00 至 2024-12-31 23:45:00。

Eagle的重要限制：原_tidy选取浊度首系列 53404_63680，而忽略备选系列 ['247903_63680']。所以原始响应虽完整取得2021–2024，主基线有效清洗数据仅到 2023-07-19 11:30:00。这不是2024有效数据完整进入训练的证据。只读系列补齐诊断仍未恢复论文统计，且未用于主CSV/NPZ或训练；本次保持原作者选择规则。
[Eagle多系列覆盖与只读诊断](../../EAGLE_TIMESERIES_AUDIT.json)。

Clackamas 原始行数与论文同为139,851，但当前标签分布仍与发表参考不同。相同行数不保证历史观测值、缺失掩码、统计量或切分身份相同。不能通过多训练轮次或调检测阈值改变已固定的评价标签。

### 原窗口的时间连续性限制

原clean_series在长缺口删除行，make_windows再按剩余行拼接，没有时间连续性保护。报告从NPZ test_index统一到datetime64[ns]后，按原96点/stride24逐窗检查；正常首末时间差为23.75小时。以下是实际测试窗口计数，不修改原数组。

| 站号 | 跨非15分钟缺口窗口/总窗口 | 最大首末跨度（小时） |
| --- | --- | --- |
| 01646500 | 16/838 | 26.50 |
| 03353200 | 37/493 | 833.50 |
| 11447650 | 4/862 | 24.00 |
| 14211010 | 25/870 | 27.75 |

因此96个保留采样点不必然代表连续24小时。尤其Eagle跨缺口窗口可覆盖很长日历时间；解释中所谓日周期、事件持续时间和窗口独立性需要这一限制，不能自动按连续24小时理解。

| 站号 | 实际解释中跨缺口窗口/解释N | 解释窗口最大跨度（小时） |
| --- | --- | --- |
| 01646500 | 0/50 | 23.75 |
| 03353200 | 8/50 | 833.50 |
| 11447650 | 0/34 | 23.75 |
| 14211010 | 4/20 | 27.00 |

[逐站窗口与入选解释连续性审计（含12份输入哈希）](provenance/test_window_timestamp_continuity_audit.json)。

## 3. 四站16项检测结果与发表值

每个单元格为“本次 / 发表参考”；未定义/未报告是原协议或单类数据造成的真实缺项，不填0。传统IF/OC-SVM沿用作者表的AUC不报告口径。此表不是可比数据集上的性能提升实验。

### Potomac River（01646500；发表参考ID 01646500）

| 模型 | Precision | Recall | F1 | AUC |
| --- | --- | --- | --- | --- |
| PatchTST | 0.700 / 0.608 | 0.562 / 1.000 | 0.623 / 0.756 | 0.937 / 0.906 |
| LSTM-AE | 0.571 / 0.765 | 0.117 / 0.882 | 0.194 / 0.819 | 0.880 / 0.864 |
| IF | 0.800 / 0.847 | 0.350 / 0.328 | 0.487 / 0.472 | 未定义/未报告 / 未定义/未报告 |
| OC-SVM | 0.645 / 0.617 | 0.715 / 0.989 | 0.678 / 0.760 | 未定义/未报告 / 未定义/未报告 |

### Eagle Creek（作者补充称 White）（03353200；发表参考ID 03351000）

| 模型 | Precision | Recall | F1 | AUC |
| --- | --- | --- | --- | --- |
| PatchTST | 0.588 / 0.646 | 0.714 / 1.000 | 0.645 / 0.785 | 0.927 / 0.896 |
| LSTM-AE | 0.484 / 0.704 | 0.657 / 0.820 | 0.558 / 0.757 | 0.894 / 0.695 |
| IF | 0.541 / 0.712 | 0.657 / 0.581 | 0.594 / 0.640 | 未定义/未报告 / 未定义/未报告 |
| OC-SVM | 0.454 / 0.672 | 0.629 / 0.954 | 0.527 / 0.789 | 未定义/未报告 / 未定义/未报告 |

### Sacramento River（11447650；发表参考ID 11447650）

| 模型 | Precision | Recall | F1 | AUC |
| --- | --- | --- | --- | --- |
| PatchTST | 1.000 / 0.619 | 0.548 / 1.000 | 0.708 / 0.764 | 0.975 / 0.860 |
| LSTM-AE | 0.512 / 0.738 | 1.000 / 0.979 | 0.678 / 0.841 | 0.994 / 0.870 |
| IF | 0.838 / 0.752 | 1.000 / 0.501 | 0.912 / 0.601 | 未定义/未报告 / 未定义/未报告 |
| OC-SVM | 0.549 / 0.633 | 1.000 / 0.979 | 0.709 / 0.769 | 未定义/未报告 / 未定义/未报告 |

### Clackamas River（14211010；发表参考ID 14211010）

| 模型 | Precision | Recall | F1 | AUC |
| --- | --- | --- | --- | --- |
| PatchTST | 1.000 / 0.629 | 0.741 / 1.000 | 0.851 / 0.773 | 0.993 / 0.892 |
| LSTM-AE | 0.500 / 0.672 | 0.296 / 0.985 | 0.372 / 0.799 | 0.894 / 0.953 |
| IF | 0.677 / 0.767 | 0.778 / 0.701 | 0.724 / 0.733 | 未定义/未报告 / 未定义/未报告 |
| OC-SVM | 0.545 / 0.653 | 0.444 / 0.919 | 0.490 / 0.763 | 未定义/未报告 / 未定义/未报告 |

[本次Table3完整指标与混淆计数CSV](results/tables/table3_detection_performance.csv)；[作者发表参考CSV](../../../paper_results/table3_detection_performance.csv)。

## 4. 解释数量与原自动评价

原评价器检查段落、EPA/WHO、数字单位与行动关键词是否出现；分数不等于监管事实准确率、专家可执行性或因果诊断准确率。

| 实际站号 | 实际N | 距50不足 | 唯一峰值时刻 | 完整性 | 监管关键词 | 行动关键词 | Overall本次/发表 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01646500 | 50 | 0 | 25 | 1.000 | 0.880 | 0.785 | 0.888 / 0.831 |
| 03353200 | 50 | 0 | 16 | 1.000 | 0.976 | 0.805 | 0.927 / 0.856 |
| 11447650 | 34 | 16 | 23 | 1.000 | 0.982 | 0.794 | 0.925 / 0.878 |
| 14211010 | 20 | 30 | 6 | 1.000 | 0.950 | 0.787 | 0.912 / 0.846 |

主解释共 154 条、按站点加时间去重峰值 70 个。未复制窗口或改阈值凑满50；唯一峰值也不等于独立污染事故。原跨站总分保持作者“站点均值的均值”聚合，不能在每站N不同后擅自解释为样本加权均值。

[本次Table4及各站SD](results/tables/table4_explanation_quality.csv)；[生成实际范围](results/explanations/generation_scope.json)；[逐解释真实评分](results/tables/explanation_scores_all.csv)。

## 5. 消融与双模型配对

| 配置 | 实际N | 完整性 | 监管关键词 | 行动关键词 | Overall本次/发表 |
| --- | --- | --- | --- | --- | --- |
| Full Pipeline | 5 | 1.000 | 1.000 | 0.750 | 0.917 / 0.840 |
| LLM Only | 5 | 1.000 | 0.200 | 1.000 | 0.733 / 0.700 |
| LLM + RAG | 5 | 0.600 | 0.400 | 0.500 | 0.500 / 0.630 |
| LLM + Context | 5 | 1.000 | 0.600 | 0.650 | 0.750 / 0.600 |

四配置实际总记录数 20；每组计数为 {'Full Pipeline': 5, 'LLM Only': 5, 'LLM + RAG': 5, 'LLM + Context': 5}，每组唯一峰值时刻数为 {'Full Pipeline': 2, 'LLM Only': 2, 'LLM + RAG': 2, 'LLM + Context': 2}，不可当作5个独立事件。仅当四组均为5时才是5×4=20；窗口之间相关且原消融提示结构并非完全相同，因此不作单一组件因果效应或显著性断言。

[本次Table5](results/tables/table5_ablation.csv)。

| 模型 | 实际配对N | 完整性 | 监管关键词 | 行动关键词 | Overall本次/发表 |
| --- | --- | --- | --- | --- | --- |
| llama3:8b | 20 | 1.000 | 0.950 | 0.787 | 0.913 / 0.822 |
| mistral:7b | 20 | 1.000 | 0.800 | 0.688 | 0.829 / 0.741 |

Llama相对Mistral的原Overall配对差：胜 14、平 3、负 3，N=20；比较中唯一峰值时刻为 6。这是同一批实际窗口的描述性计数。重叠窗口不独立，原程序Cohen's d仅作描述，不能据此宣称独立事件层面的显著优势。

[本次Table6与原效应量](results/tables/table6_llm_comparison.csv)；[实际逐窗口配对差](results/tables/table6_paired_differences.csv)；[比较范围及不足50的事实](results/explanations/comparison_scope.json)。

## 6. 4σ极端窗口

| 站点 | 窗口计数 | 主要参数 | 最大绝对z | 平均绝对z |
| --- | --- | --- | --- | --- |
| Potomac River, DC | 36 | Turbidity (27), pH (9) | 9.880 | 6.343 |
| Eagle Creek at Zionsville, IN (author supplement calls White River) | 26 | Turbidity (18), pH (8) | 11.980 | 6.861 |
| Sacramento River, CA | 54 | Turbidity (54) | 18.486 | 9.257 |
| Clackamas River, OR | 17 | Turbidity (17) | 9.005 | 5.709 |
| Total | 133 |  | 18.486 | 7.546 |

4σ是同一训练统计量下的更严格筛选，不是独立事故或根因标签；表内Total按原程序聚合，不能把重叠窗口计数当成独立事件数。

[本次Table7完整CSV](results/tables/table7_extreme_events.csv)。

## 7. 知识库重建及严格复现限制

实际知识库为25文档、6450块；论文报告约1,200块。分块为1000/200字符，embedding=sentence-transformers/all-MiniLM-L6-v2，MMR k=6、候选20、λ=0.7。来源和版本不相同，块数增加不能理解为方法改进或原始字节完全复原。

- 案例中4份为官方摘要依据的明确summary proxy：Liao_2024.summary_proxy.txt, Liu_2020.summary_proxy.txt, Perelman_2012.summary_proxy.txt, Wang_2023.summary_proxy.txt；1份为Leigh作者预印本：author preprint arXiv:1810.13076v2。
- 清单#1版本：40 CFR, annual edition revised July 1, 2025 (GovInfo part PDF)；#2版本：40 CFR, annual edition revised July 1, 2025 (GovInfo Part 143 including Subparts A and B)。2025版法规与论文所用当时网页/历史法规不保证一致，不能声称完成2021–2024历史法律合规重现。
- #7使用明确披露的替代文件：Stage 2 Disinfectants and Disinfection Byproducts Rule: Compliance Monitoring Plan Template (July 2013, EPA Region 8)。Ambiguous manifest entry: author gives no exact guidance title or document number. This actual July-2013 official EPA Region-8 document is an explicit substitute, not a claim of exact author source identity.
- #9是原USGS页的选页摘录：excerpt: field-meter calibration, monitor maintenance and field calibration, troubleshooting and field notes, record computation/correction/review QA, Attachment 8 calibration/data-correction/accuracy table，不是已验证与作者原文件相同的独立全文。
- 作者未提供原25份KB文件哈希、完整索引和原检索块；本次文件均留存来源及SHA，但不能证明与原实验逐字节一致。冻结库保留station_03351000_white.txt中的White/Indianapolis背景，而实际03353200输入为Eagle Creek；站点背景证据可能错配，不能称作已完成站点知识校正。

[25文档冻结哈希清单](provenance/kb_snapshot.json)；[真实索引范围](provenance/kb_index.json)；[法规/技术来源及版本](provenance/reg_tech_sources.json)；[案例来源/代理及许可](provenance/case_study_sources.json)。

Windows路径兼容修复：实际向量索引位于 D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76；原项目中文路径下失败的索引仍保留于 D:\YXD\研究生\研一上\hrb\reproduction\runs\full_reproduction_20261202\chroma_db。成对1200向量探针中，中文路径写入进程退出0但没有HNSW bin，独立重开读取失败；D盘ASCII路径写入和重开查询均退出0且存在bin。这是当前环境下的可重复观测，不泛化为所有Chroma版本的结论。
只调整runtime adapter的C.CHROMA_DB_DIR；25份知识来源、冻结哈希、MiniLM embedding、1000/200分块和MMR参数保持不变。正式25源索引的重开来源/数量由最终审计核对。项目输出与外部运行时索引均在D盘；这一修复不是算法创新。
最终审计在关闭其自身embedded client后冻结5个外部SQLite/bin文件；报告逐一复核其字节数和SHA256，来源路径仍与25源冻结清单对应。
[中文/ASCII持久化成对试验](provenance/chroma_unicode_probe.json)；[正式索引位置与冻结参数](provenance/kb_index.json)。

## 8. 官方补充材料的可核查差异

- S1.2明确使用03353200，与主文03351000不同；官方站点身份已显式映射。
- S5的DO_mgL Value=32.897、Z-score=+8.29。若表格来自所述清洗后输入，它与DO上界25不相容；可能是原始读数、不同版本/口径或转录差异，材料没有说明。
- S7温度29.33/z=+4.11，S8温度25.773/z=+4.27。固定同站正σ时数值与z顺序必须同向；两个打印值不能同时成立。不同窗口本身不能消除该约束，可能的统计版本/字段/转录差异仍未确定。
- 补充未提供训练μ/σ向量、精确切分/事件时间戳、历史逐窗口score/label或模型文件；S4列出的旧CSV命名在固定归档中未找到。不能从此推定研究不当行为，也不能反解后改参数追平。

[补充材料逐项审计与原单元格定位](provenance/supplement_reproducibility_audit.md)；[补充审计JSON](provenance/supplement_reproducibility_audit.json)。

## 9. 保留的CPU初始结果与主GPU结果分开

初始Clackamas四年CPU运行保留在独立目录，Torch=2.15.0+cpu（来自该次pip freeze）。它不是本报告四站GPU主结果；先前2.14临时GPU产物也不与本次实际环境结果混合。

| 模型 | CPU初始F1 | 本次四站主运行中Clackamas F1 |
| --- | --- | --- |
| PatchTST | 0.851 | 0.851 |
| LSTM-AE | 0.531 | 0.372 |
| IF | 0.724 | 0.724 |
| OC-SVM | 0.490 | 0.490 |

[保留的CPU初始运行及独立核验](../baseline_14211010_2021-01-01_2024-12-31_e100/results/reproduction_summary.json)；[CPU环境冻结证据](../baseline_14211010_2021-01-01_2024-12-31_e100/logs/pip_freeze_20261201T174350309Z.txt)。

## 10. 实际结果图

以下均由本次实际表格、实际逐窗口向量、记录的训练损失和真实解释评分生成；没有使用 --from-paper 的展示重绘/合成逐例路径。显示注释修正和局限保留在最终审计。

### 图1 实际监测站地图与显式站号映射

![图1 实际监测站地图与显式站号映射](results/figures/fig01_station_map.png)

### 图3 本次检测指标

![图3 本次检测指标](results/figures/fig03_detection_performance.png)

### 图4 本次记录的训练与验证损失

![图4 本次记录的训练与验证损失](results/figures/fig04_training_curves.png)

### 图5 本次重构误差与ROC

![图5 本次重构误差与ROC](results/figures/fig05_reconstruction_error.png)

### 图6 本次Clackamas时间序列

![图6 本次Clackamas时间序列](results/figures/fig06_timeseries.png)

### 图7 本次解释自动文本分数与实际样本量

![图7 本次解释自动文本分数与实际样本量](results/figures/fig07_explanation_quality.png)

### 图8 本次实际配对LLM比较

![图8 本次实际配对LLM比较](results/figures/fig08_llm_comparison.png)

### 图9 本次混淆矩阵

![图9 本次混淆矩阵](results/figures/fig09_confusion_matrices.png)

### 图10 本次每站F1最高模型

![图10 本次每站F1最高模型](results/figures/fig10_best_model.png)

## 11. 运行入口与证据

在reproduction目录使用以下单一入口；项目内产物和外部ASCII索引 D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76 均位于D盘。入口按已有缓存、V2产物核验和本地Ollama流程执行；不能手工混入其他run或发表参考数。

```powershell
.\run_full_reproduction.ps1
```

[一键运行脚本](../../runner_snapshot/run_full_reproduction.ps1)；[原程序最终验证](results/final_validation.json)；[最终审计及产物SHA](provenance/final_audit.json)；[数据来源与统计缺口](../../DATA_REPRODUCTION_AUDIT.json)。

仍未达成的是原始历史执行状态与发表数字的逐项相等，而不是遗漏未运行的原管线阶段。实际样本不足、版本差异、统计标签和窗口相关性均已披露；报告不据此作性能优越、法律合规或真实根因确认。
