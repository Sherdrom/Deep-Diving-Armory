# C1/C2 双槽训练场景离线接线

只读 `train_openings` 的 a74e5e9d 版两份登记和清单，核本地静态艇文件与选路源码。无启动器、授权、锁、优化或写回。预览和合成读回永久没有训练资格。

## 复核

从仓库根运行。仅需 Python 3.9 标准库，串行执行，输出到终端。

```sh
cd research/guard-learning/train_layout_adapter
python3 -I -B -S test_layout.py -v
python3 -I -B -S test_layout.py --demo
```

演示用内存模板、模拟清单、两个手写假检查点及四段手写事件。原模板规范摘要须等于 `native_eval/evalspec.TEMPLATE`。演示的 `checked.projection` 应为 `fad144f5c144a2df3767ea02cf1c43cb25a10d7e98b196f40ff4f6205d5f35a0`。该值仅适用于演示身份 MockOnly/w001。开发初次测试发现手写 ranks 缺内层 frame，已修夹具，读者仍核内外帧。

每对按登记先长后短分配到 a、b，同进程下一局切换艇和房间。暂定这种顺序以覆盖两槽换图，不代表训练课程或经批准的顺序。

|批内序号|槽 a / 0|槽 b / 1|艇型|舱数 / 选路节点 / 无向边 / 最大 K|
|---|---|---|---|---|
|0 · C1|220042，62 → 63 → 61|221470，63 → 30|BeaconStation|13 / 13 / 12 / 12|
|1 · C2|230282，302 → 134 → 135|230766，136 → 124|BeaconStation|9 / 8 / 7 / 7|

## 可复用接口

```python
import layout
expected = layout.project(template, engine, nonce, wave, layout.approved_pairs())
lane = expected["lanes"]["a"]
assignments, deployments = lane["assignments"], lane["jobs"]
projected_source = layout.project_entry(entry_cs)
one = layout.check_round(expected, index, slot, cp, packet, events, raw)
all_four = layout.review(template, engine, nonce, wave, submitted, checkpoints, batches)
```

- `template` 是已验 27255 单作业字典，仅继承 N8 档位、角色、构建、单命及 Sandbox 契约。只收四个完整候选，要求字段、类型、顺序全部一致。外部受信 `engine` 为相对路径到 SHA-256 的映射，至少匹配 DDA 和两艘艇。nonce 为 8 位字母数字，wave 如 w001。不同窗口的唯一性由原调度器保证。
- `deployments` 对应每工人的 jobs.json，`assignments` 对应 plan.jobs。N 是原组队协议，行为来源仍为 L、hot/1。两份作业同步替换关卡键、艇路径、摘要、开局键、房号、几何和身份。进程参数与图编号不进入六列。预览没有可启动的 plan 或 permit。
- `project_entry` 仅返回文本。对未来私有 Entry.cs 按部署次序匹配 profile，并在布置前采集艇型、IdOffset 和全部主艇舱室矩形。按本地引擎源 Submarine.cs 的 16 单位网格居中，去除 HiddenSubPosition。两艇源实体 ID 连续且从 1 起，偏移不为 1 即停，禁止把错房静默改号。本轮只在 probe108/Probe.cs 的同源锚上测文本投影。
- `check_round` 只接由独立输入重建的 expected。切片沿用 audit122 的 binding 至 round_end 和本局 runtime，另传已核的对应批父状态及 packet。核首次全员到房、至少 180 帧布置后的复查、starts 和零帧 life_motion。+70、+30、−100 是命令偏移，原生按 Path 点选位并限幅。首次齐备与开局可不同，开局三流须同房、落在对应舱内且坐标相差不超过 2。未记录队列回调瞬间的坐标。
- `review` 从登记重建预览并核提交值。checkpoints 按批，batches 按 [批][槽]，元素为 {packet, events, raw}。允许两局实体数值 ID 重用、零新选。按局、PID、槽、序号、岗位、票据和首张回执隔离。每次新选按原 hot.check 复核六列、掩码、抽数和实际目标。仅第 4、6 列由图独立重建，其余四列沿用个人流。C2 的 123 在艇内但无有效 Path 点，不能插入 HunterPatrol.Map，Links 是索引。测试另取原 107 bound 与 121 score_check 两个纯函数，核四份注册与全部 21 个起舱，和独立全对最短路交叉比对。

## 待接入的冻结边界

1. resident/bootstrap.py 仍可核旧模板。未来由 scheduler/series.py 将写死的 scenario=27255 和批名换成显式登记、批序及槽位绑定，hotcheck/lease.py 的批名同步。需扩展 source_pin、外层审阅和冻结材料，含适配源码及实际投影，保留原授权和防重检查。不得将现有 27255 计划直接改标。
2. 在 hotcheck/prepare.py 派生 resident/build.worker_plans 时，用上述两个向量替代循环复制旧首项，并替换单一 o.scenario，在产生原 Trust 摘要前完成。私有 Entry.cs 投影须在编译前完成。旧 boundary.jobs 经 hotcheck.readers 仍锁 seed 27255，应改为核整列外部指定的场景和完整作业。protocol.check 仍要核原签发、部署、工人和冻结。
3. 原 probe121/review121.engine 经 probe122 投影的 decode 仍比较 W 的完整 job 和历史出生坐标。新分支须以逐局重建的 job、实际艇摘要及上述出生交叉证据替换这两项。把 check_round 接在 audit122.inspect_round 本局签收前，并在 hotcheck/review.py 同步重建。原身份、原 N 分数、执行与回执、单命首终点、清场、双槽汇合、父子链和原始账本校验均须保留。本模块只补场景核对。
4. 本地 NetLobbyScreen.SelectedSub、GameSession.StartRound 与 Probe.Reset 的源码路径可显式选艇，未见要求 Wreck 的分支。没有读取实际部署树、旧档或运行记录。未核实两艇在私有清单中的存在、实装编译、实际偏移与房号、出生、角色和动态图、跨局回收或可通行性。任何不符均拒收，不能据此声称已跑通新图或改善泛化。
