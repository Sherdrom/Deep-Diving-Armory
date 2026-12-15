# 双槽有限常驻试验

默认一次 20 对，共 40 局。显式指定 25 时仅作为四进程协调器的一组，每槽 25 局，每组 50 局。两个独立 L 进程各一次 Boot，开局均为已见的 27255，按原 90 秒单命规则判首终点。不得用于正式训练、留出或晋级。没有自动降档。每组和每次换档均须另取编号、空根、草案、构建和外部批准。旧请求和已消费编号永不复用。

## 接口

以下命令在仓库根执行。两条离线检查不启动原生程序。测试用随机根无游戏树，输出的测试请求不可签发。

```sh
D=research/guard-learning/endurance
python3 -I -B -S "$D/wave.py" pin
python3 -I -B -S "$D/test_endurance.py"
```

基于 3e95248b 的 long_wave，核原代码摘要、40 个上游文件和 RuntimeTap 模板。投影采用精确锚点和次数检查。`projection.after_project(source, cap)` 在准备和独立重建时分别安装[增量核验](../prefix_delta/README.md)。`wave.inputs` 绑定该读者的三份源码，原请求另封存实际生成的入口。原调度器及历史包入口保持原样。

以下由评审准备。W 须为独立的空私有根。inspect 用旧封存来源逐件重建作业和源码，核实装、沙箱、父态和原机指纹，输出 hostProof、限额、域、槽表、入口与运行器摘要。REQUEST 取自评审独立核过的 T/pending/request.json 整件 SHA-256。

```sh
set -eu
umask 077
D=research/guard-learning/endurance
W=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
TAG=en$(python3 -I -B -S -c 'import secrets; print(secrets.token_hex(6))')
T="$W/$TAG"
PLAN=$(python3 -I -B -S "$D/wave.py" draft "$TAG" "$W.study.json" 20)
python3 -I -B -S "$D/wave.py" prepare "$W" "$W.study.json" "$PLAN"
python3 -I -B -S "$D/wave.py" inspect "$T" "$REQUEST"
```

### 签发边界

无签发接口。只验独立安装在 `/private/tmp/dda-endurance-approvals/<TAG>.json` 的本用户 0600 单链接文件，目录 0700。键排序、紧凑 JSON、UTF-8、尾部一个 LF。APPROVAL 由外部提供，覆盖整个文件。检查以下精确字段。

|字段|要求|
|---|---|
|schema|endurance-approval/1|
|run, request, study|TAG、REQUEST、PLAN|
|parent|ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393|
|fork|本请求的隔离副本摘要|
|engineStarts, cap, games, delay, retries|2、N、2N、4、0|
|privateUpdates, officialUpdates, training|N、0、false|
|process, total|下表对应的整数秒|
|expires|UTC Unix 整数秒，须覆盖全程|

|N|进程|总窗|监护截止|单 PID / 两槽合计采样上限|
|---:|---:|---:|---:|---:|
|25|1500|2100|1465|12232 / 24464|
|20|1500|2100|1465|12192 / 24384|
|10|900|1350|865|7312 / 14624|
|5|600|900|565|4872 / 9744|

总窗从 run 入口计，含前检。进程和双槽实际运行仍受更紧的监护、签收、清理时限控制。宿主只改绝对截止合法上界为进程秒数减 10，25 与 20 使用同一已钉宿主。先验模板 4391 项和原宿主，再将实际部署的宿主、入口及 587 项引擎清单封入两槽。保留单局加载 177 秒、进入本局后最多 555 秒、清场会合 120/125 秒、配对 20 秒、放行 24/25 秒。保留 4 秒错峰、首槽身份复核、压力与 RSS、堆增长、磁盘、禁网禁派生、回收和 wait4。采样按原频率，超限拒绝。未占正式调度锁，实机窗口由评审排他安排。

### 25 对专用配对门

上面的 draft 命令最后一个参数改为 `25`，prepare、inspect 和单组批准格式不变。两组须分别准备，使用不同的 W 和 TAG。25 档禁止单独启动。外部协调器须持有审批目录总锁，复核两份真实 grant、双向 peer 和同一 quad，并负责跨组错峰、总资源限制和联停。组内保留双槽保护。每组启动锁为 `T/dispatcher.lock`，更新锁为 `T/hot/dispatcher.lock`。5、10、20 档仍独占审批目录总锁。

