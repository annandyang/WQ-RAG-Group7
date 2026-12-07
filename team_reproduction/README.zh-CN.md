> 归档说明：这是 2026-12-02 原机实验材料的 Git 轻量副本。环境、权重、原始数据和完整 PDF 未随包分发；文中原机执行路径及审计哈希描述原始 D 盘运行。本副本仅调整 Markdown 导航，打包前后哈希见打包清单。本机回放请使用 team_reproduction/replay-local-baseline.ps1，勿直接在 runner_snapshot 中启动实验。

# WQ-RAG 本地复现

2026-12-02：原可运行流程已完成并通过最终核验。创新模块尚未实施。当前权威入口为[最终结果](FINAL_RESULT.zh-CN.md)与[完整报告](runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)。

已保存四个作者实际使用站点的16组检测结果、8份神经网络权重、25文档/6450块知识库、154条主解释、20条消融输出、40条双模型对比输出、表1–7和9张真实结果图。最终111项检查无失败，61个作者源码文件保持原SHA，209份产物哈希已核对。

这是可核验的流程复现，尚未实现论文发表数字逐项相等。站点身份、标签/窗口、知识库版本、样本不足和原始预处理限制详见完整报告。训练结束时的原生退出异常保留；同GPU8份权重重放分数完全相同，CPU8份分类一致，但CPU连续分数严格检查未通过。未用论文汇总数填充本组结果。

项目、环境、模型、缓存、日志和临时文件均在D盘；Chroma为兼容当前Windows环境，单独保存在 `D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76`。本次主实验使用本机RTX4060 GPU加速，Ollama在本地推理，没有云端LLM API或租用GPU。任务创建的模型服务已退出。

在当前已配置的环境和冻结数据上重放：

```powershell
.\run_full_reproduction.ps1
```

使用PowerShell7，先切换到本目录。请保留 `.venv` 与 `.venv-gpu` 两个环境；GPU环境复用CPU环境的非Torch依赖。入口按检查点复用，不会通过改阈值或补造窗口凑样本。

- [最终审计和产物SHA](runs/full_reproduction_20261202/provenance/final_audit.json)
- [机器可读状态快照](reproduction_status.json)
- [实际检测表](runs/full_reproduction_20261202/results/tables/table3_detection_performance.csv)
- [真实结果图](runs/full_reproduction_20261202/results/figures)
- [历史单站阶段记录](runs/full_reproduction_20261202/provenance/final_closure_history/README.zh-CN.md)

`SECOND_PRE_PLAN.zh-CN.md`仍是未实施的创新讨论草案。本轮仅完成复现。
