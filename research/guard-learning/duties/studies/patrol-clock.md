# 按实际到舱时间和实收报告校准巡舱

## 采集前的约定

使用已经发布的 Mac 专服和两张原有任务图。先用旧的八局拟合，接下来八局只检验。第一张图的出生舱改为 114、158，第二张改为 97、119。每张图各跑同舱和分舱，每种开局配对同频道和异频道，种子为 18160–18163。全程无对手，无客户端。每局完整推进 1,440 帧，沿用 54 个采样点。

旧记录中可判定的 33 段相邻舱指令里，14 段在两秒内采到抵达，另有 7 段在两秒后至四秒内、3 段在四秒后至六秒内采到抵达。其余 9 段在采到抵达前结束。按每两秒一步向上取整，对每次相邻舱指令抽一次完成时长及结果。中断时留在本舱重选。分布是半秒采样所见，可能漏掉短暂经过。用新八局判断“两秒内采到抵达”的概率预测，比较固定 1 和 14/33 的平均平方误差。未在观察窗内看到结局且不足两秒的末段排除。仅在新数据上减小误差才继续用这组时长。

双方仍在出生状态（同舱或异舱）期间，比较异频道能否收到至少一条报告。旧假设全部静默，另一种假设仅同舱允许通报。图上没有朝向和遮挡，不能推定每次同舱都能看见，保留两种情形。专服以接收者计数为准。另取两张图原分舱同频道开局各一次，第一帧后仅重建首位发件人的职责，第二帧再读对方收件增量。该专项不参加校准和验收。

地图筛选沿用四图训练、两图选模、六图迁移和两张小图的划分，重新取配对开局。所有方法用同一个移动时钟和通报条件，保留正式与手写对照。仍按[原筛选条件](itinerary.md)判定，未过线不替换游戏内策略。

## 原生专服试验前冻结的设置

冻结的六项选路权重 SHA-256 为 `c907decc9b476e59701845c876cb1ead4a2cabab159bbb1a8106c4b0dd32bf8e`。用同一份四舱选路代码编译独立 Mac 专服实验版。仅当原生感知和职责允许巡逻时选择下一站，收到可用的通报才更新同伴记忆。所有组使用同一实验 DLL、原有陪练和计分。游戏内移动由原生寻路完成，不给 NPC 注入训练器的时间样本。

先做开发筛选。五人哨站取 18368–18375，布局序号 57，两个精英使用与主动手写相同的巡逻职责，普通驻军保持原生行为。追猎取 18432–18447，覆盖两图、单人和双人、三种起始距离，保留手写追猎响应新鲜线索的职责。两类任务分别与主动手写、正式分工配对，同一开局内打乱三组顺序。合计 72 局，按开局分给四个隔离实例。哨站用 30 秒任务裁判，追猎用 90 秒主终点，30 秒只作中途读数。

仅当两个主终点均不低于主动手写且至少一个多赢一局时进入另一批新开局的独立验收。开发筛选不能代替采用标准。独立验收仍要求各项相对主动手写至少提高 10 个百分点，并通过预定的配对显著性检验。

## 采集速度与独立校准

串行采集使用 MCPHost 的标准调用。并发采集仅在专服已经暂停时将七个查询按两名角色分成四条和三条两批，上一批全部返回后才发下一批。启用前核对空大厅和进程归属，要求 `BAROTRAUMA_MCP_SERVER_URL` 设置为 `http://127.0.0.1:端口`，并与 `BAROTRAUMA_MCP_SERVER_PORT` 一致。两项均设置时命令行默认并发，也可指定 `--reader serial`、`--reader parallel` 或 `--reader verify`。核对模式轮换两种读取的顺序，对每个采样点的双人数据逐项比较。推进模拟、换局和清理仍串行执行。

[原型计时](../results/patrol/patrol-read-timing.csv)中，两局同帧对照的 108 个采样点完全一致。另用两图各一对开局交替测试顺序，单局 24 模拟秒、54 个采样点。串行平均用时 14.24 秒，并发 9.16 秒，均不含冷启动。单独比较读取部分为 6.00 和 1.78 秒，其余差异包括推进波动。这是无对手巡舱的计时，五人任务本来就用同一条命令读取多人状态，不能套用这一比例。