25 档额外要求审批目录中的 `<TAG>.quad.json` 为本用户所有的 0600 常规文件，单链接且无符号链接。精确内容为按上述规范编码的 `dict(schema='endurance-pair/1', run=TAG, request=REQUEST, approval=APPROVAL, peer=PEER, quad=QUAD)`。PEER 是与本组不同的 en 加 12 位小写十六进制，QUAD 是四槽清单的 64 位小写十六进制摘要。组内不读取对组的 grant。第一次检查固定凭证字节摘要，锁内消费前、运行中每次原授权复验以及结束时都检查，撤销仍走原门。协调器须将凭证保留到两组退出，并另存配对审计。单组 ZIP 不含外置凭证，也不能独自证明跨组协调成功。

配对回归仅使用私有空标记和内存模拟输入，覆盖总锁下两组嵌套持锁、重复消费、两处撤销、换组、错摘要、非规范编码及文件身份。原三档投影 lease 摘要保持不变。旧时钟夹具的 580 秒截止会误拒模拟第 22 对，现按各档的监护硬截止生成。

### 运行与归档

唯一运行入口须获新批准后方可执行，25 档仅由外部协调器调用。外部同名 .revoked 或 T/revoked 撤销。原子登记 .spent.json 和 claim.json 后才启动，任一失败联停，不重启、不补对。故障保留原目录和失败前缀，成功才可 pack。

```sh
python3 -I -B -S "$T/pending/source/run.py" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$D/wave.py" pack "$T" "$REQUEST" "$APPROVAL" "$W.zip"
```

pack 保存原有 evidence/run 布局，不含游戏、可执行件、私有日志或批准原件。分块压缩并比对成员，保留在线逐槽完整终审，另在空目录解包做一次完整独立原始重判和每对更新复算，复查来源未变后发布 ZIP。若只复核现场，可单独运行 `python3 -I -B -S "$D/wave.py" verify "$T" "$REQUEST" "$APPROVAL"`。独立核对 ZIP 摘要后在解包的 evidence 中执行 `set -o pipefail; sh verify.sh | cmp - receipt.json`。包含私有模型，仅供受控研究。收据状态 PASS_PRIVATE_ENDURANCE，measurements 沿用各阶段、双槽交集、每局时钟、帧、弱引用清场、堆、RSS、总耗时与含准备的口径，并列实际采样和上限。

## 已验与边界

第 348 批发布 d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0，第 219 步。仅以原游标 12441 还原父摘要。隔离副本仅换游标，起点为 2^52 + 2^51 + (编号低 28 位) × 2^23，抽数域 `endurance/1/<TAG>/110/<counter>`，每对使用 b+2k+i，短槽跳号退役。两槽清场和原始前缀均过后才在进程外私有 hot 目录提交一次并交付下一对，末对不多发。任何无信号、身份或清场失败均停止。每轮累计核 6 类主对象和 11 组弱引用、原生协程、脚本、事件、桥表及前序回执。保留原始末次全量复读。未集成增量核验时，长前缀的读盘和反序列化仍可能触及放行时限。

三档预检用过原发布只读副本、完整入口静态编译、独立宿主编译及模拟清单、BCL 真 Trust/Load、选项与握手、双槽队列及拒收夹具。events 与 runtime 都由同步 AppendAllText 追加后关文件，Pause 以 File.OpenRead 和 SHA256.HashData(Stream) 计算前缀，夹具逐次对照原字节。release 数字序要求从 0 连续，无前导零或缺项。测试覆盖最后一局、迟到和串号、时限、负向迁移、拆分字符及脱敏标记。

首次实机试验每进程 20 局在第三对发生生命周期校验错误。降档为每进程 10 局后通过全量复核。失败批仅可用 `python3 -I -B -S stop.py RUN REQUEST` 从原始材料诊断已放行前缀、失败阶段和进程退出。该命令不生成成功收据，不恢复、补局或更新。

按[独立复测计划](SECOND.md)再次运行每进程 20 局。两槽共 40 局、20 次私有更新，原生退出和解包重判通过。新增的身份诊断仅在原检查已经失败时尝试写出，写入异常不遮蔽原拒因。此次没有再次触发该错误，首批的具体原因仍未确定。各档命令工时、含等待计时、逐段开销和归档见[产能实测](../validation_endurance/RESULT.md)。正式调度上限、发布链和进程外实训游标保持原值。
