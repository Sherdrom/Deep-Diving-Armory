# G1 + G2 双槽开发窗口

范围仅为 `validation_graph/PLAN.md` 已见的 27255、27262。工程交付到离线编译和读者夹具，未生成正式请求、许可或消费记录。启动、签发、归档由独立评审执行。技术签收只证明数据可复核，反馈闭环是否实际出现仍需逐行核对。无训练、晋级、留出资格，不能把同开局视为随机数同流。

| 槽 | 首局 27255，deep_meet_on_the_battleground，71→40 | 次局 27262，deep_close_combat_4，114→142 |
|---|---|---|
| a | G2 全 shadow | G2 全 active |
| b | G2 全 active | G2 全 shadow |

唯一批名 `igm4acbf74c773d`，两进程错峰至少 4 秒，首局签收后才可续局。所有局都载入第 348 批第 219 步发布，保持父状态原字节。每局父选择器消耗为零。旧 Intent 以 resume 工作，旧空间和 G1 均 active。唯一回答 Evaluate 的是 G1 投影内的 GraphBinding，四个专项头顺序为 space、cooperation、state、interaction。无 GraphReceiver，无第二次抽样。用 `choice.source=graph`、原 rank_bind 与 `proposal.sample=null` 核回选择。保留同拍全图、N 建议、原先六列、掩码及实际执行证据。

## 工程文件和独立重建

在仓库的 `research/guard-learning` 运行。需要相同的本机只读安装、已冻结档案和 G2 BCL 夹具。夹具 ZIP 的 SHA-256 必须为 `05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968`。工具不生成或修改外置批准。

```sh
set -eu
umask 077
M=$(mktemp -d /private/tmp/dda-modules.XXXXXXXX)
python3 -I -B -S modules_host/issue.py "$M"
python3 -I -B -S "$M/kit/window.py" "$M" draft "$M/draft.json"
python3 -I -B -S modules_host/check.py "$M" /private/tmp/dda-g2-bcl.LPcphBAL/g2-bcl.zip > "$M/offline.json"
shasum -a 256 "$M/draft.json" "$M/modules.json" "$M/pe-measured.json"
```

- `issue.py` 校验 spatial_release 产物，生成私有 kit，复用原始归档的 resume 模型及来源，调用独立 G2 构建和 PEReader。两次 DDA 编译字节一致，检查真实 MVID、声明字段与 token，保留 39 个引擎字段与 14 个 DDA 字段。保留 587 项引擎列表与 4391 项归一化树的不同职责。实际 prepare 只允许归一化 Probe 和 DDA 两项。
- `host_patch.py` 钉住模型、G1 单响应投影、G2 构建与独立读者，重建会话、监护和签收路径。四件读者平铺于 `pending/source/`，导入前置路径并核文件身份。历史 `intent_control/` 键中的同名文件指本次 kit 投影。实际来源同时列在 `modules_host/` 键中。
- `GateHost.cs` 在原生 stage 后用全三人名册核 GraphBinding，委托按调用次序记录 G1、G2 和 joint。注册跨过 actionend、Stop、退订和 Detach。跨局要求槽已空、旧控制器解除、原 WeakReference、协程与清表门全部通过。
- `readback.py` 对接独立 `modules_reader.review_game`，仅传 `actors=[h0ID,h1ID]` 和列表 records。另按原始前缀核旧 Intent 的历史、隐状态、logits，重建原空间点的合法域、旧分数和 selected。按 seat、rankSeq、binding 等对接 G2，旧 applied 当且仅当最终下标非负且与旧下标相同。
- `check.py` 在独立临时目录投影、复现、编译无 apphost 的托管源并测 PE，在另一只读进程验手写 BCL 数据和篡改拒收、父审等候、缓存与截止。单测使用手写排名行偏移和测试外框，不伪造物理、授权或成功收据。临时目录退出销毁。
- `offline.json` 的 `manifest.api.trial.sources.control`、`manifest.managed`、`manifest.readers`、`helpers` 与 `metadata` 列来源、编译投影、读者、工具和 PE 摘要。离线字段中含运行时间和 BCL 专用根。正式 prepare 的会话键、Trust、Probe 入口及 observation、request 必须据实重核，不可使用离线摘要代签。

本次草案 SHA-256 为 `97f821e3cd61ff7e67f477c1e15d3e8a15a307db5e57af2d5176770e9172fe09`，collector 为 `e932b49ec541744e6d0c0c4763aeadb583b920a840d9390fbd301f0a9e3145dd`。DDA 为 `ea8815d6b6673ba737915736e39da1bff4a81a33ea3d70a031f3af02f8df6beb`，MVID 为 `b5ce203a-9b67-4087-b3b6-f7f9364d2780`。根表为 `d5e644475acdbb2a148001d9b9d1e7df63292751b5ae37f033a4e21abe152670`。若内容不符停止。