额外复验七条全部并发时，在第二张图的采样序号 23 发现第二名角色的 sight 为真，随后串行读取为假，其他字段相同。该次核对中止。原生窗户可见性判断可能读取共享的上一次射线命中位置，因此保留两次视线查询的先后顺序。不能仅据此确定那次差异的具体成因。[固定顺序后的八局同帧复验](../results/patrol/patrol-ordered-check.jsonl.gz)保留全部字段，432 个采样点均通过。每局串行读取平均 6.21 秒，并发 1.69 秒，读取用时减少 72.8%。本批每个采样点都读两次，整局用时不用于估算提速。该批另观察到 43 段移动、12 段在两秒内抵达，说明同一开局的多次原生执行会有波动。没有用本批替换首次验证集。移动拟合和通信计分均未用 sight 作为输入。

- [独立八局](../results/patrol/patrol-clock-validation.jsonl.gz)共 432 个采样点。八局实际用时合计 87.78 秒，其中开局和准备 42.16 秒，正式推进 23.66 秒，读取 12.96 秒，余下主要为退局。不含进程启动。
- 38 段可评估指令里，18 段采到抵达、6 段在两秒内采到抵达，另排除 4 个过短的末段。基于旧八局的 14/33 预测把平均平方误差从 0.8421 降至 0.2039。独立实测仅 15.79%，原估计仍偏快。第一张图为 6/18，第二张为 0/20。
- 异频道同舱开局在分开前分别收到 4 和 3 条；分舱开局在首次观察到同舱前均为零。按有无实收判别，完全静默预测对 2/4，同舱可报告预测对 4/4。
- [单帧专项](../results/patrol/patrol-startup.jsonl.gz)里，两个分舱同频道开局均为第一帧首位发送者计数 1、对方实收 0。接收者完成观察后重建首位发送者的职责，下一帧对方实收增加 1。与接收者舱图尚未初始化时提前返回相符。正式代码保持原样。

## 选路实验

每次相邻舱移动使用[已冻结的时长样本](../models/patrol-durations.json)。正数表示经过相应步数后抵达，负数表示过了相应步数后仍在原舱并重新选路。两名角色有独立的随机序列，各策略按角色和第几次出发配对。每步先结算双方移动，再判断可否通报。模拟第一帧首位发送者的消息未被第二人接收，之后在有通信条件时重报。真实通报最短间隔和短时视线变化无法由两秒步长完全表达。原先的每步必达、只用电台、首帧即互通作为回归条件，对全部 16,384 个配对开局逐一核对旧裁判的发现时刻。

四图训练八代，每代 24 组参数，每图 256 个开局。两张选模图每图 1,024 个开局。候选到舱后重新评估四步路线，只执行第一步。六张 replication 地图和两张小图（Dugong、deep_contract_room）各用 2,048 个开局，随机种子 1823701。使用已研究过的地图和新开局。下表为十步内发现标记的次数。

| 地图与人数 | 开局 | 主动手写 | 正式选舱 | 完整计划 | 仅下一舱 | 静默 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 六图单人 | 6144 | 1655 | 1593 | 1846 | 1846 | 1846 |
| 六图双人 | 6144 | 2017 | 2353 | 2823 | 2727 | 2436 |
| 小图单人 | 2048 | 775 | 744 | 793 | 793 | 793 |
| 小图双人 | 2048 | 904 | 1159 | 1282 | 1264 | 1132 |

[主结果](../results/patrol/patrol-clock-transfer.jsonl)中，单人相对手写和正式分别提高 3.11、4.12 个百分点，双人提高 13.12、7.65 个百分点。六图双人通台组完整通报独胜 416、仅报下一舱独胜 341。小图未回退。将异频道改为完全静默时，六图双人完整计划为 2,779，仍通过。两种情况只替换异频道双人开局，不能把两份结果相加。

