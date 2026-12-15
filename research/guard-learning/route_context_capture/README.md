# N8 同拍图与第七列旁表

仓库根运行 `python3 -I -B -S research/guard-learning/route_context_capture/check.py`。仅用已提交源码、Roslyn 11.0.101、net8.0 引用包 8.0.34 和 .NET 11。串行、单核，在私有临时目录编译、运行纯库夹具并清理。无游戏引用、任务许可、调度器、训练更新或持久化模型。

## 待独立设计的私有副本接口

1. `project.project(sources)` 输入为 R120/122 N8 同源的逻辑文件名（不含扩展名）到文本的字典。核八份输入，仅返回改动 HunterPatrol、ChoiceBridge 的新字典。原文件不动。对照构造见 `check.original()`。
2. 私有宿主同编 `Capture.cs` 与 `../route_context_port/RouteContextPort.cs`。每局在 tick 0 独立完成 Binding.Graph、登记两席与目标、确认单命和启动 Life 后，使用 `new Capture(game, opening, geometry, ids, graphPayload, () => tick, life.Live, writer)`。graphPayload 是同一局初 graph 事件的 data，类型 JsonElement。writer 是独立 UTF-8 JSONL 流。以 using 限定生命周期。
3. 新排名进入原 RouteInput，原 Snapshot 和 pending 生成后，Rank 前从本次 map 复制全部房号及邻接下标。宿主逐项核对局初声明、原序、合法域、六列和图事实。缓存直返不经过这里。无钩子、无图、错图、死后请求或坏列使本次采集失败。这里采集的列必需完整，即便旧模型允许缺列也不能跳过检查。
4. 原 L 的 proposal 处理器完成 Life.Request 后用原 ticket 调一次 `capture.Confirm(ticket)`。只匹配当拍已核请求，写一行。每局结束用原 L 的新请求总数调用 `capture.Complete(port.Count)`，随后 Dispose 并核槽 `route.capture.reach6/1` 为空。异常路径也须 Dispose，未 Complete 的前缀不得签收。不得将钩子留到下一局。
5. 原双流独立核验仍是前提。附加执行 `review.review(jobs, events, runtime, columns)`，传入原序作业（episode、opening、geometry）及三个保序解码流。用 `review.decode` 拒绝重复 JSON 键。独立从局初图重算列，逐票核对单命存活、请求、排名和执行。真实接入仍需独立冻结宿主、纳入旁表与局末持久性检查并验证实际装载，当前没有启动入口。

## 旁表和边界

`route-reach6-side/1` 每个新请求一行。ordinal 从 1 按局递增，call 按席计新请求，seq 随执行编号。game、seat、frame、seq、call、binding 必须与原票据一致。binding 是原 wire 原文 SHA-256，graph 是当拍 `{ids,links}` 紧凑 UTF-8 JSON 无换行的 SHA-256。每次核全部边，整图仅局初留存一次。reach 每个候选仅一个标量，位置与原 packet.rows 完全一致。空集记录空数组。没有房号、布局、回报或抽号输入新模型，原六列策略继续按原报文选择。摘要可核一致性，单凭日志无法证明实机运行了指定投影。

## 离线结果

两个版本分别运行同一对手写局。宿主只取 Resident 的 L 选项及清理相关方法、原 HotPolicy 和迁入初代模型。世界表面为 LinkProbe 小夹具。两局复用数字房号，更改远端边。两版本的 11 份原文件逐字节相同，包括选项、概率、回调、返回与合成抽号。新请求依次为 3、4，含两个空集，三次无新排名返回、两次无新排名恢复均未增行。死者停止，存活席继续并经历同拍到期。第 2 次新请求可对应第 3 次执行。

20 项独立读者变异、2 项来源漂移、4 项纯库故障均拒绝。错图例在 h0 成功后让 h1 看到房号、近邻和原六列相同但末边不同的第二张图，原选择前即拒。开发中修正过夹具的生命钩子注册顺序和误删 drained 而非终点的负例。最终旁表 SHA-256 为 `904f95d65f761318964203cefe4dc7faf0fa98835f0f4f8405578d5f522308ed`。没有实机时序、开销、胜率或训练结论。
