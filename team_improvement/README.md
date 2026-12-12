# 解释可靠性改进实施包 v1.0

本目录收录田同学提供的 WQ-RAG 改进原型，基于 2026 年 12 月 9 日的小组研究方案。原包的 29 个文件原样保留在导入提交 `80ad122`。当前分支在该提交上继续本机接入与验证。

- [实施包原说明](README.zh-CN.md)覆盖数据、检索、实验、标注和分析。
- [第一阶段操作指南](FIRST_STEPS.zh-CN.md)介绍如何从原复现导出窗口和分组。
- [实施状态](IMPLEMENTATION_STATUS.json)和[原离线日志](TEST_LOG.txt)记录交付时的验证范围。
- [原包文件校验表](SHA256SUMS.txt)对应导入提交，列出 28 个成员文件的 SHA-256。收到的整个 ZIP 的 SHA-256 为 `018247b0db9fe338b66ddf752aaf4a08347b4dbd72aa6e0bc6102e1c4c2064e2`。

## 从哪个目录运行

| 位置 | 用途 |
| --- | --- |
| 仓库根目录的 `wqrag/` 与 `run_pipeline.py` | 作者的检测、检索和生成流程 |
| [`wqverify/`](wqverify/) | 读取冻结数据和证据，比较原方法、事实整理版、检查提示版、检查纠错版 |
| [`guarded_report/`](guarded_report/README.md) | 输出可复核事实，复核通过的模型解释可另附 |
| [`config/`](config/) | 已见案例、参考规则、受控输入和实验协议模板 |
| [`tests/`](tests/) 与 [`demo/`](demo/) | 测试用例和使用预设回复的演示 |

从仓库根目录打开 PowerShell，进入本目录。GitHub 已提供解压后的文件。

```powershell
Set-Location .\team_improvement
python -m wqverify --help
python -m unittest discover -s tests -v
```

项目原入口仍在仓库根目录。改进包通过 `python -m wqverify` 启动，真实数据接入时再通过 `--repo` 指向团队仓库。

## 本机接入与实验进度

真实流程需要原复现环境、已有数据和索引，以及本地 Ollama 模型。原说明里的路径是示例。原复现电脑上的有效 Chroma 索引是 `D:\WQRAG_Runtime\chroma\2fad2c1fadda1a76`，证据输出路径宜使用 D 盘纯英文目录，以便工作副本能正常打开。冻结运行目录中同名的 `chroma_db` 曾创建失败，即使有 SQLite 文件也不应拿来运行。详情见[冻结复现报告](../team_reproduction/runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)。

[开发集接入和试跑说明](dev_study/README.md)记录实际分组、本地 Llama 试跑、正式实验的准备状态及两位组员的试标入口。

[正式冻结实验](test_study/README.md)记录四配置机器对照及独立事实评价的流程。[现有问题与进度](guarded_report/findings.zh-CN.md)逐项对照方案的三个痛点、证据、已完成改进和遗漏的评价。
