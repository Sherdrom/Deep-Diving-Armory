# G3 首批采集端

本目录只负责 `g3-first-001` 的采集与离线演练。默认入口只能生成草案。可用外部评审清单独立重建未来采集版本。没有自签、启动捷径、训练器、权重输出或游标接口。任何旧评估、观察、训练批准和合成件均不能作为本批原生授权。

## 无更新复建

在仓库 `research/guard-learning` 运行。使用本机已冻结历史源、同版参考程序集、.NET 和 Python 3.9 标准库。编译器只读取 PE 元数据。合成世界在 BCL 内执行，临时托管宿主只编译，无 apphost、无真实请求、无调度锁。不要把下节的未来命令加入演练。

```sh
set -euo pipefail
umask 077
B=$(mktemp -d /private/tmp/dda-g3-bcl.XXXXXXXX)
M=$(mktemp -d /private/tmp/dda-g3-freeze.XXXXXXXX)
python3 -I -B -S g3_host/check.py "$B"
python3 -I -B -S g3_host/issue.py "$M"
python3 -I -B -S g3_host/issue.py --inventory | cmp - "$M/kit/g3-program.json"
python3 -I -B -S "$M/kit/window.py" "$M" draft "$M/draft.json"
python3 -I -B -S g3_host/check_host.py "$M" "$B" > "$M/check.json"
python3 -I -B -S validation_g3/export_batch.py "$B" 8122346219f3d172660a4b13530c7e4f8a735dc19b90c0e09837ed0058bbd39a | shasum -a 256
```

`check.py` 导出 samples/a0、a1、b0、b1 和 extra 的原始七流、case.json、records.json。文件按相对路径钉在 bcl.json。前四组为 multi、stall_clue、radio、empty。records.json 只投影独立读者核票用的字段。check_host.py 在独立解释器用投影 journal 复核所有组，输出四主组 fullRecords。相同角色号跨局重复使用，按局和席分开。手制世界用单一模拟部署槽、每组新生命周期，通过游戏名测试四种抽数域。宿主另投影两进程各两份部署，并核两组第 0、1 局的文件名、作业和封口。不存在原生物理、进程存活、真实终局或训练资格。封口测试的模拟阶段只在内存中构造，绝不填入原始事件。外部合成导出中的终点是手写标签。

### 已复测标识

| 项目 | SHA-256 |
|---|---|
| intent_batch/contract.json | `1b44721aadfff27581a8af87360ff60f06be220e404f2b4b69a34ee8dbc698a1` |
| validation_g3/g3_reader.py | `36fe71532d06ba643c5bcf6edc8be46c37d9f1b8933bfbe134dd84cf71aa9963` |
| 程序清单 | `a444e36e7612d97b0a2e0d36b0425aa9e00bd701212584a3617b0e4678787d98` |
| 离线草案 | `d81e088bc8046941ae0f7b9a356978e1e6f57e4749a87822a0b953a97ab014ba` |
| 离线 collector | `c3c73d941beb0917abc1bf1a904f45c1189d5bb550079bc89270d3b7b8eb42d2` |
| G3 DDA 双编 | `1aaf19e383c75bffb9928cc9968f38f9f193c90ac88df325bf7609591dbac327` |
| image.json | `324485cff91630fc3b87e914401eb4937809832911bbfe2c67d06b3309b35682` |
| modules.json 编译报告 | `dfef06aa20724939ec7d11a5bbdc60f87ad825e2e57c259369eb663007e3dcca` |
| 53 项 PE 字段 | `1b228e09725a9c9582487c3db8bc7ee2ddab55a455bfad09da7003e76840af4a` |
| 14 项重新绑定后的完整清场表 | `ee109dd06f5bc29c5cd72693937d812a7de98a7c781314525c7fd42f7bce6b97` |
| BCLcheck 临时托管宿主 | `170140559e14733f2e74294d1a51421677d61940be0cf90e29210690b5aa0415` |
| 四主组合成导出 | `53a1a6e2110557927b72ff5ad98fa0e0615cba7fcf389b72ab9f37d05e5c9054` |