## 仅供评审的顺序

1. 核草案、上下游冻结和源清单。在完全独立的私有根执行 prepare 与 inspect。prepare 占调度互斥，须处于空闲窗口。REQUEST 使用新生成且独立核准的 request.json 摘要。

```sh
R=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
T="$R/igm4acbf74c773d"
DRAFT=97f821e3cd61ff7e67f477c1e15d3e8a15a307db5e57af2d5176770e9172fe09
python3 -I -B -S "$M/kit/window.py" "$M" prepare "$R" "$M/draft.json" "$DRAFT"
shasum -a 256 "$T/pending/request.json" "$T/pending/observation.json"
python3 -I -B -S "$M/kit/window.py" "$M" inspect "$T" "${REQUEST:?}"
```

2. 核 `pending/request.json` 的 schema 为 `patrol-modules-release/1`，模式 pair、cap=2、groups 仅 a/b。核实际 bin、tree、两个部署、外监护、模型、源码与身份。外置许可位于 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-modules-approvals/igm4acbf74c773d.json`。由独立评审持有，0600 常规单链接，规范排序紧凑 JSON 加 LF。字段为 schema=`patrol-modules-approval/1`、request=REQUEST、observation 和 evaluation 分别来自 request 的同名字段，run、study、collector、allow、seeds、lanes 原值来自 eval.json，engineStarts=2、games=4、delay=4、retries=0、training=false、holdout=false、updates=0、expires 为整数 Unix 秒。APPROVAL 来自独立签发方。旧批准无效，外部 claims、本地 igm-claim.json 和 spent.json 防重，撤销和失效联停。

3. 仅在实际批准后由评审调用一次。任何失败保全首错、原始前缀及独立回收，不重试或补局。以下命令只描述调用约定。

```sh
python3 -I -B -S "$T/pending/source/run.py" "${REQUEST:?}" "${APPROVAL:?}"
python3 -I -B -S "$M/kit/window.py" "$M" verify "$T" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$M/kit/window.py" "$M" pack "$T" "$REQUEST" "$APPROVAL" "$M/patrol-modules-igm4acbf74c773d.zip"
```

4. pack 仅打包完整成功的窗口，原目录和独立解包各全量重读，逐字节比收据。解包后先独立核对整包、verify.sh 中的外部双摘要及 verify.py 的来源，在 `evidence` 内只读执行以下命令。

```sh
set -o pipefail
shasum -a 256 -c SHA256SUMS
sh verify.sh | cmp - receipt.json
```

## 证据与时间

- 原件位于 `output/{a,b}/capture`，解包时前缀为 `evidence/run/`。两局共用 events.jsonl 与 runtime.jsonl，保留原 channel、data 和 wire 字符串。每局分别有 `reach{i}`、`intent{i}`、`spatial{i}`、`graph{i}`、`modules{i}`、`joint{i}` 的 JSONL。joint 逐行与所属回调的原始字节相同。严格按 life_endpoint → reach_seal → before_clear → drained → intent_seal → native_end 核时点及身份。intent_seal 含后五份旁表的行数、摘要和版本。
- 任务、proposal、rank_bind、choice、执行、回调、本人收件、下一观察分别保留。动作与位置另见 runtime 和 events 中 life_motion。决策行号以当前局切片为 1 起点，按 `result.json.decisions[i].evaluation.offset` 对应偏移还原至原文件。复读结果在 `arms[槽].rounds[i].intent`，双流审查在其中的 review。统计机会和真实后继时遵循 PLAN，零机会不能算通过分支。
- 单局按 107/113 首终点或 5400 帧。父审上限 180 秒，计入镜像和等待另一槽的串行核验，交接 ACK 有 1 秒传输余量。总窗 600 秒，仍受原加载 177 秒、监护 565 秒及退出余量等更紧限制。等候时监护线程继续验同一 PID、压力、RSS、撤销、派生和网络，发放前要求新鲜身份。每次独立只读复读最多 600 秒，不占引擎预算。
- `arms[槽].timings[i]` 单列 setup、mapLoad、advance、clear、trace、gate、parentAudit 等。parentAudit 为 release.sent 减 begin，gate 为 ack 减 round_end，二者重叠，不能相加。`native.window` 给整窗起止。仅原父进程内允许复用同一包、同一局、已成功的读者结果，每次重核程序与输入清单、双日志前缀、五份旁表、模式、角色、请求和参数。不同指纹拒绝，独立复读无缓存。
- Python 3.9.6，手写 12、34、39 节点图各 40 次，独立 G1 单次前向均值 7.45、16.50、18.56 毫秒。按 39 节点、690 次观察、每次两次前向折算约 25.61 秒，仅估前向开销。80 组 BCL 双流验证与变异检查约 5.12 秒。均非实局耗时或性能保证。首局真实清场、长局内存、双槽排队、闭环证据和解包收据须由获批窗口验证。
