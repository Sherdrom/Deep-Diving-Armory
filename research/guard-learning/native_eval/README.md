# 冻结策略的原生追猎评估

本入口只判开发对照。每次一个集合，一至两个有序开局，两臂各一个私有进程，先 a 后 b，启动相隔至少 4 秒。两个进程按相同顺序各自跑完所选开局，每进程只 Boot 一次，最多两局。第一个进程早退、超限、撤销、串局、证据缺失或清场失败均停止，不重试，不补分。原生权限另行核准，离线测试不提供权限。

## 三种职责

* `F` 使用历史主动手写追猎。依次执行 `duty ID auto follow`、注册战斗、相同的突破权限，不分配 station。运行时核对本艇实际 GuardSystem 实例下两名 N8 守卫的 Duty，64 项均为 Follow，Station、Route、Relay 均为空。在每个在场活人采样点复查，记录其累计选择次数和最近选项。原生接敌、紧急处理、无新线索的巡查照常优先。角色死亡后不再采样，末次可见累计数可能小于死亡前总数。未发生选择时保留零。出现协同选路、模型调用或相关执行即拒收。
* `N` 使用 adaptive 与 hunter station，原 route-v6 直接返回。它包含训练来源，独立于 F。F、N 都不载入学习模型，也不消费评价抽数。
* `L:发布记录文件名:文件SHA256` 沿用 N 的协同职责，在相同选路入口用冻结六列残差头抽样。只接收已发布的 resident-finished 和历史 142V 锚，拒绝退役记录、任意模型路径及同模型自比。每局只向本进程移交冻结权重，独立域 `native-eval/1/{episode}/110/{counter}`。每次新请求从 0 顺计，空集、强制计入，缓存和回执不计。严核下标、抽号及抽数，分数和概率容差 2e-12。

两臂至少一个 L。L/F 是整套职责对照，L/N 比较同职责下的选路。L/L 可任意指定两份受支持的不同已发布模型。桥的 `stage actions … N` 和原裁判的 `job.mode=N` 只表示沿用 N8 采集协议。行为来源以各自计划、真实命令、绑定、票据和独立复读为准。

## 只读检查和草案

在项目根目录操作。依赖以 `a0431272` 为基准，只有 resident 的 ItemRoutines.cs、Retire.cs、RoutineLease.cs、protocol.py 更新到 `da769b73`。原 HotPolicy.cs 取自第 204 批封存 ZIP 的投影，文件字节与基准一致。未使用的训练冷启同步和训练测试不进入封印。原 107、108、122、131、134 归档、N8 舞台、插件及实装清单仍由原构建和监护核验。

```sh
umask 077
s=research/guard-learning/native_eval
python3 -I -B -S "$s/test_eval.py"
python3 -I -B -S -c 'import sys; sys.path.insert(0,sys.argv[1]); import prepare_eval as p; print(p.code_pin())' "$s"
shasum -a 256 "$s/dependencies.json" "$s/evalspec.py" "$s/review_eval.py"
```

单测用第 204 批原件的三个 C# 文件和撤去该批训练专用替换的 protocol.py 反核旧依赖表，再逐项核对 62 条新依赖。新旧表分别为 `23cb3dc50d0a420c15b9b96b12f0b41e0bfabb3cd06daa82d28b826bb6b772db`、`b841626aa2489888306e031464ceb5aac8980dc085e63a189967a4ef7e66c0cd`。第 204 批 HotPolicy 原文为 `38a3783d8f95aaad0493a7814ec10437b8a4b6a1cc01dadcf04ecfdbb01d4a24`，投影到独立评价抽数域后为 `f62d14ea3b41c259d881e33d613db8b1851ed7c09bb5a18e19f8b940123badc9`。发布测试核对三份退役源码逐字节相同，协议从 inspect_round 起与 resident 相同，保留当局角色、转化阶段、全队归属和残留拒收门。旧包仍用原封存读者。

离线重建五份职责源码，按 107 的 stage 表逐一核对。取已固定的 `eval_splits/openings-01.json`，规范化后的集合摘要为 `adb035cd65b06b77485749b8de122ec1c41d699683b0207dd4e9a537bbc09251`。W1 的四个目标舱均有静态 Path 点。两份完整 L/N、L/F 入口只编译。纯库夹具以两种进程顺序和相反开局顺序核对部署、本人回执、同拍到期、死亡、移除、队友继续和首终点。角色表按本局实际两名猎手 ID 升序、再入侵者排列，并复核原始 roster 与 stage status，兼容入侵者 ID 较小或居中。前序回执须连同字段类型逐项匹配。

纯库测试复用实际 Resident、Life、Follow、冻结选路头和原 ActionExecutor。角色、图、时钟和物理输入为合成小例，不能证明 W1 真实通行或 F 实战表现。另测 L/L、零项、强制、多选和临时互斥。发布夹具使用空的合成库存，签发和启动均不可用。test_ 文件不进入部署或 code pin。

登记文件必须用 UTF-8、Python `json.dumps(sort_keys=True,separators=(',',':'),allow_nan=False)` 默认转义、末尾单 LF。顶层严格为 `schema="native-eval-openings/1"`、`set`（英文数字和点、横线、下划线）、`openings` 数组。每项严格为 `seed` 非负整数、`sub` 小写 SHA-256 和 `fixture`。示例仅供离线输入，尚未登记为留出。

