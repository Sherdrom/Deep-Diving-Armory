# 受控常驻 Probe

面向已见的 N8 追猎开发任务 27255。一个引擎只初始化一次，最多持有连续两局。两个进程可同时推进，
各自起新 PID，第二个进程至少晚 4 秒。只用原生 route-v6 和真实注册插件。没有模型、抽号、训练凭据、
网络服务或长期守护程序。监护在本批完成或首错时退出。结果只用于工程验证。

## 如何只读复核

在解包后的 evidence 目录执行，开启管道错误传递。只需要 Python 标准库。

```sh
set -o pipefail
python3 -I -B verify.py | cmp - receipt.json
python3 -I -B bench2/pending/source/audit.py | cmp - bench2/summary.json
python3 -I -B implementation/tests.py bench2 leasea | cmp - tests-bench2.json
```

第一条先查 index.json 和所有文件的 SHA-256，再给每一版加载其本次封存的读者，复读负例、进程、
签收和对照。第二条在完整对照时独立复读比较批。第三条只测离线控制和异常夹具。解包后路径不具备
原运行树身份，冻结入口会拒绝使用。三条命令均不需要游戏、网络、存档、管理员权限或原临时目录。
复核前先核对由交付方另列的 ZIP SHA-256。

* 每次尝试保留 pending/request.json、pending/build.json、pending/projected/ 和 pending/source/，
  分别钉住请求、实装、私有托管源码与当次读者。engine.json 覆盖 587 件关键文件。4391 件部署指纹按
  旧规则归一化入口，用实际 entry 再核部署版本。包内无引擎文件、插件二进制、私有控制台日志或批准文件。
* 逐个查看 output/标签/ 中的 claim.json、freeze.json、observed.json、finish.json 与 capture/ 有序两流，
  以及 gate、prefix、decision、trace、release 各局旁证。first.json 和 errors.jsonl 先于派生错误。
  已结束的进程不可重启。未签收的前缀保留，不能加入吞吐分母。
* wave-标签/ 的 resources.jsonl 是波次内唯一资源账本。先启动者的创建回报、对侧启动前的同 PID 存活
  核验和错峰都用 CLOCK_MONOTONIC。区间取实际 stage 到 life_endpoint。CPU 来自 wait4 的用户与内核时间。
  不把 RSS 当成独占物理内存，不把编译、临时目录删除或进程消失当成局间回收证据。

## 复用门和历史失败

1. 进程内按首终点停止世界。取六个主对象及十一组有重叠的对象弱引用，退订本人回调、关闭 DDA 桥。
   逐项记录场景、AI、物理、协程、实体事件、回执与缓存。原生 GameServer.EndGame 在卸载期间仍可能新增
   本局事件。Retire.cs 在核明归属、已无客户端、无运行世界后扫尾。不清空未知静态字段。
2. 使用原生 PluginData.LoadedPluginData 定位实际注册的 Lua 插件。包内旧 CLR 类型名只用于钉住的 PE
   反射绑定，不从旧框架另加载插件。使用该插件自己的 SetRunState 退役当局 VM。对仍排队的回调，
   在卸载前和删除前逐个核对闭包的 OwnerScript 引用。只有全属刚卸载的脚本才调用原插件的 Timer.Clear。
   有未知回调、加载上下文不符、旧 VM 未脱离、重建后原生钩子身份或订阅计数不符即停止。
3. 原生 Item.UpdatePendingConditionUpdates 的 Removed 分支只移除已退场项。最后一帧之后仍可能产生
   待更新物品。清场时要求每一项均为当局地图弱引用表中同一实例、唯一并且已删除，才执行一次零步长清理。
   不调用存活物品的同步分支。记录处理前后大小与对象序号。实际对照取自原版 1.15.38.1 PE 以及
   BarotraumaShared/SharedSource/Items/Item.cs、Map/MapEntity.cs 和 BarotraumaServer/ServerSource/Networking/GameServer.cs。
4. RoutineLease.cs 在 EndGame 前见证协程句柄，退场后核对实际对象。ActorLeases.cs 在对局中用弱引用记录
   AI 任务、管理器、控制器和句柄。任务刚执行完时，等待表已经移除该条，协程可能尚未出队。
   只有先见过同一登记、迭代器已成功、没有冲突登记、角色退场，才按 `objectiveDone` 收尾。
   ItemRoutines.cs 单独核对原生物品的延迟信号、拾取和状态发送，要求状态机、组件或连接及物品归属一致。
   先核完整队列，再在调度锁内用 CoroutineManager.StopCoroutines(handle) 逐个停止。不推进时钟、不执行延迟回调。
   调度中、重复、未知所有者、跨局引用或停止失败均不得签收。拒收记录含迭代器或回调身份及检查阶段。
