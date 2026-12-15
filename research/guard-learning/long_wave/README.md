# 单波四局常驻试验

**后续实测。** [唯一八局的时间、回收与复核](../validation_throughput/RESULT.md)已归档。许可已消费，不复用目录、编号或请求。以下为签发前的工程记录，正式调度上限未变。

**工程交付时仅通过离线预检。** 只接受两个槽 a、b，各一次 Boot，依序各四局。场景均为已见 N8 27255，单命，双席 L，原始 90 秒判法。每对两局结算后由外部 Python 进程中的隔离 Dispatcher 更新一次，前三次换版，第四次更新后只核账和回收。原生进程内没有优化器。没有扩到每进程八局的开关。

## 来源和边界

- `wave.py pin` 对运行适配器与上游清单求规范摘要。清单固定 40 项原代码，另经原 bootstrap 核历史包、DDA、原始指纹和编译器。私有树里的原封文件和投影逐件列入请求。代码变动需新核，既有目录原样。
- 锚为第 348 批的 `resident-finished-0348-bacca8d8af84b586.json`，SHA-256 `d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0`。核回发布包、收据、授权身份和完整第 219 步检查点。正式游标 12441 只用于还原父态核摘要。唯一的初始副本变动是游标。每个新试验编号对应独立域 `long-wave/1/<tag>/110/<counter>`，起点在 [2^52, 2^53)，槽号按 b+2k+i 分配。每个新请求含空和强制均计，缓存和本人收件不耗号，短槽未用号退役。子版、动量、窗口和更新凭据只在 T/hot。正式游标、许可、调度锁及发布路径均不写。四次私有更新只用于本试验，不能用于留出、晋级或正式训练。
- `project_long.py` 用原 hotcheck 的托管投影、读者、Broker 和正式开局同步。将原两局取模改为绝对序号。每次清场各写独立的 pair 标记，绑定 PID、挑战和本局键。标记仅允许发出原始审计请求。原始前缀核验、双槽齐备、私有更新和重新核身份均成功后才允许 ACK。一次故障即停，无信号也停，不重启、不补局。原 120/125 秒清场等待、20 秒配对等待、24/25 秒放行、177 秒加载、565 秒监视、600 秒进程及波次、900 秒全窗等原有上限继续生效，更紧者优先。完整前缀复读随局数增长，后两局有超时风险，未放宽。
- 保留双槽至少 4 秒错峰、首槽存活复查、原 macOS 压力策略、单项和合计 RSS、磁盘、独立 HOME/TMP、沙箱禁网禁派生、无 peer、同伴联停、wait4、消失与指纹复核。额外禁子进程读取外置审批目录。6 类主对象和每局 11 组弱引用逐次累积，后轮对上轮全部组核前缀。保留首轮残留拒绝、全代 GC、相对首局堆增长、原生协程句柄与实体归属、脚本退订、定时器、事件及外部缓冲、旧回执和桥缓存等检查。

## 操作顺序

在仓库根使用 Python 3.9 或兼容版本。仅下面两条为日常离线预检。测试临时目录内复制已发布父参数，使用缺少引擎与有效宿主的测试树。完整入口只编译，实际执行的 C# 仅 BCL 夹具。不得将测试打印的随机请求用于实机。

```sh
D=research/guard-learning/long_wave
python3 -I -B -S "$D/wave.py" pin
python3 -I -B -S "$D/test_wave.py"
```

以下由评审在独立窗口操作。准备不会启动引擎。W 必须是新建的空目录，外层计划文件不能放在 W 内。TAG 使用 lw 加 12 位小写十六进制，已消费的编号不可复用。

```sh
set -eu
umask 077
D=research/guard-learning/long_wave
W=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
TAG=lw$(python3 -I -B -S -c 'import secrets; print(secrets.token_hex(6))')
T="$W/$TAG"
PLAN=$(python3 -I -B -S "$D/wave.py" draft "$TAG" "$W.study.json")
python3 -I -B -S "$D/wave.py" prepare "$W" "$W.study.json" "$PLAN"
# REQUEST 取自待审请求，经评审独立核回
python3 -I -B -S "$D/wave.py" inspect "$T" "$REQUEST"
```

