# 常驻训练调度器

一个前台 Python 进程持续管理一个已审的有限计划。每一批完成后自动复核、归档、派下一批，不需要在两批间发送聊天消息。默认没有计划、许可、后台服务或开机项。运行目录和证据留在仓库外。

[连续 100 局原生训练验证](SUSTAINED.md)记录第 299–348 批全部签收、实局清场及复核入口。当前接续点为第 219 步，下一批 349、下一抽号 12441。更早的[连续 24 局](CONTINUOUS.md)和[首次百局测试](RESULT.md)保留各自的锚点、隔离和续段记录。

## 当前能运行什么

| 入口 | 每批进程和局数 | 能力 |
|---|---|---|
| `run` | 双槽并行，每个进程 1 局 | 27255 开发场景的 L 模型。复用原 129、132、134、135 的原生采集、一次整批更新和验证入口 |
| `plan --resident` 后 `run` | 双槽并行，每个进程 2 局 | 每波连续训练两个双局批次，局间载入新权重。两进程退出，独立解包复核后发布整波 |
| `replay` | 不启动引擎 | 按长期库第 139 批到第 142 批验证连续接续。只在临时目录暂存并核对执行器，不调用其执行命令 |
| `resident-check` | 不启动引擎 | 从已封存的 bench2 重新核对 N 基线的 12 个进程、24 局和 3 个并行波次。无模型、无抽号、无更新 |

**调度器常驻与引擎常驻分开管理。** `pool.py` 引用引擎自己的 `schedule`，按进程槽、局序号、PID 和唯一局键接收回执。两进程的结果按固定槽序汇合，允许先完成第二槽。相同 PID 的第二局须有第一局的放行，整波回收后才可交付。引擎的原验证器仍负责判定清场、释放、资源与身份。当前 N 常驻接口明确禁止训练。

**[独立 L 常驻验证](../hotcheck/README.md)** 的一次性验证分支使用单独的抽号空间。正式计划从已签收父检查点原样载入权重、动量和下一抽号，沿用 132-V 双局回报和固定槽位步距。引擎只采集，更新发生在宿主。原生进程内的 `training=false` 和零更新由引擎回执报告，正式更新看每波外部收据的 `officialUpdates`。

### 有限常驻计划

`--batches` 始终按双局批次计。50 批给出 25 波、100 局和最多 50 次更新。如果批数为奇数，最后一波两个进程各跑一局。初次可以从第 142 批接入，以后从已发布的父版和它的摘要接续。以下命令只写草案。

```sh
d=$(mktemp -d /private/tmp/dda-series.XXXXXXXX)
python3 -I -B -S research/guard-learning/scheduler/dispatch.py plan "$PARENT_NAME" "$PARENT_SHA" \
  --resident --batches 50 --seconds 7200 --out "$d/plan.json"
```

- 外层控制器按波处理暂停与停止，内层控制器在两槽同一局序号都签收后更新一次。第一批更新生成的状态必须在第二局绑定前交给两槽。两进程最多各跑两局，完全回收后才启动下一波。
- 每批在 `scheduler-claims/` 先按父状态独占登记，并检查原六个防重标记。批内缺少信号、抽号错位、复核不合、授权撤销或引擎异常会阻止发布整波，保留已用号与失败现场。不得因尚未发布就把已执行的第一批重新训练。
- 每波只发布一个 `resident-wave-*.zip`。同一文件在运行目录下另有硬链接。解包后进入 `evidence/`，用 `shasum -a 256 -c SHA256SUMS` 及启用 pipefail 后的 `sh verify.sh | cmp - receipt.json` 离线复核。每批的输入、检查点和统计位于 `run/hot/<内层计划摘要>/batch-0000{1,2}/`。外层 `state.json` 的 `history` 按波计，`status` 按双局批次和已签收局数计。

### 未发布波次的隔离

`quarantine.py <运行ID>` 只读核验整波未发布的失败现场。除下述明确的同伴联停情形，每批两槽都须到首终局。要求同一 PID 有回收证据、无网络或子进程、私有运行树已清除。末批没有更新或子版。逐槽重算抽号，短槽未用号一并退役。任一条件不明时保留全局占用，不推算游标。

首批失败时不得已有放行或第二局。若第一批已经更新、第二批有一槽未放行，则额外校验首批消费、更新记录、临时子版和两槽的换版权重绑定。记录 `provisional.discarded` 并保留原锁。整波四局均不计入已发布训练，只在波前检查点上推进游标。不得将废弃子版作为下一次的训练父版。

