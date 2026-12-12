# Astra6.3 交接 · DDA 哨站精英与合约追猎者

在本地 `research/player-perception` 分支继续。用户希望 N8/N9 精英能用与玩家相同的感知条件，比主动手写 AI 更有策略地完成任务。**当前最需要解决的是从巡舱表现到整场任务胜率的落差。** 同档安保对抗里，最新实测的分工候选在两个主终点都落后于主动手写巡逻。[专服对抗记录](guard-learning/duties/studies/crew-opposition.md)

## 从哪个版本接手

- `7dd778de` 是目录整理前的完整实验快照，包含最新的八局专服采样。往前的 `57312230` 冻结巡舱权重，`79e8d3da` 冻结计划持续步数，`13d23f37` 保存四块原图玻璃复验。可用 `git log --oneline -5` 确认交接提交在这些提交之后。
- 交接保存在当前本地分支。若换机器，先确认目标副本包含交接提交。本机观测到的 Mac 专服 DLL 的 SHA-256 是 `261d5f318b4e1162a8ab65b0bc16d0adaef3071b0a1768d54717fbbf5f475cc4`。[Mac 专服 DLL](../bin/Mac/Server/Deep-Diving-ArmoryServer.dll)
- 本机游戏源码位于 `~/Projects/Barotrauma`。测试使用相邻 LocalMods 下的 `BarotraumaMCP` 仓库，开发分支实际拼写为 `Dev`。用户指定只做专服验证；使用隔离空服、独立游戏和 MCP 端口，图形客户端保持关闭。DDA 的新 AI 使用 C#，Lua 调整是历史实现。

## 玩家会遇到什么