离线检查结果含 wall time、轮询数等可变字段。固定输入重建后排除 timing 和 monitor，其他结果相同。程序清单不含本说明。生成时和编译完成后均严格复核冻结来源与投影。G3 DDA MVID 为 `3592d794-e37e-40e9-be50-c713e609bf8d`。未来带外审清单的草案、作业、临时根、宿主和读者清单须重新独立核准，不沿用演练摘要。

## 动作与核验

- `project.py` 钉原 G1、G2 和宿主源，仅在冻结 `IntentRound.Plan` 前向后、选目标前替换首大选择。仍用原可见量、掩码、历史、原分数和地点顺序。控制器按实际目标选图向量。每个 Mind 一个 `G3Policy`，局、席、角色不变，同一任务及执行号首次满足 cue 才可抽一次。保持不经 Rank/Evaluate，不续期。新目标和空集经唯一 GraphBinding、原 Rank/Evaluate 和反馈链。原 Intent 以 resume，空间、G1、G2 四头均主动，第 348 批第 219 步原件只加载，父抽数恒零。无 recall 和 authority。
- `Behavior.cs` 对 open、cue 使用按合法组大小校正的 softmax、独立 SHA-256 抽数和严格大于的累计比较。每局每席从 1 开始，抽中保持也记一次。其余决定为首大单点分布或空集。非空全禁且无保持拒绝。只有 proposal.data 增加 g3。单局原流不改行序、不回填决定。
- `Vectors.cs` 只编入 BCL，以同一 Select 核公共 16 例，包括非空全禁。最大误差 2.22e-16。36 组原流 152 决定，open 16、cue 8、forced 52、greedy 72、empty 4。24 次合成抽样中 15 次异于首大。a0 的 graph 第 3 行选原序索引 2、目标 40，第 5–8 行依次为绑定、提交、返回、Seek。extra/a0_stall_clue 第 89–92 行抽到保持，无新排名。b1 的真空域第 3–7 行经 index=-1、target=0 返回 null，无新任务。51 次排名、47 项闭合，journal 的反馈计数为 0，不将未见反馈算为覆盖。计数用于复测合成接线，绝不据此选局。
- 平铺四件原读者和 `validation_g3/g3_reader.py`，核导入路径及实际字节。采用 `review_game(*,tag,game,mode,actors,graph,modules,joint,intent,point,runtime,events,records,g1,g2)`，actors 只含 h0、h1，records 为 list。journal 不调用旧六列抽样，独立重算从真实 proposal、rank_bind、choice、commit/keep/empty 与后继核实际采纳。原空间头仍独立复算合法域、分数和旧下标。保留监护核验期间压力与 PID 复查。合成负例包含旧版、错槽、mask/分布、错抽、改标签、错误程序、joint 截断、封口换序、失效审核和超时。
- 只限相同 27255 Wreck，验证 W107 第一个声明、模板、艇摘要与出生点。未部署 27262。每个任务键为 `res-{8位nonce}-ig31b44721aadff-{lane}-{ordinal}-L`。顺序为 a0、a1、b0、b1，标签由宿主路径与 ordinal 核回游戏名，不能由 proposal 自报。各槽内串行，槽间错峰至少 4 秒，第一局通过签收与清场才可继续。每局 1/60、首次原裁判终点或 5400 帧。沿用 177 秒加载、180 秒单局父审、600 秒整窗及更紧的监护、内存、禁网禁派生和退出限制。首错联停，无重试。

## 后续获准时的独立调用规范

**以下均未执行。当前停止于离线预检。** 需要用户新指示和独立评审。程序审阅、采集批准、训练批准分属不同环节。

