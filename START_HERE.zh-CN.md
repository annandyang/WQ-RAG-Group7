# 组员第一次进入：先看这里

从 [21 个正式测试组的完整名单和重算入口](team_improvement/dev_study/real_split/README.md) 可以追溯 V1 的 2/21 与 V2 的 21/21 对比所用样本。

这份说明回答三件事：版本如何保留、运行时用哪份代码、组员从哪里开始。

当前进度。原方法复现已归档。田同学的解释可靠性原型、开发验证和正式留出机器实验均已完成。正式双人评分及 12 月 15 日现场展示待完成。组员可从[课程十项交付清单](docs/course_delivery/COURSE_REQUIREMENTS.zh-CN.md)、[项目结果报告](docs/course_delivery/PROJECT_REPORT.zh-CN.md)及[正式实验](team_improvement/test_study/README.md)查看证据和待办。

## 1. 一个仓库保留历史，工作区一次展开一版

例如我们以后修改 wqrag/explainer.py：
- 作者原版记录在 master 和 paper-source-a844eea 标签中。
- 已完成复现的版本记录在 baseline-reproduced-2026-12-02 标签中。
- 后续修改放在 codex/improvements 或组员各自的开发分支中。

不同历史版本由Git记录。切换分支或版本时，同一路径的文件显示被选中版本的内容；不是把所有版本的Python文件一起运行。作者原始入口会加载当前分支的 wqrag/。本分支另有独立的改进实验入口 `team_improvement/wqverify`，见下文。

只有commit才形成保存点；push同步到GitHub；tag给保存点命名。未提交的改动不会自动成为历史。

## 2. 目录各自负责什么

- wqrag/：当前检出分支的算法代码。以后真正改模型、检索或评价时，主要看这里。
- scripts/和run_pipeline.py：作者原有的分阶段和总流程入口。
- team_reproduction/runs/：小组12月2日已完成实验的表格、图、解释和审计，是保存的结果。
- team_reproduction/runner_snapshot/：原机复现辅助脚本的档案；不是另一个可以随便启动的安装环境。
- paper_results/：作者提供的论文参考数字，不是本组实测结果。
- [team_improvement/](team_improvement/README.md)：田同学的解释层原型、配置模板、离线测试及操作说明。
- docs/：组员说明、版本操作与方法范围说明。

查看[复现报告](team_reproduction/runs/full_reproduction_20261202/FINAL_REPRODUCTION_REPORT.zh-CN.md)，不需要训练模型，也不需要安装Python。

## 3. 现在启动命令究竟运行什么

### A. 本机复现基线回放

    pwsh -File .\team_reproduction\replay-local-baseline.ps1

未设置WQRAG_LOCAL_BASELINE_HOME时，它默认调用原机D:/YXD/研究生/研一上/hrb/reproduction里的完整冻结基线；该环境变量可显式指定另一个D盘基线目录，但不会根据Git分支自动选择。需要执行算法阶段时，作者源码取自所选基线目录的source/WQ-RAG-master/wqrag。默认FromStage=report，只复核保存产物并重新生成报告，不导入算法包进行检测，也不重新训练检测器或调用LLM。

即使当前Git分支切换到codex/improvements，这个入口仍使用所选外部基线目录，不会自动测试我们将来的改进。该脚本也不适用于组员刚clone的电脑。

### B. 作者原始总入口

    python .\run_pipeline.py

该入口调用同一Git工作副本的scripts/，并加载这份工作副本里的wqrag/。它使用当前分支的代码；后续若我们在本分支修改wqrag/，加载的就会是修改后的文件。

但它仍是作者原始流程，不等于已经集成我们已审计的站点适配、完整环境和全部数据。新clone不要把直接执行它视为能立即重现12月2日结果；完整运行还需依赖、数据、知识库、Ollama及模型，原流程的已知限制见复现报告。

### C. 后续改进实验

从仓库根目录进入 team_improvement，运行独立的模块入口。下面两条 Python 命令分别显示入口说明和运行离线测试。

    Set-Location .\team_improvement
    python -m wqverify --help
    python -m unittest discover -s tests -v
    Set-Location ..

真实实验的本机数据、索引路径和准备流程见[实施包说明](team_improvement/README.md)。实验产物应存到 D 盘独立运行目录。

若不确定Python会加载哪里，可在仓库根目录、已配置Python环境中检查：

    git branch --show-current
    git rev-parse --short HEAD
    python -c "import wqrag; print(wqrag.__file__)"

前两行显示分支和提交；第三行只打印实际加载的包路径，不运行实验。数据输出目录另由WQRAG_ROOT配置，不能只凭分支名称推断使用了哪份数据。

## 4. 组员上手顺序

1. 获得这个私有仓库的访问权限后，先从codex/improvements分支阅读本说明。
2. 看复现报告，理解已有结论、实际样本数以及不能与论文数字完全对齐的原因。
3. 在 wqrag/ 查看作者原流程，在 team_improvement/ 查看改进原型。查看代码和报告不需要先下载模型。
4. 需要本地实验时，再按小组统一的环境、数据和入口准备运行条件。GitHub轻量包不包含完整运行环境或数据模型。
5. 各自在自己的开发分支修改，通过提交和代码审阅合并；保留复现基线标签。

组员如果要在D盘clone，可以从下面这条命令开始（登录的GitHub账号须已有访问权限）：

    git clone -b codex/improvements https://github.com/annandyang/WQ-RAG-project.git D:\WQ-RAG-project

两个人若改同一文件的同一段，合并时可能需要解决冲突。Git会提示处理，不是运行时自动混用两个版本。组员不应直接覆盖他人的未提交修改或改动冻结基线。

当前本机Git开发副本是D:/YXD/研究生/研一上/hrb/WQ-RAG-project；完整冻结实验是另一个目录D:/YXD/研究生/研一上/hrb/reproduction。两者有意分开。
