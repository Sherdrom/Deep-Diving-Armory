# 可选第七列 · .NET 离线前向

仓库根运行 `python3 -I -B -S research/guard-learning/route_context_cpu/check.py`。
沿用本机 ResearchArchives、Roslyn 11.0.101、net8.0 引用包 8.0.34 和 .NET 11。单线程编译到私有临时目录，退出清理。无游戏、调度器、网络或正式更新依赖。

## 接口与可信边界

同程序集编入 `RouteContextCpu.cs`、原 `policy110/Residual.cs` 和 `probe109/Policy.cs`。后两者提供旧六列核心及编译依赖。需要从图取列时另编入 `route_context_port/RouteContextPort.cs`，放在前向函数之外。

```csharp
var cpu = new RouteContextCpu(snapshot, branchSha, checkpointSha, modelSha);
var result = cpu.Evaluate(rows, mask, reach, draw);
```

- 调用方先在 Python 核发布来源、完整父状态、分支履历和 `branch.restore`，独立传入三个可信 SHA-256。snapshot 是 `head.encode` 的规范分支字节，包含末尾 LF。C# 校验原字节、嵌套父状态及模型、版本、张量形状与范围、初始参数。它不负责签发、审查优化来源或确认许可。检查程序在内存生成的示例摘要只作一致性检查。
- 模型只收原序 K×6、布尔掩码和可选 K 个 (0,1] 数值。调用方负责同局图、顺序、票据与抽数绑定。仅 null 表示缺列。零输出及缺列直接返回原 Residual.Evaluate 结果，仍校验所有已提供输入。激活分支用原分数加 7→宽度→1 的 tanh 残差，保持首个最大值，按 Python 的补偿求和比较概率前缀。
- draw 为 null 时贪心，否则使用给定的 [0,1) 抽数。空集下标 −1、行为概率 0，非空全掩蔽拒绝。无内部抽数或状态写回。

## 核对结果

固定已发布第 95 步，父状态 `13b5d65c7c5e91d0e2ec44fca10285efedff105e33d5777b1eecac9e95192525`，模型 `5bdc027f6b356d643c8874ad700537a1cacaa12b506b1679d863611b276fbf4c`。只有原 hand_update 手写二选一示例作六次扩展分支更新。封存请求不参与更新。四份分支依次是初始宽 8、初始加宽 16、示例后宽 8、示例后加宽 16。

C# 从封存开局图计算列，Python 以原 projected 独立核对。24 局 624 请求、21,233 位置，另 14 个手写输入，覆盖 K=0/1/64、掩码、平分临界抽数和缺列。每例核两宽度初始、示例后缺列、示例后带列六种组合。C# 内部先逐项严格比较回退与旧版、加宽与原宽，再回传两组结果。3,828 次跨语言比较的分数最大绝对差为 0，概率最大绝对差 1.388e−16，限值 2e−12，贪心和抽选下标均无差异。另 47 项预期拒绝。示例在相同抽数 0.49999999999999994 下由 0 选到 1。

结果流规范摘要 `429164d34cae938002a1188900d78ab5effaec7d10d2bf0ac7b61e9de3c19afb`。旧 C# 的普通累加与 Python 的 math.fsum 存在舍入差，未证明所有人为构造的临界抽数跨平台完全相同。封存开局图不能证明实机各拍的完整拓扑一致。未接入原生流程，未评价策略强弱。