1. 评审独立核 `issue.py --inventory` 的完整输出，外部定值 program 为该文件字节 SHA-256。经审核放在工程树外的单链接常规文件严格含 8 个字段。schema 为 `patrol-g3-kit-review/1`，batch 为 `g3-first-001`，run 为 `ig31b44721aadff`，contract、program、reader、graphModel、modulesModel 分别为契约、程序清单、终版读者、冻结 G1 与 G2 的完整摘要。按 UTF-8 排序紧凑 JSON 和一个 LF 编码，另从独立评审取得其文件摘要。此清单只能指定程序；默认离线 kit 的 kitReview 为空，prepare、签收和运行授权均拒绝。G1 为 `2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688`，G2 为 `4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd`。
2. 下一次明确获准准备后，另用全新私有根。先核程序和草案，再核实际部署；不得从本轮演练工作区派发。

```sh
M=$(mktemp -d /private/tmp/dda-g3-reviewed.XXXXXXXX)
python3 -I -B -S g3_host/issue.py "$M" --capture-review "${REVIEW_JSON:?}" "${REVIEW_SHA256:?}"
python3 -I -B -S "$M/kit/window.py" "$M" draft "$M/draft.json"
# 暂停，由评审独立核阅带 kitReview 的新草案并给出 DRAFT
R=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
T="$R/ig31b44721aadff"
python3 -I -B -S "$M/kit/window.py" "$M" prepare "$R" "$M/draft.json" "${DRAFT:?}"
shasum -a 256 "$T/pending/request.json" "$T/pending/observation.json"
python3 -I -B -S "$M/kit/window.py" "$M" inspect "$T" "${REQUEST:?}"
```

3. 评审独立重建并核准实际部署。pending 下 request.json 的 schema 为 `patrol-g3-release/1`，eval.json 为 `patrol-g3-draft/1`，另有 `g3-contract.json` 和 `g3-program.json`。eval.study.kitReview 绑定外审摘要。eval.collector 为 observation.api.trial.sources 规范编码的 SHA-256，另核 observation.managed 与 readers 对应 projected 和 source 逐文件字节、真实 PE 和 request.files。从不接受自报 trainable。

4. 全新采集批准仅由评审安装于 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-approvals/ig31b44721aadff.json`，0600、本用户、单链接。排序紧凑 UTF-8 JSON 加 LF。schema 为 `patrol-g3-approval/1`，request 为外部核准请求 SHA，observation、evaluation 来自 request，run、study、collector、allow、seeds、lanes 来自 eval；engineStarts=2，games=4，delay=4，retries=0，training=false，holdout=false，updates=0，expires 为 Unix 整数秒。独立审批摘要另传。父进程在全局互斥内核撤销、原部署、发布谱系和批准新鲜性。外部 `patrol-g3-claims/ig31b44721aadff.json`、本地 `ig3-claim.json` 及 `spent.json` 防重；消费 schema 为 `patrol-g3-consumption/1`。任一拒收保全前缀和回收证据，不接续本批。

```sh
# 仅限实际批准之后的唯一采集
python3 -I -B -S "$T/pending/source/run.py" "${REQUEST:?}" "${APPROVAL:?}"
python3 -I -B -S "$M/kit/window.py" "$M" verify "$T" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$M/kit/window.py" "$M" pack "$T" "$REQUEST" "$APPROVAL" "$M/patrol-g3-ig31b44721aadff.zip"
```

5. 仅完整四局可获得 `patrol-g3-audit/1`、`G3_CAPTURE_ONLY` 收据。ZIP 的 evidence/run/output/{a,b}/capture 内 events、runtime 各两局原序拼接，各局分别有 graph、modules、joint、intent、spatial、reach 加 0/1 后缀的 JSONL。原始 wire 不重新编码。单局审核在 receipt.arms[lane].rounds[i].intent.review.behavior。已封包需独立核 ZIP、verify.py、外部双摘要和清单后在 evidence 运行 `shasum -a 256 -c SHA256SUMS` 与 `sh verify.sh | cmp - receipt.json`，各次解包全量重判。后续只由评审侧 native_review 以独立清单和核准 ZIP 提取 batch.json；本端不签发训练权，不向训练器直接交裸数据。全批无采样不得更新。
