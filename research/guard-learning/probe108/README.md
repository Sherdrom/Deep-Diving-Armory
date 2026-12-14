# 第 108 轮进程内原生 Probe

**工程结论为部分通过，冻结验收未通过。** 一个无界面 Probe 进程在禁网条件下先后跑完两个原生场景，能观察到选择、执行和结果。第一局有 93 个缺失角色的短行时点，跨局资源回收失败，冻结复核器又拒绝了一条开发期退出采样。旧模拟器、训练默认入口和两项独立实服胜率验收均保持原状。没有训练、扩样、晋级或部署。

## 冻结版和只读复核

冻结清单 SHA-256 为 `f24e2344afe5589c27d953ff9ad27641aa5261daaaa02f753902ab64d5f1a03f`。Probe.dll 为 `bf6e3d3ef1316ff122d3650f6dbbe116b62899de7154202cd266af981f5863e4`，DDA 临时构建为 `8192b1394eb994a144f34f66436defc65962abd34d7ec091cd9bc2798d19f759`。仅供本机工程复核。对照来源为第 107 轮长期包，路径和收据常量见 [stage.py](stage.py)，本轮判据见 [CONTRACT.md](CONTRACT.md)。

长期证据包为 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe108-20261214-uj4IVRne.zip`，SHA-256 为 `1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46`。在解包根目录执行以下命令即可重现判定，全程无需游戏或网络。

```sh
shasum -a 256 -c SHA256SUMS
python3 -I -B audit/inspect108.py | cmp - diagnostic.json
```

单独执行 `python3 -I -B source/verify.py` 会复现原始拒绝 `ValueError: external watch`。开发 7 的 139 次记录中，最后一条为 `(Probe)`、RSS 0、零 IP 端点、零子进程。运行监测允许已退出时的该条记录，预冻结复核只接受完整路径或固定进程名，两个检查不一致。正式 195 条路径全部吻合。没有改动原始记录、放宽判据、补跑或签发通过收据。[独立诊断](audit/inspect108.py)强制先复现拒绝，分开验证来源、全部监测异常、同局原始行、直接人物状态、动作通道和回收证据。输出固定为 PARTIAL。程序只读，`diagnostic.json` 的 SHA-256 为 `c1ee34d1856ab487ac7fed346b3824c5d569caf96270ff84afc382518194051e`。

## 运行路径

- [host.c](host.c) 通过本机副本的 libhostfxr 加载自有 Probe.dll。引擎来自本机 DedicatedServer.dll 1.15.38.1，SHA-256 为 `75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62`。x64 .NET 8，Apple Silicon 本机执行。没有复制 DedicatedServer 可执行文件或 MCP 插件。未改引擎、签名检查、信任表和用户数据。
- 本机实现中 GameMain.Run 会调用 Init 和 StartServer。Boot 只取构造器的无 Steam 分支，传入参数标记 `-ownerkey`，未提供凭据、所有者连接或管道。调用 Init 走原生插件加载。GameServer 的构造器创建规则、投票和事件状态，另一个 StartServer 方法才创建和启动 peer。原测试夹具要求非空服务器对象及空连接列表，故保留前者，启动标志始终为假。未调用任何 StartServer、GameMain.Run、GameServer.Update 或 SteamManager.Update。
- [Probe.cs](Probe.cs) 的 Reset 设置原生大厅的地图、模式和关卡种子，TryStartGame 在空客户端分支通过协程进入原生 GameSession.StartRound。Stage 执行与 107 同源的三角色布置、预热、注册和解锁。Step 在主线程按 1/60 秒推进全局时钟、GameScreen、任务、实体事件、原生协程及前后插件钩子。GameScreen 内部执行 GameSession、Character、MapEntity、动画、物理和寻路更新。省略了联网、真人、文件分发和大厅自动结束流程，结束由原 N8 规则控制。空服规则对象不提供联机等效保证。
- Observe 同时取 DDARAID 和实体状态。Play 每 30 帧确认原规则首次终点。Clear 调用原生 EndGame、GameSession.EndRound 与 Submarine.Unload，清理卸载后再次生成的事件、已知缓存和协程。先检查活动表，再用弱引用记录会话、物理世界、主艇及三名角色。进程全局时钟单调延续，游戏局时钟、席位序号及任务帧重置。
- [stage.py](stage.py) 复用第 107 轮隔离构建，核对改动前整个源码清单，在临时 ChoiceBridge 的排名点加入同步回调。AppDomain 中 `probe.evaluate` 的类型为 `Func<string,double[],int>`，传入本次六列候选包与独立的 N 基线分数，返回零基下标，空集返回 −1。EvaluateN 选第一个最大项。原生执行器实际消费该下标对应的目标。该接口是进程内 N 基线自验，尚未提供任意策略替换、模型训练输入或奖励兼容证明。原生分数和候选 ID 属基线接口数据，不能直接并入学习张量。
- [run.py](run.py) 每次克隆独立副本。系统策略拒绝网络、派生进程和副本外写入，拒读正式安装、游戏数据与同批其他目录。只向 Probe 提供开局契约。冻结前后的源码、DDA、VCE、地图、运行库摘要见包内 `source.json`、`engine.json`、`freeze.json`。第 107 轮结果仅在独立复核侧使用。正式进程 PID 72944，零客户端，无 peer，Steam 未初始化。外部 ps 与 lsof 定期采样，系统禁网约束持续生效。9 个 PID 均已退出，私有副本和临时日志已清除，原始路径指纹复核一致。

## 结果与缺口

| 场景 | 第 107 轮实服 | 本轮 Probe | 装载含布置 / 推进 / 清场 | 推进倍率 |
|---|---|---|---|---|
| 27255 | 5400 帧，181 点，未胜，6 个有效决定 | 5400 帧，181 点，未胜，仅诊断，5 个有效决定 | 9.564 / 7.252 / 0.475 秒 | 12.41× |
| 27262 | 5400 帧，181 点，未胜，20 个有效决定 | 3960 帧，133 点，胜，4 个有效决定 | 5.156 / 5.784 / 0.811 秒 | 11.41× |

正式进程共 57.295 秒，含冷启动 22.622 秒。实际世界帧 9745，布置分别 189 和 196 帧。两局任务时间共 156 秒，纯推进约 11.97×。按进程全程约 2.72×。Probe 采样 RSS 峰值 782.12 MiB，外部监督器报告子进程高水位 845.73 MiB，后者包括监测命令的统计范围。只评估了两个开发场景，不外推吞吐量。

两局原生时钟末值分别为 90.0054223 和 66.0003157 秒，与固定步的最大时差分别为 0.005423 和 0.000800 秒以内。角色配置和初始房间逐项一致，局内 ID 重新分配，初始相对位置最大差约 0.004 游戏单位。第 107 轮合计 435 个六列候选、29 次排名、28 次排名实发、26 个有效决定。本轮为 238、10、9、9。两局共 1368 次实际回调，10 次闭合和 6 次本人回执。有效决定沿用多候选、已实发、未截尾口径，诊断计数没有训练资格。

- 27255 的 h1 在 840 帧已死亡，从 2640 帧开始只剩 removed=True。93 个采样均保留未知字段，两种死亡假设的首次终点一致。107 两席最终均倒地且未死亡。本轮未补造缺失字段。
- 27262 的 h1 在 1343 帧从 10 个候选中返回下标 8，自房间 154 前往 450。原生回调 87 次，1430 帧进入并闭合，1440 帧原始位置也在 450，1571 帧收到同一回执。3930 帧对方尚未倒地，3960 帧倒地且最后攻击者为 h0，首次满足原胜利条件。107 对方存活至时限。本轮第二局提前结束，发生 4 次排名，107 为 23 次。差异涉及接触、移动、决策机会和存活时长。原生开局另取毫秒随机量，本轮分别为 329、635。仅凭关卡种子不能断言轨迹重复，也不能将差异全部归于随机性或策略改进。
- 两局活动表清零，第二局未见旧实体参与。两次 GC 后会话可回收，前局世界、主艇和三人至第二局结束仍可达，最后 12 个被观察对象中有 10 个存活。托管堆清场后从 274.26 增至 379.98 MiB，差约 105.72 MiB。存在保留迹象，根因和长期增长率未确定。开发 8 发现的旧关卡引用已在正式版处理，问题仍在。

## 旧执行链

[inventory.py](inventory.py) 仅做静态导入闭包盘点。包内 `inventory.json` 从 harness.patrol_duel 出发，共 113 个模块，包含自身、8 个直接依赖方、104 个间接依赖方，含 46 个测试模块。导入不等于实际调用。whole_selection.panel 经 priority_test.play 实际调用 duel.play。旧路径以双方每回合同步决策、公开图和 12 回合为基础，escape 计 1、timeout 计 0、meet 和 swap 计 −1。本轮两个可控席位同属追猎方，另一方是原生 AI，回调时序不固定。没有验证独立逃脱方动作接口、旧模型映射、奖励或历史复验等价性。未进入迁移阶段，无切换、删除或回退操作，无需恢复。两项实服验收仍独立保留。

## 复载说明

以下从研究目录 probe108 执行。纯夹具和盘点不启动游戏。

```sh
python3 -B -m unittest -v test_probe
python3 -B inventory.py
```

构建依赖本机 107 源码、已缓存的 NuGet 包、.NET SDK、clang、游戏安装和 107 长期包。构建及参考资料均在库外，仅编译私有中间程序集。研究分支及其工作区内容须与冻结清单匹配。

```sh
T=$(mktemp -d /private/tmp/dda-p108.XXXXXXXX)
python3 -B stage.py "$T" prepare
python3 -B stage.py "$T" build
python3 -B reference.py "$T"
python3 -B inventory.py > "$T/evidence/inventory.json"
```

本轮执行窗口已关闭。下列顺序仅记录本机复现实验的入口，须在另行获准的独立预算和目录中使用。需要 macOS sandbox-exec、ps 和 lsof 可用。开发 1 模式含一次换图短测，开发 2 模式只测第二图。冻结要求至少一次成功短测。运行脚本保留该次私有目录以供核验，收尾需在进程退出和证据核对后清除本次临时副本。本轮的事后诊断器只绑定已交付证据，不签发其他运行的结果。

```sh
python3 -B run.py "$T" dev1
python3 -B run.py "$T" dev2
python3 -B run.py "$T" freeze
python3 -B run.py "$T" formal
(cd "$T/evidence" && python3 -I -B source/verify.py)
```