```json
{"openings":[{"fixture":{"entrantKit":1,"home":377,"hops":2,"hunterKit":0,"hunters":2,"layout":"deep_meet_on_the_battleground1","side":-1,"target":367},"seed":210058,"sub":"6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412"},{"fixture":{"entrantKit":1,"home":375,"hops":1,"hunterKit":0,"hunters":2,"layout":"deep_meet_on_the_battleground1","side":-1,"target":372},"seed":210398,"sub":"6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412"}],"schema":"native-eval-openings/1","set":"development-wreck-test"}
```

示例集合摘要 `83f3fd28d8074ceac0956cfeb0f0d6e2131410a2ede2acee4aadfebbe95d9bbb`。实用时 REG 和 ALLOW 由评审另给路径与白名单摘要。显式选择艇、房间和正负方向，不从种子映射布局。示例位移依次 +70、+30、−100。艇必须在冻结 engine.json 中。hops 是登记标签，真实合法候选和距离特征从当局图核。第 27255 开局还保持原模板与历史坐标校验。

```sh
d=$(mktemp -d /private/tmp/dda-eval.XXXXXXXX)
a=L:resident-finished-0204-9f08b52693a45b46.json:9a5d888937a1614855569ff629b8c497c2e195506dbf79ac38a3de7da9a7eb71
b=L:resident-finished-0202-9f08b52693a45b46.json:05a79d715e61699f0a4aaa288e0881e3cf4ab3c0c470b5160fb29847fc93847e
run=evalwreck01
python3 -I -B -S "$s/prepare_eval.py" draft --registry "$REG" --sha "$ALLOW" \
  --run "$run" --seeds 210058 210398 --a "$a" --b "$b" --out "$d/eval.json"
```

两臂在同一张尾号 1 的 Wreck 上各跑 377→367、375→372 两局，合计四局。改为 `--b F` 或 `--b N` 可换对照。只给一个 seed 时合计两局。run 使用全新 2–16 位小写字母数字键，以字母开头。草案摘要需独立核定。

## 未来的部署审阅与执行

先结束训练窗口。以独立核定的 DRAFT 为入参。下列准备操作占用全局调度锁，制作私有副本和编译，不派发。拒绝未完成训练批。复用模板时也须通过原归档、来源、完整树与指纹核验。

```sh
w=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
t="$w/$run"
python3 -I -B -S "$s/prepare_eval.py" prepare "$w" "$d/eval.json" "$DRAFT"
python3 -I -B -S "$s/prepare_eval.py" inspect "$t" "$REQUEST"
```

REQUEST 为单独核准的 `$t/pending/request.json` SHA-256。评审应复核该文件的 files、expected、tree、两臂任务、实际入口和模型来源。评估代码不签发。外置文件位于 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/native-eval-approvals/$run.json`，属主本人、0600、单链接、规范 JSON。必需且只允许以下字段。

|字段|审批值|
|---|---|
|schema|native-eval-approval/1|
|run、allow、seeds、lanes|逐项和已审 eval.json 一致，保留顺序及所有发布摘要|
|request、evaluation|REQUEST 与 DRAFT|
|engineStarts、delay、retries、games|2、4、0、所选开局数乘 2|
|training、updates、expires|false、0、独立核准的 UTC Unix 整秒截止|

仅在另获实际许可、独立批准文件及 APPROVAL 摘要后，评审方可执行下列第一行。全局互斥为原 `scheduler/dispatcher.lock`，先核 `in-flight.json` 不存在，按运行键排他写 `native-eval-claims/$run.json` 与私有领取记录，随后沿用 resident 的 spent 和双臂 claim。过期、撤回文件或放置 `$t/revoked` 都会停止。禁止复用已领键，保留失败原件。

```sh
python3 -I -B -S "$t/pending/source/run.py" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$s/review_eval.py" "$t" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$s/archive_eval.py" "$t" "$REQUEST" "$APPROVAL" "$d/evidence.zip"
```

仅完整双签收后可封包，归档器会在新目录解包再核。输出不含游戏、安装副本、私有日志或可使用的审批文件。在解出的 evidence 下禁启动复核。

```sh
set -o pipefail
shasum -a 256 -c SHA256SUMS
sh verify.sh | cmp - receipt.json
```

## 读者与限制

每臂保存原始 events、runtime、旁表、gate、身份、资源、握手、wait4、消失和清理证据。按原 107/113 每 30 帧至首次终点或 5400 帧独立复判。整对须匹配开局、实装、地图图谱和三人房号，配对出生坐标差每轴最多 2。每局保留票据、行为与执行分母、死亡、首终点和阶段时间。F 的选择计数在 follow 字段，选路计数应为零。缺臂、短流、错绑不计分，完整零选择照收。差值固定 a 减 b。同开局只表示条件匹配，不保证引擎随机流一致。开发材料永久拒训，不能据此认定胜率、晋级或正式留出。

本轮没有签发、私有游戏树部署、正式调度、原生开局或训练。Wreck 作为主艇的实机可加载性、实际出生与图谱、F 的真实决策次数、跨局回收及完整成功收据均待独立实机验证。退出后仅由评审核回收据与指纹，再处理本批私有树。
