# 小组复现与版本导航

**组员先看[入门与运行入口说明](../START_HERE.zh-CN.md)。基线回放使用所指定的外部基线目录，默认是原D盘目录，不随Git分支切换；默认只复核报告。**

本目录保存 2026-12-02 已完成实验的轻量快照。没有新增创新模块。作者算法位于仓库根目录 wqrag/、scripts/ 等；不要在本目录寻找另一套修改过的作者源码。

- [最终结果总览](FINAL_RESULT.zh-CN.md)
- [完整复现报告和九张真实结果图](runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)
- [实际检测结果 CSV](runs/full_reproduction_20261202/results/tables/table3_detection_performance.csv)
- [最终111项审计记录](runs/full_reproduction_20261202/provenance/final_audit.json)
- [Git版本与回退说明](../docs/VERSION_CONTROL.zh-CN.md)
- [传感器相关原文范围澄清](../docs/SENSOR_SCOPE.zh-CN.md)
- [打包文件、原文件与副本SHA清单](package_manifest.json)

runner_snapshot/ 保存原机复现辅助脚本的原样快照；runs/ 保存生成结果、图表、表格和选择的运行证据。作者文献参考数字仍在根目录 paper_results/，本组实测结果在本目录 runs/，两者分开。

## 本机回放

D盘完整基线仍位于 D:/YXD/研究生/研一上/hrb/reproduction，没有移动或覆盖。已经安装环境、下载模型和数据的这台电脑，可使用：

    pwsh -File .\team_reproduction\replay-local-baseline.ps1

默认只重新核验并生成报告。需要全流程检查点回放时加 -FromStage detect。脚本读取 WQRAG_LOCAL_BASELINE_HOME 环境变量（如果设置），否则使用上述原机位置。

新clone没有环境、模型、训练权重、原始USGS数据、完整知识库PDF或向量数据库，不能直接cold run。runner_snapshot的路径假设属于原机布局，应在完整本地基线目录运行；后续改进分支另行开发新入口。审计JSON保留当时机器路径与原始哈希，不冒称那些文件全部在Git中。

## 结果边界

已完成4站16组检测、25文档/6450块、154条主解释、20条消融输出、两模型各20条配对输出、表1–7和9图。111项最终核验通过；论文发表数字未逐项对齐。站点身份、标签、KB代理/版本、窗口相关与时间缺口、GPU训练末尾原生退出和CPU连续分数差异均见报告。

本次仅提交轻量科研材料。环境、工具二进制、私钥/凭据、模型与权重、原始数据、SQLite、完整PDF和补充DOCX、PDF预览及带原文的检索trace仍在D盘，不上传。检索证据这里只给来源元数据与文本SHA。