若首批有一槽在同伴终局清场失败时被联停，只有同伴真实消费更长、已确定整批退役边界，且被取消槽的完整日志前缀、请求、选项与两个旁表逐一匹配、没有未完成的选择请求时，可按同伴已证的边界退役。取消槽的终局保留为空，计入开局预算。不能用它估计终局、训练或延长抽号范围。

第二批若一槽清场的两次检查均仅剩一个协程、另一槽被联停且最后一次动作已经闭合，先核第一批封存前缀、放行、两次绑定和两局的独立序号。核实两进程已回收，第二批无更新、无放行，逐条比对请求、候选、排名、选择和动作。只对已核源码摘要允许该路径。同步调用先按双席共用计数取号，再追加提案，返回后才增加计数。联停可发生在取号到追加之间，故中断槽另保留一个潜在号码。在两槽所需长度的较大值处整对对齐。额外位置仅记入退役，不作实际抽样。

第 260–261 批的 72 项实证和 6 个退役位置覆盖 [7471,7549)。7548 是最后可能已取而未写的号码。两次核算一致，临时第 134 步废弃，继续使用第 133 步权重和动量。可从 `resident-abort-0261-2d4891e156208aaa.zip` 重建拒收和两局边界，或用 [独立读者](../validation_abort/README.md) 复查其中 `evidence/run`。

评审确认上述报告、原始证据、进程退出和总开局数后，才可显式以 `--retire <负报告SHA256>` 封存故障并移动属于该失败窗口的占用凭据。此操作保留原失败判定和防重标记，单独发布 `resident-retired-*.json` 与证据包，仅游标推进。负报告只表示拒收，不能作训练或评估证据。用 `quarantine.py <证据ZIP> --check-archive <ZIP的SHA256>` 可禁启动复核。后续另立受限计划，沿用原权重和动量，扣除已经开过的局数。完整签收和故障两类局数分别报告。

## 禁启动验收

从仓库根运行。前两项只用临时夹具，后两项另需本机已核对的历史归档。只使用受信原包，原 134 复核会执行原包内的只读脚本。

```sh
set -eo pipefail
s=research/guard-learning/scheduler
lib="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
python3 -I -B -S "$s/test_scheduler.py"
python3 -I -B -S "$s/test_cold.py"
python3 -I -B -S "$s/test_series.py"
python3 -I -B -S research/guard-learning/hotcheck/test_review.py
python3 -I -B -S research/guard-learning/hotcheck/test_learner.py
python3 -I -B -S "$s/dispatch.py" replay
z="$lib/dda-resident-s1fbhzA2.zip"
echo "0321287a524b0df25a3ea44223e6bd4d42e2523ecdfa83a819cd7255f75945c7  $z" | shasum -a 256 -c -
d=$(mktemp -d /private/tmp/dda-check.XXXXXXXX)
unzip -q "$z" -d "$d"
python3 -I -B -S "$s/dispatch.py" resident-check "$d/evidence/bench2"
```

回放应显示 `READ_ONLY_REPLAY`、6 局、91 抽、35 退役、`verifiedPriorUpdates=3`、`updates=0`，终点 step 23、cursor 793。回放时间只代表核查开销。常驻复核应为 `CHECKED_N_ONLY`，训练资格 0。

## 准备和独立评审

`plan` 只生成未批准草案。示例使用已确认的第 142 批，示例预算仅用于说明。后续请换用最新的已签收完批文件名和独立取得的摘要。只允许连续后继。

```sh
s=research/guard-learning/scheduler
d=$(mktemp -d /private/tmp/dda-plan.XXXXXXXX)
python3 -I -B -S "$s/dispatch.py" plan finished-142V-yPgQgaF6.json \
  b0cbc7f205d8dcb83755b26014a5461291db3ae49bf0be4c694a50da0dcab301 \
  --batches 3 --seconds 1800 --out "$d/plan.json"
```

评审在用户已放行训练的范围内核定父模型、检查点、起始游标、实现摘要、最大批数、总时限、最多对局和更新数。计划不允许重试、晋级或部署。计划文件的 SHA-256 是运行 ID。批准只覆盖该计划和一条连续谱系。每次签发具体窗口前重建真实父链、完整复核三包、检查候选占用，使用原有 `limit=1` 的窗口和独占登记。未产生的权重无法预签。

