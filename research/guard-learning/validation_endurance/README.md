# 长窗口产能与放行边界独立复核

在仓库根目录运行。只用 Python 3.9+ 标准库。给出已封存 ZIP、评审独立固定的 SHA-256 和每进程局数。程序只向 stdout 打印 JSON，不解压、不导入归档代码、不重做更新、不发证。遇首差，stderr 输出 `BLOCKED` 和定位，返回码 1。**原归档的独立全量复读仍是签收依据**，这个工具补充复核时间、原始字节、隔离和私有接续。

## 新包

```sh
python3 -I -B -S research/guard-learning/validation_endurance/audit.py \
  "$ZIP" --sha256 "$PIN" --cap 20 \
  --schema endurance/1 --status PASS_PRIVATE_ENDURANCE --scope isolated-endurance \
  --work-seconds "$WORK" --elapsed-seconds "$ELAPSED"
```

- `--cap` 指每个槽的局数，20 为 40 局 20 对。降级试验改为 10 或 5。上述三个字符串是这三档的默认值，若有新规范，只传评审已钉住的预期值。不能从待验包反推批准。4 是旧包模式，默认 `long-wave/1`、`PASS_PRIVATE_LONG_WAVE`、`isolated-long-wave`。
- `WORK` 为同一外部计时器记录的草案、准备、检查、执行、封包、独立解包复读六条命令各自用时之和（秒）。`ELAPSED` 为第一条起点至最后一条结束的同源墙钟秒，包含工具和人工等待。两者是操作者提供的测量，程序只能检查边界和大小关系。未取得时去掉对应参数，缺测显示 null。不要把本诊断时间重复计入原六段，也不要跨进程相减不共起点的时钟。
- 默认输出逐对和逐槽明细。加 `--compact` 仅省略 `pairs`，仍做同样核验。工具不接受在写目录、散件或自动找最新文件。内部路径从 `evidence/run/` 和 `evidence/receipt.json` 读取。

## 输出口径

1. `rates.window` 来自窗口单调起止，`rates.run` 来自 complete，`rates.work`、`rates.elapsed` 用外部时间。`firstBind_s + cycles.seconds + lastBoundaryToWindowEnd_s` 等于窗口秒。与旧报告复算末段时用 `afterLastAdvance_s`，其中已包含末对清场、放行至 final 的部分，勿重复相加。
2. `pairs` 按 **1 起**编号。每对从最早 binding 到下一对最早 binding，最后一对至两槽较晚 final。均不含冷启和进程退出段。两槽并行的时间在 `stages_s` 只算一次，按布置、同时/单独推进、推进间空隙、末终点至双槽 retention、至双 offer、至双 ack 及边界余量划分。若慢槽 ack 晚于快槽下一次绑定，重叠单列 `ackOverlapNext_s`。槽内 mapLoad 包含于 setup，scriptUnload 包含于 clear，`commit_s` 是调度端 sealed 至 ended，不能再加到窗口。
3. `first5`、`last5` 均为最多 5 对的上述局间计时，给总帧、提前终止、多选、有效数、速率和逐槽堆、RSS、阶段合计。两段共用的对数见 `sharedPairs`，4/5 档不是两份独立样本。应同时看帧/秒、决策/小时和清场拖尾，不能由早终或短窗口推断持续吞吐。采样合计峰从 host.account 重算，wait4 的两槽峰和不意味着同时达到。
4. 每对 `start/next/used/retired` 按私有起点 b、槽 i 的 b+2k+i 和 b+2×max(n₀,n₁) 复核。核原始抽数、逆 CDF、按席新请求与调用序号、候选顺序、回调与闭合、首次 previous 清空。新票包括已消费未再送达和截尾，缓存/恢复另计。`valid` 只数多选、实发、非截尾。私有信号沿用至少一张多选，无多选报 NO_SIGNAL，缺更新报 NO_UPDATE，均拒收；未宣称每张多选有非零梯度。
5. 核第 219 步原父和仅游标不同的私有起点，核两槽同代、原决策与批输入、reservation、consumed、metrics、child 和下一次加载的摘要及步号。每次放行核 gate 原字节、prefix、release、decision、ack、监护样本及双槽会合。监护进程号牌沿用本槽第一局，当前局以独立的 gate、episode、packet、job 和 slot 绑定。清场核活动表、订阅、脚本计时器、协程、旧引用和逐轮 11 类跟踪表，退出核各自 PID 和副本回收记录。仅验证包内可见证据，不重新检查主机进程，不保证没被观测到的对象已释放。
6. 外钉校验后，逐槽每条主流及对应旁表仅前向解码一遍。每局 `slots.a/b.cuts.events/runtime` 给 `before/end` 的累计行数、累计字节数、完整 SHA 和新增量。按原始字节含 LF 计算，禁止 JSON 重排代替。清场会合在 retention，events 放行切在紧随的 round_end，第一段含 boot，下一段从上次 ack 起。runtime 按局内 ordinal 从 1 连续至 positions，身份由 starts 校验。最后一次放行后的尾行在 `workers.*.streams` 单独核对，未计作闸口输入。
7. 新版每张 `prefix{i}.json` 必须有 `delta.events/runtime`，逐次核 `[start,end)`、`first`（此前行数，首段 0）、`rows` 和原完整前缀摘要。旧版无小票时只报告重建值，`deltaReceipts=0`。本地从最终 ZIP 可确认前缀与当时存证一致，无法探知历史中途改写又恢复的字节。
8. `work.events/runtime/both` 分别列每道闸口若从头读至本次边界的累计行/字节与只解码新增段的行/字节。差额只计一次闸口遍历模型，不含旁表、重复的其他核验、哈希读取、封包、退出收件及原全量复读。行数差不能直接换算节省秒数。没有重算网络、优化器、死亡裁判或授权真实性，必须另核原包收据。