作为额外的[敏感性检查](../results/patrol/patrol-clock-sensitivity.jsonl)，保留所有权重、地图和开局，仅用独立八局观察的较慢时长重放。单人相对手写只提高 2.75 个百分点；双人通台组完整计划独胜 222、仅报下一舱独胜 249。两项均未过线。该检查用到了校准验证集，不能视为另一轮独立验收。没有用它修改权重。

## 离线复算

在 duties 目录使用未禁用断言的 Python 3 和 .NET SDK，输出写入新的临时目录。每组 counts 的掩码位 1、2、4、8、16 分别代表手写、正式、完整计划、仅报下一舱、静默。local=false 的行只用于替换异频道双人组。

```sh
set -e
out=$(mktemp -d)
python3 -B -m unittest discover -p 'test_*.py'
python3 -B -m patrol.itinerary_native report results/patrol/patrol-startup.jsonl.gz --probe
python3 -B -m patrol.clock results/patrol/itinerary-native.jsonl.gz "$out/times.json" \
  --validation results/patrol/patrol-clock-validation.jsonl.gz --sensitivity-output "$out/slower.json" \
  --transfer results/patrol/patrol-clock-transfer.jsonl
cmp "$out/times.json" models/patrol-durations.json
python3 -B -m harness.maps "$out/maps.json"
dotnet build DutyTraining.csproj --disable-build-servers -m:1 -c Release -o "$out/bin" -p:NuGetAudit=false
export DOTNET_ROLL_FORWARD=Major
dotnet "$out/bin/DutyTraining.dll" clock-train "$out/maps.json" "$out/model.json" "$out/times.json"
cmp "$out/model.json" models/patrol-clock.json
dotnet "$out/bin/DutyTraining.dll" clock-test "$out/maps.json" "$out/model.json" "$out/times.json" > "$out/result.jsonl"
cmp "$out/result.jsonl" results/patrol/patrol-clock-transfer.jsonl
dotnet "$out/bin/DutyTraining.dll" clock-test "$out/maps.json" "$out/model.json" "$out/slower.json" > "$out/slower.jsonl"
cmp "$out/slower.jsonl" results/patrol/patrol-clock-sensitivity.jsonl
```

复采正式构建的安静巡舱时，在独立空专服副本的 duties 目录用 `python3 -B -m patrol.itinerary_native collect 新文件.jsonl --validation --reader parallel`。首帧专项改用 `--probe --reader verify`。两者均从关闭的隔离实例开始，结束后自动关服。正式构建、实验构建及各自的记录分开保存。

## 专服任务结果

[72 局专服归档](../archives/patrol-clock-native.zip)附逐局记录、重判脚本、计分结果、隔离副本脚本和实际使用的 Mac 实验 DLL。该实验在既有同档安保夹具的 controls、mirror 补丁上叠加[巡舱补丁](../patches/patrol-clock.patch)，只在空专服沙盒的指定职责启用。四个实例每个连续完成 18 局，合计实际历时 487.88 秒，包括冷启动和停服。所有实例的局内耗时相加为 1,534.35 秒，固定帧推进调用相加为 439.29 秒。实例间的完成时间不同，本批没有单实例全程对照，不能据此精确估算并行加速比。

| 开局 | 计时巡舱 | 正式分工 | 主动手写 |
| --- | ---: | ---: | ---: |
| 五人哨站，30 秒 | 4/8 | 4/8 | 4/8 |
| 追猎，30 秒中途读数 | 12/16 | 10/16 | 11/16 |
| 追猎，90 秒主终点 | 13/16 | 14/16 | 14/16 |

24 个开局内全部角色的初始装备均跨组配对。哨站组相对手写独胜 1、独负 1。追猎组独胜 2、独负 3，其中单人组 6/8 对 7/8，双人组 7/8 对 7/8。未达到开发筛选条件，不进入独立验收。本批不足以判定两个策略总体强弱，也不代表完整战役或真人体验。