评审方单独在长期库 `scheduler-approvals/<运行ID>.json` 写入四字段 JSON，文件内容按 Python `json.dumps(sort_keys=True, separators=(',', ':'), allow_nan=False)` 编码，末尾一个 LF。

| 字段 | 值 |
|---|---|
| schema | `bounded-pair-approval/1` |
| plan | 64 位运行 ID |
| scope | `collect-and-update-only` |
| expires | 整数 Unix UTC 到期秒 |

执行方从独立评审获取批准文件的 SHA-256。工具不创建该批准。文件和摘要用于本机受信工作流的范围绑定，不提供同账户恶意写入防护。缺件、撤销、过期、改代码或改计划均不能启动下一批。保留原有系统权限与资源限制。

## 运行、查看与停止

确认新授权后，从项目根设置 `PLAN` 为计划文件路径、`ID` 为运行 ID、`GRANT` 为独立批准摘要。下列各命令分别执行。运行前台进程需保持会话存活。查看和控制可在另一终端执行。

```sh
s=research/guard-learning/scheduler
python3 -I -B -S "$s/dispatch.py" run "$PLAN" "$ID" "$GRANT"
python3 -I -B -S "$s/dispatch.py" status "$ID"
python3 -I -B -S "$s/dispatch.py" pause "$ID"
python3 -I -B -S "$s/dispatch.py" resume "$ID"
python3 -I -B -S "$s/dispatch.py" stop "$ID"
```

- 暂停在安全批次边界生效，进程驻留，时间预算继续计时。恢复时重新提案。若前台进程已退出，用完全相同的 `run` 命令恢复。
- `stop` 不可撤销。也可由评审在批准目录放置同名 `<运行ID>.revoked`。限时约束新的派发，已启动的原生窗口按原超时和资源保护规则收尾。预检后再次检查批准、撤销、停止和预算，撤销时不启动引擎。优先使用控制命令，避免直接杀进程。
- 全局文件锁和独占占用记录防止两个计划争用同一机器。每批开始之前持久化意图。已封存的 `SEALED` 重入仅进行验收和幂等归档。若只有 `RUNNING` 而缺少封存，重入转为 `UNCERTAIN`。首错进入 `FAILED`。保留当批目录、已有登记、已写的防重标记和未解决的全局占用。需独立核对进程、锁及输出后处置，禁止自动清锁补局或重跑更新。冷启动入口的 `SKIPPED` 保留实际游标并结束本计划。
- 在长期库 `scheduler/<运行ID>/` 查看 `state.json`，各批子目录保留精确窗口、输出路径和分阶段时钟。只在验证通过后依次发布采集包、证明包、可用的更新包，最后发布 `finished-*.json`。目标同名字节不一致就停止。私有执行临时目录只在确认退出、归档内容和原签收一致后清除对应大目录。
- `acceptedPerHour` 和 `validPerHour` 以首批开始复核父版至末批签收为窗，含批间等待。`gapSeconds` 记录上批签收到下批提案准备完成。具体原生阶段使用各批 `clock.json`。单独记录新多选、有效决定、抽数和退役号。固定开发场景的任务结果不能用于独立胜率验收。

### 在另一槽绑定首局前取消

若一槽已到终局，另一槽在冷启动阶段被联停，`quarantine.py` 仅在第二槽恰有一条完整 `boot`、从未进入布置、除它以外没有任何采集旁表、就绪文件、签收或决策时接受这一种空前缀。必须逐项核对启动身份、二进制摘要、进程回收、未改原文件、另一槽的会合超时首错、时间顺序与未更新证明。缺失、截断和猜测的空前缀都不能使用。双槽预留数仍为 2，空前缀没有实局或抽数，较长槽独自确定退役边界。仅保留原权重及动量，人工核对负收据摘要后才可从新游标另立计划。

第 221 批是该边界的实证。进程 A 到 5400 帧，B 的引擎有一条启动记录。A 在清场后等待配对超时，B 随后取消。两 PID 均已核销。0 签收、0 更新。A 消耗 5401 至 5459 间的 30 个奇数，B 的 30 个配对号全退役。原第 95 步不变，下一号 5461。详见长期库 `resident-abort-0221-fdd8950f2366b135.zip` 与 `resident-retired-0221-fdd8950f2366b135.json`。
