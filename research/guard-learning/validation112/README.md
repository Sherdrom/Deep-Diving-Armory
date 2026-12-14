# 112-V.1　从双席整局反馈到一次更新前的验算基准

**PASS_SYNTHETIC_ONLY**。只给固定行为策略下的梯度与下一抽数，未执行优化器，未产生权重、实局、模拟游戏或训练许可。反馈、签收、实发与送达都是手写的接口夹具，不能证明引擎行为或原生资格。未调用 C#、原训练器或工作树中的工程实现。

## 输入与复核

基准版本为 `whole-return-oracle/112-V.1`，代码基准为 `0912ba9853856331891727ff795d4d21b946ba08` 指定的 110 与必要 109 接口。直接取已固定的 policy110-20261214-8FdRtjJx.zip 内源码、收据、十种公开矩阵和末态。成员摘要见 design.json。未访问在写文件或操作 Git。

- ZIP SHA-256 为 `0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996`。
- 行为模型为 `845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6`。state-8 为 `46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9`，对应 finish.final。110 收据的 checkpoint 是第 4 步续训点，不能代替末态。
- 比对外部包摘要后解压，在包目录仅运行以下前两行即可只读验存证。第三行供将来检查工程端输出，文件必须遵守 expected.json 完整结构。只读工具不生成票据或梯度，不需要原 ZIP。

```sh
shasum -a 256 -c SHA256SUMS
python3 -I -B inspect112.py
python3 -I -B inspect112.py --candidate /absolute/path/to/engineering-vector.json
```

原作业顺序为 vectors.py、reference.py、review.py，每条命令为 `python3 -I -B 脚本名 新建库外目录 [原ZIP路径]`。已耗用一次主核和一次独立复核，归档后无需重跑。输入与输出均为 UTF-8 JSON，仅字符串键，禁止重复键和非有限数。新文件独占写入，数值对照在两边落盘之后，首差写入 receipt.firstDifference。

## 交付接口

- `input.json` 给出 schema、state、policy、start 和按序 games。每个 episode 有 events 及唯一 terminal。只有 complete、accepted、episode 与时间一致的整局才允许核算，终局只给一次 reward ∈ {−1,+1}。拒收截断或缺证。这里的 accepted 仅属于夹具。正负由夹具预定，不从所选项反推。
- sample.request.wire 绑定 context 和 route-descriptor/1 原序 rows，索引从 0 开始。只有六维 values 和布尔 mask 入模。输出 output 含签名所需的 ticket、policy、maskHash、counter、draw、index、target、probability、legacy 和 evaluation。ticket 的 binding 为 wire UTF-8 的 SHA-256，唯一消费。角色内 call 每次新请求加一，空集保留 seq，跨角色同帧按数组顺序。新局重置席位计数，全批公用游标。sample/110/十进制计数器的 SHA-256 前 52 位按原中点法抽样。抽样次序和整数必须精确相符。
- 每个 sample 均 consumed，空集 index=−1、target=0、概率 0，强制项概率 1，二者占游标且零梯度。全屏蔽的非空矩阵不属于空集。issued 为独立的发出标志，空集为 null。cache 只按原 binding 恢复并取得本席执行序号，delivery 仅表示该席已收到所引回执，均不再抽样。没有 delivery 只说明未记录送达。每个多选只要被消费就计入，包括未实发者。
- `components.json` 按 counter 和 binding 给每个请求的 64 项 ∇logπ。`expected.json` 按局给 signed 与固定动作反号的 opposite，full.gradient 为每局 R×Σ∇logπ 的局均值。64 维顺序为 8 组各 6 权重和 1 偏置，再接 8 读出权重，手写底分不参与求导。noSignal 使用末两条的同一段原件，未重采样。无信号时保留抽数进度并显式 SKIP_NO_SIGNAL，不让残留动量产生被误认作反馈的更新。
- `independent.json` 与 `numeric.json` 为 52 位十进制独立前向、成对雅可比差、固定动作双侧中心差分和逐请求分量。容差 2×10⁻¹²，差分步长 10⁻⁵，最大绝对误差须严格小于 10⁻⁸。design.failures 中每项为拒因、斜线字段路径、替换值或 copy/delete 操作。negatives.json 保留 24 个变体的摘要和实际拒因。错例验证的是固定输入契约，不代替未来工程端拒错测试。

|序列|共享回报|游标区间，右端不含|空 / 强制 / 多选|实发 / 未发|送达 / 缓存|
|---|---:|---|---|---|---|
|long|+1|160–172|1 / 2 / 9|8 / 3|2 / 1|
|short|−1|172–175|1 / 0 / 2|1 / 1|1 / 0|
|forced|+1|175–179|1 / 3 / 0|2 / 1|0 / 0|
|quiet|−1|179–179|0 / 0 / 0|0 / 0|0 / 0|

例子中 h0 的 160 为空、162 为原下标 1，两者同为 seq 1，之间 161 属于 h1。缓存恢复占 h0 的 seq 3，不取抽数。166 为 h0 的 seq 4，虽未发出仍计梯度。四局分母 4，末两局单列分母 2。空集和强制项的游标影响不可用压缩梯度列表替代。

## 冻结版能力边界

110 的 Residual.Evaluate、DecisionPort.Choose 与 109 Port 可表达变长候选、合法掩码、空集、单项、双席顺序和消费票据，抽数计数器由外部提供。head.log_gradient 要求合法动作，空集不能调用。head.update 支持每局 1–6 个合法项、一次整局回报、按局平均，游标只按梯度项数递增。task.verify_episode 固定合成任务和席位，不能直接收这里的双席事件。长局、零决定局、空集额外抽数、全批无信号时的动量隔离及真实签收均需另验。此基准没有截断、拆局或用伪动作凑长度。它只供独立比对，未改动这些入口。
