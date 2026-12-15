# G3 首批采集端

本目录只负责 `g3-first-100-001` 的采集与离线演练。默认入口只能生成草案。可用外部评审清单独立重建未来采集版本。没有自签、启动捷径、训练器、权重输出或游标接口。任何旧评估、观察、训练批准和合成件均不能作为本批原生授权。

## 无更新复建

在仓库 `research/guard-learning` 运行。使用本机已冻结历史源、同版参考程序集、.NET 和 Python 3.9 标准库。编译器只读取 PE 元数据。合成世界在 BCL 内执行，临时托管宿主只编译，独立编译 apphost 并核摘要，无原生启动、无真实请求、无调度锁。不要把下节的未来命令加入演练。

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
python3 -I -B -S validation_g3/export_batch.py "$B" 57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff | shasum -a 256
```

每次从空目录开始，构建日志请重定向到构建根之外。check.py 输出 samples/{a0…a24,b0…b24,c0…c24,d0…d24} 和 extra 下 32 组，每组包含七流、case.json 和 records.json。每槽按局序号模 4 轮换 multi、stall_clue、radio、empty，独立计数，d24 为 multi。bcl.json 绑定 1189 个文件。records.json 只列核票字段，check_host.py 用实际 journal 重建全部决定并在 check.json 留 100 个主组的 fullRecords。导出端人工终点依次为 600、1200、1800、2400 帧，偶数序号胜。手写组无真实物理、进程存活、裁判或训练资格。

check_host.py 同时调用 checks.py，以单独手写前缀验证 25 次 ACK、150 份旁表、0/9/10/24 顺序、截断与回写、四槽资源重放、排队和持锁上限，以及 ZIP 逐块回读。前缀夹具替代了物理与清场实测，结果显式为 worldProof=false。不得拿它代签。测试未运行任何原生入口。

### 已复测标识

| 项目 | SHA-256 |
|---|---|
| intent_batch/contract.json | `90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a` |
| validation_g3/g3_reader.py | `d1edcc32726bd75371950082d48a9d8ec2de20d2b68adb6a93d74027197a3a30` |
| 程序清单 | `137e7c54d09a35bc3c0d023dd05c96e518eb22034fdf0e4b3983f061fd49742c` |
| 离线草案 | `ada7d56638adadaa6569082c800b7121dddb98005a147c5a91dba85520600fe7` |
| 离线 collector | `d7a81c29d3703275b6dcd88d9336d92bddc8d1ed5c52131130cccc6f5ea25d5a` |
| G3 DDA 双编 | `632df93f94e076921b6e892b63ded3ee1f2126f395ce3f762b79a323f0b5526b` |
| image.json | `fb605473d289e8976d5416a769de697754da9ed616e932424f547bcc94bc6fe6` |
| modules.json 编译报告 | `a9f4a9b4290240e267c9a2f272de88d99c89f077863f789b203533a6ca2e7b10` |
| 53 项 PE 字段 | `258b2474ed1ec3ffd411ca59f24330c8ef23c6147696ef19dbf0f80b25906f7e` |
| 清场表 coverage.json | `6f06ac22585161b4244b46532b4c68c3c61c1dd358f5058077f2e82f0d2521bc` |
| BCLcheck 临时托管宿主 | `7f18ef13131ef0ee489096bb1ed8bd518d6aba16ebaf45eabdd75e4c02d808c5` |
| 100 主组合成导出 | `df9d2257d44d75ab6f3b6649f9c8f0a38da04a415c7a19eaa1962544c246c24e` |
| x86_64 独立监护程序 | `985ae78f8dd6422fc79dc735163c8d8ba0cf67d64bbdda1ee16b0e3a767a0dc3` |
| 本次 check.json | `fa5d18c3c46c26a81fca03f542d4b5b72f12b227a6811c8c40000db2b4c9395e` |

离线检查含 timing 和 monitor 等机器相关字段，应按语义核对。程序清单不含本说明。生成时和编译完成后均严格复核冻结来源与投影。G3 DDA MVID 为 `02466151-5abf-471a-86b1-cd3a44e777f1`。未来带外审清单的草案、作业、临时根、宿主和读者清单须重新独立核准，不沿用演练摘要。

## 动作与核验

- `project.py` 钉原 G1、G2 和宿主源，仅在冻结 `IntentRound.Plan` 前向后、选目标前替换首大选择。仍用原可见量、掩码、历史、原分数和地点顺序。控制器按实际目标选图向量。每个 Mind 一个 `G3Policy`，局、席、角色不变，同一任务及执行号首次满足 cue 才可抽一次。保持不经 Rank/Evaluate，不续期。新目标和空集经唯一 GraphBinding、原 Rank/Evaluate 和反馈链。原 Intent 以 resume，空间、G1、G2 四头均主动，第 348 批第 219 步原件只加载，父抽数恒零。无 recall 和 authority。
- `Behavior.cs` 对 open、cue 使用按合法组大小校正的 softmax、独立 SHA-256 抽数和严格大于的累计比较。每局每席从 1 开始，抽中保持也记一次。其余决定为首大单点分布或空集。非空全禁且无保持拒绝。只有 proposal.data 增加 g3。单局原流不改行序、不回填决定。
- `Vectors.cs` 只编入 BCL，以同一 Select 核公共 16 例，包括非空全禁。最大误差 2.22e-16。132 组原流 843 决定，open 93、cue 26、forced 190、greedy 507、empty 27。119 次合成抽样中 75 次异于首大，7 次抽中保持。a0 的 graph 第 3 行选原序索引 2、目标 40，第 5–8 行依次为绑定、提交、返回、Seek。extra/a0_stall_clue 第 89–92 行抽到保持，无新排名。a3 的真空域第 3–7 行经 index=-1、target=0 返回 null，无新任务。209 次排名、182 项闭合，journal 的反馈计数为 0，不将未见反馈算为覆盖。计数用于复测合成接线，绝不据此选局。
- 平铺四件原读者和 `validation_g3/g3_reader.py`，核导入路径及实际字节。采用 `review_game(*,tag,game,mode,actors,graph,modules,joint,intent,point,runtime,events,records,g1,g2)`，actors 只含 h0、h1，records 为 list。journal 不调用旧六列抽样，独立重算从真实 proposal、rank_bind、choice、commit/keep/empty 与后继核实际采纳。原空间头仍独立复算合法域、分数和旧下标。保留监护核验期间压力与 PID 复查。合成负例包含旧版、错槽、mask/分布、错抽、改标签、错误程序、joint 截断、封口换序、失效审核和超时。
- 只限相同 27255 Wreck，验证 W107 第一个声明、模板、艇摘要与出生点。未部署 27262。每个任务键为 `res-{8位nonce}-ig390c14dab3f56-{lane}-{ordinal}-L`。按 a、b、c、d 分组，各槽内按 0 至 24 数字序，无前导零。模型抽数键为 `dda-g3-first/1|{tag}|{seat}|{draw}`，父模型票据中不消耗任何号。按宿主路径与 ordinal 核回局键，不由 proposal 自报。每局 1/60、首次原裁判终点或 5400 帧。每局确认清场、回执及截止后才可继续，首错联停，不重试。

## 时限、资源与审计

- mode=quad，groups 为单波紧凑数组 [["a","b","c","d"]]，cap=25，波目录 wave-a-b-c-d。每相邻两进程至少间隔 4 秒，用 peer1、peer2、peer3 各自记录前一 PID 身份和保护复检。单进程 1.5 GiB、原 AB 与 CD 各 2.5 GiB、合计 4 GiB，另核 wait4 峰值。物理内存和盘余量下限各 12 GiB，堆上限 512 MiB，相对首局增长上限 64 MiB。压力沿用原 macOS 规则。单槽监护样本至多 43432，四槽 173728。禁网、禁派生、身份、撤销、退出握手、原路径复查不变。
- 每局加载 177 秒，结合每局推进上限 555 秒。watch 为 5365 秒，supervise 和外置监护程序的 hard 边界为启动后 5390 秒，另受更严的进程截止和回收余量约束。每槽及整波含回收 5400 秒，原生窗口含前置 6000 秒。每个 release{i}.json 均核 begin ≤ acquired ≤ reviewed ≤ sent，含排队的 sent−begin 严格小于 420 秒，持锁的 reviewed−acquired 严格小于 180 秒，Resident 的 ACK 小于 421 秒。单局父审串行，等待期间独立监护。手测 400 秒排队加 1 秒持锁可过，420 秒总等待或 180 秒持锁失败。
- 四个 PID 退出并回收后才统一执行父端末审，wave 的 end 与 window.end 均截至回收、封账，window.reviewed−end 另限 5400 秒。调用端须给 run 留足两段时间和进出开销，外置批准须覆盖末审。该父进程只复用同一局、同一套已验证程序和同一完整输入摘要下成功的前向结果，重新核对原始字节及清场和资源。出错不写成功收据。无需为了末审一直持有单局审查锁。
- scale.py 只投影已核来源。streaming.py 按 round_end、positions、封口及数值索引分段，复验历史源与镜像前缀，尾段只读 4 行并验 EOF。各槽原文件不按字典序重排，不一次反序列化 25 局。pack.py 在冷解释器对原树独立全读一次，限 5400 秒。ZIP64 逐块写入，回读全部成员的摘要并核目录不变后才发布。不得将打包耗时算入推进。评审另解包全量重算，跨包无缓存。独立解包应另预留至少 5400 秒，按实测留余量。
- 单核 40 次合成测试的 34/39 节点前向分别约 15.79/17.63 毫秒，不含读盘、其他头或排队。原生负载的截止余量、总盘耗、实际内存和成功率均未实测。

## 后续获准时的独立调用规范

**以下均未执行。当前停止于离线预检。** 仅独立评审可按用户授权签发并启动。程序审阅、采集批准、训练批准分属不同环节。

1. 评审独立核 `issue.py --inventory` 的完整输出，外部定值 program 为该文件字节 SHA-256。经审核放在工程树外的单链接常规文件严格含 8 个字段。schema 为 `patrol-g3-kit-review/1`，batch 为 `g3-first-100-001`，run 为 `ig390c14dab3f56`，contract、program、reader、graphModel、modulesModel 分别为契约、程序清单、终版读者、冻结 G1 与 G2 的完整摘要。按 UTF-8 排序紧凑 JSON 和一个 LF 编码，另从独立评审取得其文件摘要。此清单只能指定程序；默认离线 kit 的 kitReview 为空，prepare、签收和运行授权均拒绝。G1 为 `2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688`，G2 为 `4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd`。
2. 下一次明确获准准备后，另用全新私有根。先核程序和草案，再核实际部署；不得从本轮演练工作区派发。

```sh
M=$(mktemp -d /private/tmp/dda-g3-reviewed.XXXXXXXX)
python3 -I -B -S g3_host/issue.py "$M" --capture-review "${REVIEW_JSON:?}" "${REVIEW_SHA256:?}"
python3 -I -B -S "$M/kit/window.py" "$M" draft "$M/draft.json"
# 暂停，由评审独立核阅带 kitReview 的新草案并给出 DRAFT
R=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
T="$R/ig390c14dab3f56"
python3 -I -B -S "$M/kit/window.py" "$M" prepare "$R" "$M/draft.json" "${DRAFT:?}"
shasum -a 256 "$T/pending/request.json" "$T/pending/observation.json"
python3 -I -B -S "$M/kit/window.py" "$M" inspect "$T" "${REQUEST:?}"
```

3. 评审独立重建并核准实际部署。pending 下 request.json 的 schema 为 `patrol-g3-release/1`，eval.json 为 `patrol-g3-draft/1`，另有 `g3-contract.json` 和 `g3-program.json`。eval.study.kitReview 绑定外审摘要。eval.collector 为 observation.api.trial.sources 规范编码的 SHA-256，另核 observation.managed 与 readers 对应 projected 和 source 逐文件字节、真实 PE 和 request.files。从不接受自报 trainable。

4. 全新采集批准仅由评审安装于 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-approvals/ig390c14dab3f56.json`，0600、本用户、单链接。排序紧凑 UTF-8 JSON 加 LF。schema 为 `patrol-g3-approval/1`，request 为外部核准请求 SHA，observation、evaluation 来自 request，run、study、collector、allow、seeds、lanes 来自 eval；engineStarts=4，games=100，delay=4，retries=0，training=false，holdout=false，updates=0，expires 为 Unix 整数秒。独立审批摘要另传。父进程在全局互斥内核撤销、原部署、发布谱系和批准新鲜性。外部 `patrol-g3-claims/ig390c14dab3f56.json`、本地 `ig3-claim.json` 及 `spent.json` 防重；消费 schema 为 `patrol-g3-consumption/1`。任一拒收保全前缀和回收证据，不接续本批。

```sh
# 仅限实际批准之后的唯一采集
python3 -I -B -S "$T/pending/source/run.py" "${REQUEST:?}" "${APPROVAL:?}"
python3 -I -B -S "$M/kit/window.py" "$M" pack "$T" "$REQUEST" "$APPROVAL" "$M/patrol-g3-ig390c14dab3f56.zip"
```

5. 仅完整 100 局可获得 `patrol-g3-audit/1`、`G3_CAPTURE_ONLY` 收据。ZIP 的 evidence/run/output/{a,b,c,d}/capture 内 events、runtime 各 25 局原序拼接，各局分别有 graph、modules、joint、intent、spatial、reach 加 0 到 24 的十进制后缀的 JSONL。原始 wire 不重新编码。单局审核在 receipt.arms[lane].rounds[i].intent.review.behavior。已封包需独立核 ZIP、verify.py、外部双摘要和清单后在 evidence 运行 `shasum -a 256 -c SHA256SUMS` 与 `sh verify.sh | cmp - receipt.json`，各次解包全量重判。后续只由评审侧 native_review 以独立清单和核准 ZIP 提取 batch.json；本端不签发训练权，不向训练器直接交裸数据。全批无采样不得更新。