追猎开局 18438 的候选在第 150 帧两人都进入 486 号舱，第 240 帧其中一人被采到在 153 号舱，随后直至 5,400 帧都未再采到换舱。其末次回执为 `dest=0 plans=333`。原图 deep_close_combat_4 的 153 号舱内有 9、10、11 三个路径点，链接都在本舱内。离线训练从至少有两个邻舱的节点出发，只沿图边推进，因此不能生成这类轨迹。仅凭半秒采样不能断言是怎样进入该舱的。另两次追猎失利中，18440 在 600 帧时追猎者已失去行动资格，18445 在第 2,040 帧曾到达对方所在舱。没有将这些不同原因统一计作选路失效。

## 153 号舱的路径对照

复查全部 48 局追猎记录，只有 18438 的一名候选被采到进入没有邻接路径的舱室。原图中 486 在 153 正上方，153 两侧有门，分别通往 381 和 154。两扇侧门的间隙 587、585 都没有对应的寻路点。额外的 14 局短测没有对手，按角色出生舱固定为 153、486，观察 720 帧。下表只统计从 153 出发的角色。离舱时间是首次在其他舱采到该角色的时刻，半秒采样不能给出精确过门时刻。

| 构建和地图 | 种子 | 12 秒内采到离舱 | 首次离舱帧 |
| --- | --- | ---: | --- |
| 任务实验版，原图 | 18592 | 0/2 | 未采到 |
| 跳过空规划，原图 | 18592 | 0/2 | 未采到 |
| 跳过空规划，临时补点图 | 18592 | 2/2 | 90、120 |
| 正式 DLL，原图 | 18600–18603 | 0/4 | 未采到 |
| 正式 DLL，临时补点图 | 18600–18603 | 4/4 | 120、60、120、120 |

前三行各跑一局 adaptive 和一局 clockfollow。原图上，计时巡舱在无邻舱时提前返回后，153 号舱内的规划调用从 48 次降到 0 次，486 号舱仍各有 2 次规划。只消除空规划无法恢复通行。临时补点图在上述两个间隙增加 591、592 号路径点和双向链接。移除新增节点和链接后，解析得到的地图与原图一致。未改动门、出生点或角色能力。

后两行均用正式 DLL 的 adaptive，按种子配对。临时图中从 153 出发的四名角色都在两秒内到达其他舱，原图中四名角色都留在本舱。该结果支持把路径连通性作为独立问题处理。它没有解释 18438 中角色怎样进入 153，也没有测量修图后的任务胜率。正式地图仍为原始版本。两份实验 DLL、原始记录、临时地图生成脚本与专项重判均在同一个[专服归档](../archives/patrol-clock-native.zip)中。

## 专服结果复算

在仓库根目录运行[离线重判脚本](../patrol/replay_clock.py)。脚本在临时目录解压并校验实验 DLL 的哈希，重新判定任务和路径短测，逐字节比较归档报告。无需启动游戏。初版只核对本轮 86 局时，本机一次实测 2.71 秒。现有脚本也核对[后续地图及梯口对照](patrol-map.md)。重判适用于复查既有轨迹和计分，不能测量改动后角色将会怎样移动。

```sh
python3 -B research/guard-learning/duties/patrol/replay_clock.py
```

需要查看逐局记录时，在 duties 目录执行下列分步操作，保留临时文件。

```sh
run=$(mktemp -d)
unzip -q archives/patrol-clock-native.zip -d "$run"
unzip -q archives/crew-opposition-native.zip -d "$run/crew"
python3 -B archives/legacy_imports.py "$run/imports"
python3 -B "$run/clock_trials.py" "$PWD" report "$run/records.jsonl" > "$run/replay.txt"
cmp "$run/report.txt" "$run/replay.txt"
{
  python3 -B "$run/room_probe.py" "$PWD" report "$run/room.jsonl"
  python3 -B "$run/room_probe.py" "$PWD" report "$run/no-route.jsonl" --no-route
  python3 -B "$run/room_probe.py" "$PWD" report "$run/linked.jsonl" --no-route --linked
  python3 -B "$run/room_probe.py" "$PWD" report "$run/shipping.jsonl" --shipping
  python3 -B "$run/room_probe.py" "$PWD" report "$run/shipping-linked.jsonl" --shipping --linked
} > "$run/replayed-rooms.txt"
cmp "$run/rooms.txt" "$run/replayed-rooms.txt"
```