inspect 从旧封存模板在独立空目录重建源投影和 8 份作业，核供审树、源文件登记、私有入口、父态、作业和原指纹。输出 request、study、root、fork、code、domain、entry、table、runner。供审 `pending/request.json` 的 SHA-256 为 REQUEST，study 为 PLAN。应独立复核上述身份、模板和资源窗口，再由评审安装唯一外置批准。不可用历史收据、试验草案或各槽的未授权 `permit.json` 代替。

专用目录 `/private/tmp/dda-long-wave-approvals`，本机所属用户、0700、无符号链接。批准文件为 `<TAG>.json`，0600、单硬链接。规范 JSON 为键排序、无多余空格、UTF-8、结尾单 LF。只接受下表字段。APPROVAL 为外部提供的整文件 SHA-256。无签发子命令。

| 字段 | 必须值 |
|---|---|
| schema | long-wave-approval/1 |
| run, request, study | TAG、REQUEST、PLAN |
| parent | ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393 |
| fork | 本次隔离检查点摘要 |
| engineStarts, cap, games, delay | 2、4、8、4 |
| retries, privateUpdates, officialUpdates | 0、4、0 |
| training | false |
| expires | UTC Unix 整数秒，须覆盖全程 |

审批目录下 `<TAG>.revoked` 或 T/revoked 立即撤销。启动前会核外置记录，排他写入外置 `<TAG>.spent.json` 和 T/claim.json，失败也不归还。只占本试验互斥，评审需独立安排机器空闲窗口。下面第一条是唯一原生入口，**只有另行批准后执行一次**。失败保留 T、两槽首错和所有到错前缀，由评审处置。不得重入。后面两条仅用于两槽全签收后只读复算和新建 ZIP。

```sh
python3 -I -B -S "$T/pending/source/run.py" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$D/verify.py" "$T" "$REQUEST" "$APPROVAL" > "$W.receipt.json"
python3 -I -B -S "$D/wave.py" pack "$T" "$REQUEST" "$APPROVAL" "$W.zip"
```

pack 排除游戏、编译件、私人日志和外置许可原件，重读解包副本后才排他发布。包中包含私有试验模型，仅限受控研究。核外部 ZIP 摘要后进入解包的 evidence 目录，使用 `set -o pipefail` 和 `sh verify.sh | cmp - receipt.json`，也可用外部独立钉住的两摘要执行 `python3 -I -B -S verify.py run "$REQUEST" "$APPROVAL" | cmp - receipt.json`。复核不需要旧工作区、引擎或许可文件。只读读者按原始事件、资源账本、四次清场握手、八个决策、四对窗口和两套更新数学从头复算。只有状态 `PASS_PRIVATE_LONG_WAVE` 才代表本试验完整。

## 读数与未验范围

`measurements.workers[].games[]` 给事件行号和单调时间戳，按上一局最终边界到本局绑定、布置、推进、卸载与 GC、诊断、同伴等待、放行和再次清场分段。mapLoad 是布置子段。首局 toBinding 从进程创建起，含冷启及等同伴。每局还含实际帧、新选数、堆、清后 RSS、采样峰和退役协程。无区间样本时峰值为 null。两槽 RSS 含共享页，采样合计峰与各自独立峰之和分列。pairs 包含推进交集和配对窗口耗时，Dispatcher 使用墙钟，不能直接和单调时间戳相减。

`runtime` 沿用 hotcheck 统计窗。另列 `measurements.runSeconds` 从启动脚本校验到双方签收、退出及回收后复验。`includingPreparationSeconds` 再加模板制作、构建和冻结，不含人工审批等待、独立解包与封包。两项都按 8 × 3600 / 对应秒数折算观测局速，未签全无速率。既有每小时 144.61 局只作背景。本交付没有真实四轮换版、实际并发、运行时间或回收实证。单波结果也无法推断千局稳态产能。

开发预检先后修正过测试子进程误用原域计算模块、手写回执和计时字段缺漏、测试导入名。最终测试核了原发布身份、双槽各四次握手、四次 C# 与两套 Python 抽数和选择、全量源重建、顺序与末轮封顶、缺授权、错域、错槽、错握手、活动表、协程、弱引用和缺卷拒绝。更新和放行用隔离接口检查调用次序，无真实优化。单独生成的开发草案和夹具均随测试清理。
