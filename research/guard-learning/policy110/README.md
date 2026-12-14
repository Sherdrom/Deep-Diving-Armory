# 第 110 轮工程 · 六列候选残差策略头

**合成验证通过。** 同一个预封的 109 决策请求，初代 C# 贪心选择下标 0，末代选择下标 1。一次断点复核与连续训练的 44 个文件逐字节相同。仅核验从合成整局反馈到实际 C# 选项的变化。未运行游戏、旧局训练、联赛或部署，不支持真实胜率结论。

第 109 轮长期包 SHA-256 为 `7b4b4bd9806330367f4d970a404a8afce618252b61033db7f1d9e3b169c9a012`。已比对原策略、Policy.cs 和 Single.cs。工程清单 `918051bc…` 与 STOP 保留。未改动 109 入口或监督器。恢复原生运行前仍需单独处理异常信号后的无上限等待风险。

## 如何只读复核

在库外证据包解包根执行。核验不需要 .NET、游戏、仓库、外部依赖或新训练。Python 审计钩子拒绝子进程、网络和写入。[核验器](verify.py)读已存的 C# 回执，重算选择、概率、一次终局、独立雅可比及每步参数方程，核对父链和复核文件。反例检查结果封存在 preflight/tests.json，负例构造见 [tests.py](tests.py)。

```sh
sh verify.sh | cmp - receipt.json
shasum -a 256 freeze.json receipt.json primary/model-8.json primary/state-8.json
```

| 文件 | SHA-256 |
|---|---|
| freeze.json | `fb5668ead217730712b2a1e68f72381aad118c6d318487dbd66a14327f9823e1` |
| receipt.json | `e01bed9357ac39b51cd03dc696ebd5246e18f076fac999b6b090568404b64d91` |
| probe109/policy.json | `3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754` |
| primary/model-0.json | `46fc217cf5767035ccaa8b15d95645df32f81625eeba078ab434aa91bd66c85f` |
| primary/model-8.json | `845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6` |
| primary/state-4.json | `dc0df402c0ff3574cf84b0b2ebf8a399dc7b3c08a235990370dffcf1fdf8ff37` |
| primary/state-8.json | `46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9` |

## 调用与复载

[Residual.cs](Residual.cs) 与未修改的 [109 Policy.cs](../probe109/Policy.cs) 一起编译。已用 .NET 8 引用程序集做纯库编译，实际执行的是 .NET 11 纯控制台夹具。没有引用引擎。109 旧加载器只接受 ordered-six/1，接入新版需显式选择 DecisionPort。本轮没有把新文件直接交给旧加载器。

```csharp
var model = new Residual(modelBytes, trustedSha256);
var port = new DecisionPort(model, original109Bytes, game);
var receipt = port.Choose(wire, seat, seq, frame, origin, legal, mask, counter);
int selected = receipt.index;
```

- 每局一个 port，复用原 Port.Ask 和 Port.Consume 校验封包、席、帧、合法顺序与一次性票据。109 原生请求没有行屏蔽时传全 true。出现非法输入即弃用会话。外部负责抽数游标，贪心传 null，抽样传单调非负计数器并保存回执。Fixture.cs 从标准输入接收 JSON 行，字段见 task.request。仅分席和审计层读 ID、时钟、顺序与绑定。模型只接收 K×6 数值和 K 个布尔行标志。
- 六列顺序为 own_age24、received_age24、reservation_age5、inverse_hops、neighbor_age24、degree5。取值须有限且在 [0,1]，第四列为 1 至 6 的倒数，第六列为 0.2 的正整数倍至 1。K 从 0 至 64。每行均校验，拒绝缺列或缺测。非空全屏蔽拒绝。屏蔽项概率严格为零，动作下标指向原序列。空集下标 −1、目标 0、概率 0，不参与训练。仅剩一个可选项时概率 1。贪心同分取首个。对同值候选，换序能改变首项身份，无法恢复 N 的私有破平。
- 独立数据文件 ordered-six-residual/1 仅含 schema、base、parent、step、theta。保留原点积，另加共享的 6→8 tanh→1 标量。theta 前 56 项按 8 组各 6 个输入权和 1 个偏置排列，末 8 项为输出权，初始全零。初始化由固定 SHA-256 序列和对角项决定。父摘要从原文件字节开始，每代指向上一份导出的 JSON 字节。策略不含可执行代码或优化器。
- 抽样使用温度 1 的掩码 softmax，严格小于累计概率上界时命中。sample/110/计数器 的 SHA-256 前 52 位按区间中点映射。回执记录 ticket、策略及掩码摘要、计数器、实际抽数、原版选项、动作、目标及行为概率。evaluation.probabilities 保留抽样分布，贪心非空时行为概率另记为 1。训练端逐步重算并拒绝错绑定、旧概率不符或状态错配。
- CPU 端 [head.py](head.py) 的 start、restore、update 和 write 支持初始化、凭外部摘要复载、按局加训和另存模型。检查点 six-checkpoint/1 保存模型及摘要、上个检查点摘要、步数、优化器、动量、种子和下一抽数。更新参数为完整批次与核验函数，后者负责核真行为并只返回决策序列和一次局末回报。[task.py](task.py) 的 verify_episode 仅用于本轮预封合成任务。没有定义真实胜负到训练回报的迁移。

