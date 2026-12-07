# 本项目的版本与回退

Git不是每次保存文件就自动生成一个版本。

1. 修改文件只是工作区变化。
2. commit（提交）才把选定修改保存成本机的一版，带唯一提交编号。
3. push（推送）把这些提交同步到GitHub。
4. tag（标签）给某个提交起固定名字，不复制整套文件。
5. branch（分支）让后续开发沿不同路线前进；没有变动时多个分支可以指向同一提交。

## 已安排的版本

- master：仍指向作者提交a844eeac24de096ee065ec682b517ebb1e2cd82d，未移动。
- 标签 paper-source-a844eea：给作者原始版本命名。
- codex/reproduction-baseline：增加本组复现材料与导航，作者核心源码不改。
- 标签 baseline-reproduced-2026-12-02：给本轮已核验基线命名；实验日期是12月2日，归档提交在12月8日。
- codex/improvements：从这份基线出发的后续开发分支；目前没有新创新实现。

作者根目录仍保留，team_reproduction/集中存放本组脚本快照、报告和结果。根README仅增加导航，原说明仍在下方；LICENSE与CITATION保留。D盘原完整复现目录不受Git切换影响。

## 以后怎么保存或找回

你可以直接让我“保存当前版本”“给这次实验打标签”“查看复现基线”“撤销上次某项改动”。我会先核对工作区，保护尚未提交的修改，再提交、切换或回退，不需要你手动输入命令。

查看历史：

    git log --oneline --decorate --graph --all

只看旧版某文件：

    git show baseline-reproduced-2026-12-02:wqrag/explainer.py

需要在旧版基础上另开调查分支时，可在工作区干净后：

    git switch -c codex/review-baseline baseline-reproduced-2026-12-02

已推送的改动默认用git revert新增一条撤销提交，保留先前历史；不会默认使用强制推送或删除历史的reset方式。上述命令只是说明，之后可以由我操作。

## 切分支与运行入口是两件事

切换Git分支改变开发副本中的文件，但不会改变另一个D盘冻结目录。team_reproduction/replay-local-baseline.ps1默认调用冻结基线（可用WQRAG_LOCAL_BASELINE_HOME指定另一个D盘目录，但不根据分支自动切换）；未来运行改进代码必须使用当前分支的入口。详见[组员入门说明](../START_HERE.zh-CN.md)。

## 两个不同的D盘位置

- Git开发副本：D:/YXD/研究生/研一上/hrb/WQ-RAG-project
- 完整冻结实验：D:/YXD/研究生/研一上/hrb/reproduction

版本控制管理代码和轻量材料，不把模型、缓存或完整原始数据复制成每次提交。GitHub是远程同步副本；未commit、未push的内容不会自动得到远程备份。
