> 归档说明：这是 2026-12-02 原机实验材料的 Git 轻量副本。环境、权重、原始数据和完整 PDF 未随包分发；文中原机执行路径及审计哈希描述原始 D 盘运行。本副本仅调整 Markdown 导航，打包前后哈希见打包清单。本机回放请使用 team_reproduction/replay-local-baseline.ps1，勿直接在 runner_snapshot 中启动实验。

# WQ-RAG 本地复现记录

日期：2026-12-02。当前工作是复现作者方法；创新模块尚未实现，待复现结果说明后与团队讨论。

## 工作位置和源码

全部项目、虚拟环境、下载、模型、临时文件及缓存放在本目录 D:/YXD/研究生/研一上/hrb/reproduction。

原作者仓库：https://github.com/gulzara3/WQ-RAG 。团队仓库：https://github.com/annandyang/WQ-RAG-project 。两者 master 提交均为 a844eeac24de096ee065ec682b517ebb1e2cd82d，递归树 74 项完全相同。本地通过作者归档取得源码，61 个文件 Git blob SHA 全部匹配；没有新建或修改远程仓库。核验信息见 source_provenance.json、source_tree_manifest.json。

## 已执行的检查

- Python 3.13 隔离环境：.venv；CPU PyTorch 2.15.0+cpu。作者开发环境为 Python 3.12，环境差异保留在记录中。
- 原仓库现有测试：14 passed in 19.87s，日志 logs/upstream_tests.txt。
- pip check：No broken requirements found。各次运行的实际包版本见 runs/*/logs/pip_freeze_*.txt。
- Clackamas 14211010，2024-01-01 至 2024-03-31，真实 USGS 数据：8715 条原始记录；原预处理后 8716 条。训练/验证/测试窗口 251/51/51；四种检测器均运行完成，两个神经模型各训练 2 epochs。
- 这一小规模测试集 51 个窗口全部为 3σ 统计异常，AUC 无法定义。F1=1 的结果不具备双类别区分证据，只作为流程验证，不与论文完整实验比较。原始结果见 runs/baseline_14211010_2024-01-01_2024-03-31_e2/results/。
- 原 MiniLM + Chroma + MMR 检索执行成功：6 个随附文档切成 9 个 chunk，测试查询返回 6 个 chunk，日志 logs/kb_smoke.txt。
- 评价器反例：虚构的“DO 9999 mg/L”句子得到原 regulatory_accuracy=1.0。可核查 logs/evaluator_counterexample.json；这说明该自动分数不能代替事实准确率。
- 便携 Ollama 0.40.19 已实际启动；官方归档 SHA256 验证通过，密钥/模型/日志由子进程设置保存 D 盘。本地 HTTP 服务不需要付费大模型 API。模型生成是否完成请以 reproduction_status.json 的执行状态为准。

## 完整年份单站实验结果（已完成）

Clackamas 2021–2024 的 48 个月全部通过下载验证，原始 139851 行，清洗后 139793 行，窗口 4074/870/870，测试正类 27。PatchTST、LSTM-AE 各实际训练 100 轮；四种模型已执行完毕。F1 分别为 PatchTST 0.851064、LSTM-AE 0.530612、IF 0.724138、OC-SVM 0.489796。指标从保存的预测数组独立重算一致。

论文混淆矩阵对应 479/874 个正类，与本次 27/870 不一致；所以这些数字不能作为优于论文的证据。详见 [复现核验报告](REPRODUCTION_FINDINGS.zh-CN.md) 和完整年份 results/reproduction_summary.json。训练曲线、权重、指标 CSV 均已保存。

## 复现范围限制

1. 论文 White River 编号 03351000 的官方连续数据目录缺少五项水质参数；早期编号 03353200 实为 Eagle Creek at Zionsville，不能静默替换。尚不能声称完整四站复现。
2. 源码只附带 6/25 份知识文档。其余 19 份缺少精确文件版本和 chunk 快照；在补齐前仅能称随附语料的 RAG 验证。
3. --from-paper 读取作者转录表格，部分图还从均值/标准差模拟分布；这些图不作为本组实验结果。
4. 原预处理忽略 RDB 时区，长缺口删除后可能跨不连续时间构窗。为保留基线，本次未改变作者算法；完整月度原始响应与时区字段另行保留。
5. 3σ 标签是统计参考，不是专家核实的污染或根因真值；解释自动分数也不是根因准确率。

## 重复执行

在 PowerShell 7 中先切换到本目录。以下命令只在当前进程配置环境，不修改系统设置。

```powershell
. .\env.ps1
.\.venv\Scripts\python.exe -m pytest .\source\WQ-RAG-master\tests -q --basetemp .\tmp\pytest-rerun -o cache_dir=cache/pytest
.\run_baseline.ps1 -Quick
```

原版完整年份单站检测器运行命令（默认 100 epochs 并早停）：

```powershell
. .\env.ps1 -RunRoot .\runs\baseline_14211010_2021-01-01_2024-12-31_e100 -CpuThreads 8
.\.venv\Scripts\python.exe .\download_full_data.py
.\run_baseline.ps1 -SkipDownload -CpuThreads 8
```

下载辅助脚本采用与作者相同的月查询和解析器，以 4 个工作线程下载并保留每月 RDB。每月均验证成功后才发布合并 CSV；download_completeness.json 区分查询完整性和真实观测缺测率。

便携服务：.\start_ollama.ps1；如 11434 已占用，脚本会停止并报告，不替换其他服务。只需退出本次创建的服务时，先查 logs/ollama-process.json 中 PID，再核对该 PID 可执行路径后结束。首次模型下载仍需联网；推理可在本地运行。

## 后续讨论

SECOND_PRE_PLAN.zh-CN.md 是创新讨论草案，不是已批准实施方案，也不包含已完成创新结果。按用户要求，先汇报本次复现数据、指标及差异，再共同选择创新点。

完整年份检测输出已接入原 RAG，生成 3 个窗口的解释，但只有 1 个独立峰值时间（2024-05-30 09:15）。原四配置消融和 Llama/Mistral 双模型脚本也各在一条一季度样例上通过流程验证。N=1 消融或对照不能证明组件/模型优劣。完整范围和证据见 REPRODUCTION_FINDINGS.zh-CN.md。

再次生成完整年份样例时，在本目录运行：

```powershell
. .\env.ps1 -RunRoot .\runs\baseline_14211010_2021-01-01_2024-12-31_e100
.\start_ollama.ps1 -UseGpu
$env:HF_HUB_OFFLINE='1'
$env:OLLAMA_BASE_URL='http://127.0.0.1:11434'
.\.venv\Scripts\python.exe .\source\WQ-RAG-master\scripts\05_generate_explanations.py --station 14211010 --n 3 --model llama3:8b
```

首次依赖安装的已测试版本见 requirements-lock.txt。推理用模型已缓存在 D 盘；此处的本机 HTTP 端点不需要付费 API key。