## 已验证的旧包

```sh
Z="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
python3 -I -B -S research/guard-learning/validation_endurance/audit.py \
  "$Z/resident-four-20261215-lw133b9a545cfa.zip" --cap 4 \
  --sha256 8704c497fd9d7c8f1a42e04b0b20b46c0f8295e82b4f9e75bd7a4fdff692ef01 \
  --work-seconds 182.854643 --elapsed-seconds 236.313961 --compact
python3 -I -B -S research/guard-learning/validation_endurance/test_audit.py -v
```

旧包对照结果为 41190 帧、163 次消费、55 个退役号、158 次旧有效决定、6 次跨局换版，私有第 219→223 步。窗口 132.844 秒，外部工作口径 157.50 局/小时，含等待 121.87 局/小时。原始收据为 `2cea7db6fe90a674d9b09c8915897ccabcaebe731d5f7d8ec952b402843bc55f`。

|放行前范围|原前缀累计行|新增行|重复行|
|---|---:|---:|---:|
|events|205320|84720|120600|
|runtime|136918|72915|64003|
|合计|342238|157635|184603|

`test_audit.py` 使用手写字节流、边界样例和上述旧包。旧包不在本机时该项显式跳过。两位数、缺失和错位小票用合成例覆盖。

## 端到端比较

完整运行、首差、时间和库外包见[试验结果](RESULT.md)。`compare.py` 只接受独立读者核过的完整波次，读取目录中的 `clock.json`、`audit.json`、`gate-abba.jsonl`。检查六段工时与总墙钟、每局增量小票数、五对一组的计时分解及历史对照顺序。原始 ZIP 校验和签收仍按上面的步骤执行。

```sh
D=research/guard-learning/validation_endurance
python3 -I -B -S "$D/test_measures.py" -v
python3 -I -B -S "$D/compare.py" "$CLOCK_EVIDENCE" | cmp - "$CLOCK_EVIDENCE/compare.json"
```

`test_measures.py` 另用已核过的十对和二十对计时包作回归。缺包时只跳过相应回归。测试缺段、重复计时、逆时、错读者顺序、混用解释器、未签收、前缀不全、少一对和工时被改等情况。
