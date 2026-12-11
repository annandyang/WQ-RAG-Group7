# 第一阶段：从已完成的复现中提取后续研究数据
本工具包只改进解释层；不下载原始 USGS 数据、不重新训练模型、不改变冻结基线。

## 1. 找到路径
- repo：包含 `wqrag/explainer.py`、`wqrag/preprocessing.py` 的团队源码目录。
- processed：包含四站预处理 `*.npz`（StationData）的目录。
- results：包含 `scores_01646500.npz`、`detection_01646500.json`、`models/PatchTST_01646500.pt` 和 `explanations/` 的目录。
- kb-index：已复现的 `chroma_db` 目录（包含 `chroma.sqlite3`）。

Proposal 附录列出的冻结运行根目录为 `D:/YXD/研究生/研一上/hrb/reproduction/runs/full_reproduction_20261202/`，实际缓存与模型可能另放，以本机路径为准。

解压到 `D:\WQ_RAG_improvement_v1`（或其他新目录），激活原项目的 Python 环境，进入该目录。
```
python -m unittest discover -s tests -v
python -m wqverify --help
```

## 2. 核实此前已使用过的案例
```
python -m wqverify seen-inventory --results "D:\实际路径\results" --out D:\WQ-RAG-improvement\seen_inventory.csv
```
如果输出父目录不存在，先创建。检查历次解释、消融和 LLM 比较的窗口编号。已用过是指实际讨论或用于设计的案例，而非所有仅生成过的文本。
复制 `config/seen.TEMPLATE.json` 为 `seen.json`，加入所有实际用过的窗口，尤其是此前讨论过的 Clackamas 案例。确认完毕再设 `complete=true`。已知 Potomac 265 已填写。若已有开发案例超过预定 Dev 名额，应修订数据协议，不能把看过的案例放入 Test。

## 3. 导出分组（不训练）
```
python -m wqverify export --repo "D:\实际团队源码" --processed "D:\实际缓存\data\processed" --results "D:\实际冻结运行\results" --seen seen.json --out D:\WQ-RAG-improvement\export
```
新输出目录应不存在。检查 `counts.csv` 是否吻合249/226/27及各站明细；`manifest.DRAFT.json` 中 Dev=6、Test=21，已见组均为 Dev。
如数量不同，保留差异，先调整并确认协议，不强行凑数。

## 4. 生成小型审查包
```
python pack_for_review.py --export-dir D:\WQ-RAG-improvement\export --out D:\WQ-RAG-improvement\review_packet.zip
```
只包含分组表、连续性结果、已见案例、来源摘要及6组Dev观测。不含原始CSV、模型权重、NPZ、完整知识库或Test解释。
随后依照 README 第2节提取固定证据。经授权可再用 `--evidence-dir` 与 `--include-dev-evidence` 参数生成包含Dev检索片段的新包。不要上传原始大文件。
