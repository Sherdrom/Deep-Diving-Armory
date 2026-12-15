# 第七列的纯库核对

在仓库根执行 `python3 -I -B -S research/guard-learning/route_context_port/check.py`。
依赖本机 Roslyn 11.0.101、net8.0 引用包 8.0.34、.NET 11 和既有 ResearchArchives。
程序只在临时目录编译两个 C# 源文件，退出清理。无需游戏、调度器、训练或网络。

## 调用边界

每局新建一次 `new RouteContextPort(game, stageIds, stageLinks)`，用独立可信的当局图固定房号顺序与邻接表。
仅在本人新请求、原票据和六列验过以后调用
`port.Read(game, liveIds, liveLinks, origin, legal, rowIds, rows)`。
live 参数须来自本次枚举所用的同一张 Map。links 是按下标递增的双向邻接表，房号为正整数，legal 为原生候选顺序，rowIds 来自 packet 各行。只把返回的数值按原下标配给同一行，图、局键和 ID 留在提取端。六列、排名、票据、抽号都不改。

- 仅旧接口完全缺上下文时，构造和读出都传两项 null，返回 null，沿用六列。显式损坏的报文不得转换成缺省。合法 K=0 返回空列。
- 缺半张图、跨局、图变动、原序或候选覆盖不一致、非法描述符、距离或度数对不上均抛 FormatException。第 1、2、3、5 列的业务事实仍由原票据链绑定，无法从拓扑重建。
- 自起点 BFS 核完整合法域，再自各候选 BFS 到 6 跳。首次到达距离 d 计整数 60/d，自身与不可达计 0，最后除以 60×(n−1)，包括孤立房间。无全局缓存或引擎对象引用。

## 可见性和证据

`HunterPatrol.cs:24–59,126–160` 以艇对象缓存 Map。建图时按已载入、本艇、启用的 Path 点的 CurrentHull 分组，再按 linkedTo 去重并双向连边。`PatrolRoute.cs:16–53` 用这张图和距离矩阵按房间下标枚举。未刷新门、积水或实时可达性。`duties/harness/maps.py:21–54` 按 XML 矩形归属并保留全部 Hull，不能替换原生图。

`duties/patrol/route_capture.py:41–54,78–85` 的 RouteInput 在 Rank 前仍能访问本次 map.Rooms 与 map.Links，可在这里提取。现有归档的 Resident.Evaluate 与 HotPolicy.Choose 只转交原报文及六列，不含整图。Entry.cs:247 的开局 graph 由 Binding.Graph 另建 Map。这次只用它作历史代理，核对每拍合法域、顺序和图相关两列。远处边可能在这些条件相同下影响第七列，手写换图例验证了这一点。实机需在 RouteInput 同拍核整图并留存绑定，尚未接线或实测。

## 冻结输入和结果

check.py 核原文件摘要，只抽取原 projected 及所需纯读取定义，按 REFERENCE 和 clearance 核六个归档。先由独立读者核 wire 摘要、局、席、本人调用序、原序及六列。C# 只收到匿名局键、图、起点和原候选数据。退出后 Python 才运行 projected，逐调用核局键、抽号和六列，逐位置核 binary64 位型。

24 局 624 请求 21,233 候选，位差 0。真实 K 取 11、20、30–35。仅一种 39 节点拓扑。手写 6 项正例、25 项预期拒绝，含空、强制、64/65、断开、六跳边界、换图复用房号与远端错边。第一次编译夹具 Reverse 重载冲突，显式 Enumerable.Reverse 后第二次编译通过，运行一个 BCL 进程。无实局或模型变更。

- 输入流 SHA256 `f2b1eaf73fc8c595abf3ad445fcf391340f2cacd1aa8f041cff31912bfe975d5`
- 按局、席、调用、抽号和列位型顺序汇总 SHA256 `3f98e9158cac064b7677e65d2539e2390976549098bc06562152acd824321967`
- ids 与 links 规范摘要 `3bfded788319d067cc50fb1cf5355ac6ea5c2a70b11c36264534c09859bcb954`