| 角色或场景 | 当前行为 | 源码或证据 |
| --- | --- | --- |
| 高难哨站 | 正式歼灭任务自动分配混编职责。精英决定留岗、调查和派令；普通驻军受令后可接防、查舱与回报。专服试验按必杀驻军名单和本波实际进场者计分 | [职责控制](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/GuardDutyController.cs) · [驻军指挥](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/StationDuty.cs) · [裁判与正式配置](guard-learning/duties/README.md) |
| 合约追猎者 | 正式合约出生后主动搜索。第五版选择高层职责，第六版选择目的舱，第七版按角色自身观测选择巡查方式。有新鲜线索时优先响应 | [追猎选舱](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/HunterPatrol.cs) · [完整合约波次复核](guard-learning/duties/README.md#合约战役回放) |
| 公平感知与射击 | 视野、实际听到的声音、设备状态、目视或通话收到的报告限制决策输入。难度控制识别、举枪和开火延迟。透明可破坏墙后能目视认敌；隔墙热区需要近期身份依据、合适的游戏装备与友军避让。普通驻军沿用分级规则 | [正式感知与时序](../docs/guard-policy.md) · [原图障碍与热区对照](guard-learning/duties/studies/branch-search.md#射门可破坏隔墙和热像) |

正式构建会把三份研究文件嵌入 DLL，分别是第五版职责权重、第六版选舱权重和第七版巡查参数。移动这些文件时要同步更新项目的资源路径，并保留加载器使用的资源名。[正式资源清单](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedItems.props)

哨站训练按全歼或击退计胜，追猎以本波追猎者造成的有效击倒计胜。普通难度 AI、正式混编和手写主动巡逻是不同的对照。裁判可以看全场和归因，模型只能读取该角色在游戏中可得到的观测。[任务目标与对照定义](guard-learning/duties/README.md)

## 已经测到了什么

| 条件 | 冻结候选 | 正式分工 | 主动手写巡逻 | 含义 |
| --- | ---: | ---: | ---: | --- |
| 同档安保船员，五人哨站，32 个配对开局 | 21/32 | 18/32 | 23/32 | 候选相对主动手写少 2 胜，配对双侧 p = 0.688 |
| 同档船员，合约角色沙盒追猎，90 秒，16 个配对开局 | 13/16 | 11/16 | 14/16 | 30 秒候选曾以 13 对 8 领先手写，到预定终点少 1 胜 |
| 六张独立原版图，双人十步内找到标记，6,144 个配对开局 | 3,923 | 3,864 | 2,623 | 延长巡舱承诺的研究候选比正式高 0.96 个百分点，低于地图筛选所需的 3 个百分点 |

前两行是游戏原生专服的任务结果，各组角色的初始装备按开局配对。第三行使用游戏舱室图，指标是发现隐藏标记。两个实验的候选也不同。四舱计划的选模赢家仍是每舱重选；表中最后一行是预先冻结的机制对照，两个已通信角色分别承诺走三步和四步。这些候选都保存在研究目录中。[原生任务结果与构建包](guard-learning/duties/studies/crew-opposition.md) · [地图结果与权重](guard-learning/duties/studies/itinerary.md)

四块可破坏原图玻璃各测了两组磨损场景。8/8 打开破口，6/8 随后命中已认出的敌人，八个友军对照均未开火。完整耐久的同图测试里，消耗弹药未必打得开。热区消失或出现多解时，已经验证取消原有的身份关联；两次观测间缺少任何线索的换位仍可能误认。这组记录能复核屏障和身份判断；真人实际挫败感尚无测量。[透明墙与身份连续性](guard-learning/duties/studies/branch-search.md)

## 建议从哪一步继续

1. **先校准快速训练器的通信和移动。** 两张 DDA 图的八局安静专服中，不同频道却同舱的追猎者在首次分开前各实收 3 条报告。33 段可评估的相邻舱指令只有 14 段在两秒内观察到抵达。快速训练器把断台当完全静默，并按每两秒抵达一舱推进。先用这批记录校准，再用独立的无对手开局检验。地图图结构无法表达朝向和遮挡时，可把完全静默与同舱允许通报作为两种假设分别报告。[通信与到舱采样](guard-learning/duties/studies/itinerary.md#用正式构建校准通信和到舱时间)
2. **核对双方实际收到的消息。** 八局中有五局，首帧的发送数比对方实收多一条，之后差额保持不变。追猎者首次观察前尚未建立舱图，会提前返回。研究时以收件人计数判定模型可用的信息。用接收端初始化前后的单帧复验区分计数和实际丢报，再决定是否改游戏代码。[报告分发](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/GuardSystem.cs) · [接收端](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/HunterPatrol.cs)
3. **再冻结候选和独立验收。** 保留四张图训练、两张图选模的分割。沿用该研究的门槛，六张迁移图单人、双人对手写与正式模型均至少提升 3 个百分点，小图回退不超过 3 个百分点。满足地图门槛后，用新种子、相同装备和同档主动陪练做专服任务对照。沿用相对主动手写至少提升 10 个百分点和预定的配对显著性要求，分别报告哨站与 90 秒追猎结果。已公开的留出开局可以回归，下一项独立验证应另取开局。[巡舱筛选标准](guard-learning/duties/studies/itinerary.md) · [专服验证设计](guard-learning/duties/studies/crew-opposition.md)

## 接手后先跑的检查

从 DDA 仓库根目录执行以下命令。需要 Python 3、.NET SDK 和本机 DDA 与原版地图文件。结果写入新临时目录。下面的回放均读取已采集数据，可在游戏关闭时运行。

```sh
cd research/guard-learning/duties
out=$(mktemp -d)
python3 -B -m unittest discover -p 'test_*.py'
python3 -B -m station.contract_replay
python3 -B -m perception.obstacle_replay
python3 -B -m patrol.itinerary_native report results/patrol/itinerary-native.jsonl.gz
python3 -B -m harness.maps "$out/maps.json"
dotnet build DutyTraining.csproj -c Release -o "$out/bin" -p:NuGetAudit=false
DOTNET_ROLL_FORWARD=Major dotnet "$out/bin/DutyTraining.dll" itinerary-duration-test "$out/maps.json" models/itinerary-duration.json > "$out/duration.jsonl"
cmp "$out/duration.jsonl" results/patrol/itinerary-duration-transfer.jsonl
```

预期结果为 14 项 Python 测试通过，合约回放能重判三个场景和各自的三波追猎者，巡舱专服回放汇总为 33 段、24 段观察到抵达、14 段在两秒内抵达。最后的 `cmp` 成功时无输出。要重判表中的两组任务胜场，先按[历史归档说明](README.md#运行历史归档)设置临时导入目录，再解压同档安保归档，按包内 README 的 `wing.py ... report test` 和 `hunt.py ... report` 执行。包内脚本的 duties 参数仍指向上面的工作目录。[同档安保专服归档](guard-learning/duties/archives/crew-opposition-native.zip) · [其余实验和文件索引](README.md)
