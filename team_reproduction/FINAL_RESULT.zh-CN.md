> 归档说明：这是 2026-12-02 原机实验材料的 Git 轻量副本。环境、权重、原始数据和完整 PDF 未随包分发；文中原机执行路径及审计哈希描述原始 D 盘运行。本副本仅调整 Markdown 导航，打包前后哈希见打包清单。本机回放请使用 team_reproduction/replay-local-baseline.ps1，勿直接在 runner_snapshot 中启动实验。

# WQ-RAG 原方法复现结果

原流程已完成：4个作者实际使用站点、16项检测、25文档/6450检索块、154条主解释、20条消融记录、双模型实际配对N=20、9张真实结果图。原仓库测试14项通过，代码61文件哈希一致。

执行完成不等于发表数字完全一致：主文03351000仍不可用，按官方补充显式采用03353200 Eagle Creek；该站原首系列规则使有效清洗数据止于2023-07。历史标签/窗口、法规版本与原知识库文件未完全对齐。解释不足50和同峰值重复按实际披露。

[完整结果报告](runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)

[实际检测CSV](runs/full_reproduction_20261202/results/tables/table3_detection_performance.csv)；[实际解释CSV](runs/full_reproduction_20261202/results/tables/table4_explanation_quality.csv)；[核验与产物SHA](runs/full_reproduction_20261202/provenance/final_audit.json)。

在本目录运行：`.\run_full_reproduction.ps1`。

本次主结果使用用户已授权的本机NVIDIA GeForce RTX 4060 Laptop GPU（8GB级），经典模型/embedding使用CPU；Ollama为127.0.0.1本地HTTP接口，无付费/云端LLM API、无租GPU。CPU初始单站另行保留。GPU训练末尾0xC0000409原因未修复；同GPU8权重重放分数精确一致且正常退出。CPU8分类/F1/混淆计数一致但连续分数严格检查失败，两份证据分别保留。Chroma仅将持久化索引适配到D盘ASCII位置 D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76，原失败索引保留；核心源码61文件未改不等于零运行时适配。原自动分数不等于因果或监管事实正确性；没有用发表汇总数填充实际结果。
