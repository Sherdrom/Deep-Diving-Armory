# 第 20 波中断窗口只读核验

仅适用于计划 `2d4891e156208aaa312caf48aa60e7a3cdc843de3514b35dd30f389057af9ae2` 的 w020。脚本只用 Python 标准库，直接读冻结数据，不导入被审代码，不运行引擎、优化器或调度器，不写游标、锁、检查点或许可。没有检查正在开发的隔离实现。

在此目录运行：

```sh
set -o pipefail
python3 -I -B -S test_audit.py -v
python3 -I -B -S audit.py /private/tmp/dda-resident.bvKuVF6O/w020 | shasum -a 256
python3 -I -B -S audit.py --check-live | shasum -a 256
```

去掉管道查看 JSON。默认也指向该目录，允许只读原字节副本。两种输出 SHA-256 依次为 `a6903009eac5760f0943b6b1e1781583b9b3d7cd51f9af9ade87876de92a2160`、`6639a20b8d08c51914f1cabf1044b4d8facc1b05580ffa71dadb17ce07967d08`。默认只核波内证据，external 为空。第二种附加核对长期库的第 259 批发布凭据、本波前态、保留标记及两对锁，要求外层仍是当时 FAILED 快照。后续若外层已转入隔离或目录已移除，现场核验应拒绝，勿重建旧锁。输出 status=FAILED 是被审波的状态；工具遇到不匹配退出非零。

## 最小退号边界

以下使用原始 JSONL 的一基行号。第 260 对两席组所在进程 A/B 从 7471 按槽分配，各 19/17 张确认票，空号 7506、7508，临时子版第 134 步的起点 7509。第 261 对 A/B 各 17/19 张，最后确认号为 7541/7546。四局共确认 72 个抽号。无重采、无从空白帧补票。

- B 的 `output/b/capture/events.jsonl` 第 20798–20799 行是最后 proposal 和 choice，4726 帧、h0、执行号 11，抽号 7546。对应 runtime 第 18200–18201 行输入与排名，末行 18775 是 4864 帧 actions 闭合。第 21440 行是 5040 帧裁判采样，第 21462 行是 5051 帧 motion，无第二局终点及 gate1。任务推进、动作闭合、抽号是三个独立边界。
- `pending/projected/HotPolicy.cs:36–44` 先按 start + 2 × ordinal + slot 取号并 Draw，随后才调用 emit。`Entry.cs:333–343` 和 `Life.cs:45–48` 表明发布 proposal 时才写 life_request；`Entry.cs:49–50` 为同步追加。`Resident.cs:47–61` 只有 Choose 返回后才在 choice 处增加同局共享 Count。双方角色共享一个 ordinal，每次返回前不跨过下一号。
- 在冻结同步路径、进程被杀且日志是无缺口追加前缀的范围内，最坏情况是 B 已算第 20 个号但未来得及写 life_request。其值为 7509 + 2 × 19 + 1 = **7548**。若又取 7550，必先有 7548 对应的 proposal 写入并返回。当前 B 侧完整三联票恰为 19 张，末尾无半行。上游没有另一个可独立证明每次 Draw 前持久化的授权账，不能靠最后一个 actions 较早来排除这种切点。此处不声称 7548 实际发生。若另有日志回滚、存储丢失或非此实现，单步界限不适用。
- 可见并集之后的原边界 7547 会让下一对 B 首抽重用 7548。对**整波末端**多退一个成对步长即可，最小安全下一号 **7549**。隔离半开区间 [7471,7549) 共 78 个位置，分成 72 个实证、1 个可能号 7548 与 5 个纯跳号 7506、7508、7543、7545、7547。不要把 7548 作为实测消费或样本。一般式为 start + 2 × max(nᵢ + uᵢ)，其中 nᵢ 是完整有序票数，uᵢ 仅在有上述单步证明的中断槽取 1。错序、半票、断链一律先拒收。

## 首差、临时更新和回收

- A 第二局 2397 帧两席死亡，2400 帧终点，events 第 16073 行。第 16083 行 isolated 最早应空而未空，仅 coroutines=1；第 16088 行 clear_check 同值。两个桥表均空。第 16091 行 retention.after 尚有 5 个弱引用为真，不能据此断定协程持有它们。`pending/source/audit122.py:54` 先查 isolated，按第 29 行的 active tables 拒绝。第 16092 行 round_end 和 gate1 只是待核前缀，没有 ack/decision1。first.json 中进程首局标识不能用作失败局键。
- 波内第一对两份 decision0 与 input、consumption、metrics、child、下一对 packet1 一致，第 133→134 步只在波内临时发生。子状态 `49bd576d4df63c270c1c5b7613dfd54e46697efc8929a7662867d93c72e484fb`。验证身份、64 项形状和传递，不重算优化。第二对仅有 window/reservation，无配对输入、消费凭据或子版。原父为第 259 批第 133 步、7471，状态 `140d1cae6ff0d5955ab7c50d429fa5d2be3b46da868a9cd97ac072303f77f0c7`。原外层第 19 波后未发布，本波 admitted=0。第 260 对五枚预留及一枚更新标记、第 261 对五枚预留、两条 scheduler-claims 均逐字节核过，第二对无更新标记。内外 in-flight 均保留。
- A/B PID 697/758，故障分别为 active tables、cancelled。两次均为 KILL 后 wait4 回收，exit=-9。资源哈希链第 1496、1497 行为 wait4.peak；observed、boundary、finish 交叉核对两次缺席、指纹及专属副本删除。用户态加系统态分别 61.983393、60.106909 CPU 秒，总计 122.090302 CPU 秒，不能替代墙钟或证明全机负载。只证明原工作进程退出，不表示局内清场合格。