## 账单与证据

- 唯一种子 110。10 个命名输入，按矩阵及掩码去重为 9 种，6 种不同行。2 个任务固定为 2 或 3 步，K 最大 64。开发预检及冻结预检使用相同的 20 份合法调用和 23 类负例，结果逐字节相同。按不同请求保守计入 160 个正式决策、20 个检查请求和 23 类拒绝样本，至多 203 个，低于 256。差分复用已有观测。预检没有优化。
- 正式 8 次更新，每次 8 局，共 64 个终局、160 次 C# 在策略抽样。末端只比较所选第 2、3 列之和与 1.25×局长。成功 40、失败 24，原记录全保留。首批 games-0.json 的序号 0 为失败，5 为成功。每局仅贡献一次带符号的对数概率梯度和，再按局取均值。学习率 0.24、动量 0.5。前两步输出权变化 8/8、隐层 0/56，末代输出权变化 8/8、隐层 56/56，原六项全程冻结。
- 正式另有初末各 20 个检查请求。唯一复核重复相同 8 步、64 局、160 个抽数和 40 个检查请求，第 4 步游标 80 处保存，由新 Python 进程复载并完成后四步。完整复核没有增加不同输入。正式主跑耗时约 0.516 秒，含复核约 1.107 秒，不含编译、预检及末次只读核验。见 finish.json。
- 在 primary/evaluation-0.json 与 evaluation-8.json 的第一个元素，两个 ticket.binding 均为 `c6700181395173d65374919cb9437d1137c74997956f6de75db11b8a873df5ad`。原版下标始终为 0。初代两项分数约 3.30、3.20，末代约 1.24176、5.69876。实际 C# 贪心由 0 改为 1，合法目标由 10 改为 11。数值只是合成标识。下标 8 和 10 两个同值换序检查在初代均返回首项，目标分别为 10、11。
- 主跑独立核算最大分数差 0，概率差 1.11×10⁻¹⁶，容差 2×10⁻¹²。64 项中心差分最大绝对误差 1.70×10⁻¹¹。版本、权重、掩码、错席、动作、旧概率、抽数及断点等 23 类反例均拒绝。各批行为原件见 actions-N.json，整局和唯一反馈见 games-N.json，梯度和前后摘要见 update-N.json。第 N 步模型、检查点分别为 model-N.json、state-N.json。

## 复现命令与文件

本轮正式预算已用完。以下仅记录另行授权后从本目录运行的入口。需要 Python 3.9、已缓存的 .NET 8 引用程序集及本机 .NET SDK 11.0.101。使用新私有目录。freeze 编译、预检并封存源码。official 从快照启动主跑及唯一续训复核，已有尝试或 STOP 时拒绝重入。

```sh
T=$(mktemp -d /private/tmp/dda-h110.XXXXXXXX)
F=$(python3 -I -B run.py freeze "$T")
python3 -I -B "$T/package/policy110/run.py" official "$T" "$F"
(cd "$T/package" && python3 -I -B policy110/verify.py | cmp - receipt.json)
```

本目录仅交付 CONTRACT.md、README.md、Residual.cs、Fixture.cs、head.py、task.py、client.py、run.py、tests.py、verify.py。原始选择、回报、模型、检查点及冻结源码快照均在库外。未操作共享交接、验证目录、旧代码或 Git。