5. 调用栈退出后集中全代 GC。首次残留即写 initial_residual，额外路径诊断不得把原失败改成通过。
   弱引用、弱表和运行库跳过项都不作为强边。命中需二次重取根实例、模块、上下文和逐跳对象身份。
   只有目标全灭、活动表与订阅清零、原生裁判与资源均通过，才允许监护在 24 秒内放行。进入第二局和
   进程最终退出之前再验旧对象。外监护按 PID、出生时间、父进程、映像、子进程和 IP 核验，退出用
   完整交接、wait4、消失复查、私有目录删除及原指纹核对。任一进程失败时同时取消另一侧。

## 第 20 波的角色转化协程

批次 `2d4891e156208aaa…` 的 `w020/output/a/capture/events.jsonl` 第 16073 行已到第二局首终点。
16078 行拒绝的是原生 `AfflictionHusk+<CreateAIHusk>d__33`。16087 行复取
`CoroutineManager.Coroutines → _items[0]`，确认为当局句柄 0。16083、16088 行均余一项，
16089 行当局六个主对象仍活五个。旧记录未绑定该协程的角色或挂起阶段，不能据此认定具体角色、
已完成转化或其余对象的唯一持有源。该波保持拒收。

原生 `CharacterDead` 直接排入迭代器。仅支持已核模块 `367c218b-7f67-4b55-b3bb-d522f824b6d7`
的 `CreateAIHusk`（方法 100669477，`MoveNext` 100686146）。`husk` 绑定记录源角色槽、
`phase` 和 `transformed`。阶段 0 尚未推进，1–3 提前成功，均要求后者为 −1。阶段 4 等待和
5 最终成功均须另有不同的转化角色槽。角色须在捕获前已由本局独立见证，源角色必须死亡。
卸载后重查句柄、状态机、宿主、闭包、挂起对象和角色身份，要求涉及的角色均已移除且无客户端捕获。
任一项不能证明则整队不动。停止后仍须通过活动表、弱引用与首轮 GC 检查。

## 清场回归

从 `research/guard-learning` 执行。第一条检查组件队列和拒错。第二条用本机固定摘要的原版
CoroutineManager 与测试对象编译，覆盖同一队列混合多种回调、最后一帧任务完成、归属更换和对象回收。
合成角色转化覆盖全部六个阶段、缺见证、换人、复活、客户端捕获、闭包或等待对象被替换和混合队列拒绝。
两条均不启动游戏。真实两局之间的清理、换版和训练接续另见[无人值守复核](../scheduler/CONTINUOUS.md)。

```sh
python3 -I -B -S resident/tests/routines.py
python3 -I -B -S resident/tests/routines.py "$HOME/Projects/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/CoroutineManager.cs"
```

## 未来授权批次的制作方式

只适用于相同的 macOS 安装、已核研发归档及离线依赖。所有实际启动必须有新批次许可。下列前两步仅制作副本，
不读取旧运行许可，不启动游戏。授权限额由调度者累计，单个冻结请求靠排他创建 spent 和 claim 防重入，
不提供跨新工作区的全局授权服务。禁止使用已耗批次或拿证据包充当部署。

```sh
umask 077
s=research/guard-learning/resident
w=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
python3 -I -B "$s/bootstrap.py" "$w"
python3 -I -B "$s/build.py" "$w" example pair
```

模式 diagnose 为单进程单局，duo 为两进程各一局，warm 为单进程至多两局，pair 为错峰两进程各至多两局。
bench 仅用于独立许可的完整比较。构建输出的请求、上限、键和摘要须先独立核对。只有新许可到位后才可运行

```sh
python3 -I -B "$w/example/pending/source/run.py" "$REVIEWED_REQUEST_SHA256"
```

监护可通过本批工作区下的 revoked 文件请求停止，无自动重启。先核结果、清场和指纹，再移除本批私有树。
原生插件、DDA 或引擎版本变化需要重新核对适配与指纹。禁止放松摘要或把两局上限改为无限复用。

可选的纯库复测不装载游戏 DLL。在本机离线 SDK、引用缓存和相同源码版本下执行

```sh
python3 -I -B tests/routines.py
python3 -I -B tests/routines.py "$HOME/Projects/Barotrauma/Barotrauma/BarotraumaShared/SharedSource/CoroutineManager.cs"
```

第二条仅使用外部固定摘要的单个原始调度器源码，另外提供会拒绝任何调用的控制台入口。
测试目标为两个合成的延迟队列。正式运行树不含这些测试文件。
