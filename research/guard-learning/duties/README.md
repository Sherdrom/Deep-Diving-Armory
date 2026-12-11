# 追猎者与哨站精英

追猎者的回合得分取决于本波实际参战角色中是否至少一人被追猎方打倒。哨站按小队结算。全歼得 1 分，击退得 0.85 分，任务指定的驻军被清除扣 1 分，超时得 0 分。这让哨站可以主动支援队友，也可以用赶走突入者来守住任务。第五版让两个角色共用一个 75 参数网络。

这些分数用于训练和专服试验裁判。实际战役由游戏的任务系统结算，训练中的撤出计时只影响试验成绩。

例如，两名玩家进入哨站，一人倒地后又被救起。若归因给追猎方，这波追猎者已经达成一次打倒。此时哨站仍未全歼，可以继续防守或促成撤退。留在艇上、从未进入的船员不计入本波。

## 游戏内试用

在已开启作弊指令的服务端回合输入 `ddaai duties on`。它为 DDA 追猎者模板分配主动追查职责，也为 DDA 歼灭任务生成的 N8/N9 驻军分配哨站职责。普通出生的同名驻军不自动加入。每个回合从关闭状态开始。

| 指令 | 用途 |
| --- | --- |
| `ddaai duty ID` | 查看角色、最近一次网络选择、岗位和巡逻目的舱 |
| `ddaai duty ID hunter on` 或 `ddaai duty ID outpost on` | 将内置网络应用于单个 DDA 守卫 |
| `ddaai duty ID off` | 本回合单独关闭该角色的实验 |
| `ddaai duties off` | 解除整轮职责分配 |

用 `ddaai ID` 可查看当前实际动作。有视觉接触时，`ddaai duty ID` 显示上一次移动选择，当前动作可以已经进入识别或瞄准。

失去接触时，网络可选择追查线索、守住或返回岗位、巡查连通舱室。追猎者失去新鲜线索后会继续搜索。输入包括角色职责、线索新鲜度与岗位的关系、自己所在的舱、最近目击的留守队友、重复丢失目标的门口和无线电报点。枪声、脚步、热成像和无线电沿用 DDA 的感知层。视觉接触与刚听见线索时优先执行原策略，识别、瞄准和开火继续经过原有延迟。

## 训练与地图留出

从游戏随附的 `.sub` 舱室和寻路节点提取连通图。训练器在同一地图、同一开局与同一组随机结果下，比较改变一个观测的动作会怎样影响整局得分。先搜索候选网络，再用训练集改善动作表，按验证集选表，最后将动作表拟合回六个隐藏单元。训练器用回合抽样近似接触与恢复，专服另行运行真实角色 AI、装备和物理。

所有模型都只在四张 DDA 图上训练，用另外两张图选择候选。第一版的驻军集中在岗位，第三版加入分散的队友和无线电报点，第四版按任务分别指定必保驻军与增援。每次修改场景后都启用新一批留出图。地图名单在 [maps.py](maps.py)，各版本的结果在[首次评估](evaluation-a.jsonl)、[第二批](confirmation.jsonl)、[分散驻军评估](audit.jsonl)和[最终留出](final.jsonl)。

最终留出包含 Humpback、Orca2、Azimuth 和 DDA 的 ‘Typhoon’，每图每种角色每种策略 384 局。

| 高层策略 | 追猎者成功数 / 1536 | 哨站平均分 |
| --- | ---: | ---: |
| 模拟器规则 | 1019 | 0.8737 |
| 固定追查 | 1044 | 0.8914 |
| 固定守点 | 862 | 0.7111 |
| 固定巡逻 | 786 | 0.7661 |
| 冻结网络 | 1052 | 0.8981 |

网络哨站在这批图上全歼 1,148 局、击退 310 局、驻军被清除 32 局、打平 46 局。相对最强固定策略的优势很小，单图上也有落后。

第四版随后在六张新图上每图复测 4,096 个开局。追猎者比固定追查多成功 5 局，共 24,576 局。六张图按舱室连通性选择。最初考虑的三张 DDA 模块缺少足够的连通舱室，在计算回报前即排除。[第四版独立复测](replication.jsonl)

第五版新增一个守卫自己就能判断的输入，即当前舱室是否就是最近线索所在舱。线索过期时这个输入为零。用原训练地图重新训练，在另六张地图上按相同开局对照固定追查，每种角色各 24,576 局。

插件内置的[第五版权重](arrival-v5.b64)文件 SHA-256 为 `5789d5c9e424565b70dc7f4abb9c9a3d707f31f1a61f8c12479244d4fa3ceb11`。从初始随机种子完整重跑，第四版、第五版的权重和留出报告均逐字节复现。

| 第五版离线迁移测试 | 网络 | 固定追查 | 配对差值的 95% 区间 |
| --- | ---: | ---: | ---: |
| 追猎者成功率 | 72.86% | 69.76% | +2.77 至 +3.43 个百分点 |
| 哨站团队平均分 | 0.8951 | 0.8940 | −0.0018 至 +0.0039 |

追猎者在六张图上均有提升，单图提升介于 2.61 和 3.42 个百分点。区间是在每张图内重抽配对开局 4,000 次得到，描述这批模拟场景中的抽样波动。[第五版逐图结果](transfer.jsonl)

按陪练行为分，追猎者对安静探索型的改善最大，为 8.71 个百分点，对反复佯动型为 0.24 个百分点。哨站网络全歼 18,334 局、击退 5,068 局、驻军被清除 645 局、打平 529 局。固定追查依次为 18,419、4,958、662、537 局。另试过让哨站网络进一步区分线索是否已过去两秒，在两张验证图的 8,192 局中，得分从 0.8961 升至 0.8988。内置模型沿用八项观测。

## 专服采样

使用两张 DDA 原图的专服沙盒。每局使用真实 DDA 模板生成 1–2 名 Team1 陪练和一名追猎者，或一名哨站精英与一名异舱队友。每个种子固定地图、人员与进场方式。装备和原生 AI 仍有波动。推进、撤出和从其他舱室开局三种场景各占三分之一。撤出场景在第 180 帧后将仍能行动的陪练各移到出口一次，之后它们可以自行重返。每局最多 900 个固定更新，约 15 秒模拟时间。

计分器每 30 帧读取专服状态。只有进入试验区域的成员加入本波名单。全员失去行动能力须持续 120 帧，最后一名能行动的参战者离开后须持续 240 帧，队友获救或有人重新进场会重新计时。任务指定驻军死亡、移除或在主艇上被铐算玩家清除驻军，优先结算。追猎者的打倒还要求游戏记录的最后攻击者属于追猎方。裁判读取的角色列表、位置与状态不会进入网络。早期[无武装校准局](native-v2.jsonl)单独保存。

第四版在 6 个开局的 42 局专服校准中，追猎者与固定追查均成功 3 次，原规则成功 2 次。哨站四种策略均获 0.45 分。这批角色的巡逻存在坐标转换错误。[校准回合](native-final.jsonl)与[补测对照](native-follow.jsonl)保留以供复核。

第五版改用游戏原生接口把寻路目标换算到角色所在潜艇的物理坐标。在同一张 DDA 图的无对手测试中，修复前追猎者连续 12 秒停在 381 号舱。修复后它通过原生移动经过 158、179、381 号舱。测试还覆盖通过合约模板自动识别追猎者、普通沙盒驻军保持关闭、指定哨站职责和单独禁用。完整战役的任务触发及真人联机体验另需实测。

在专服合作任务模式下，种子 6930 实际抽到 `deep_destory_ghost_base_hard`。任务生成了 7960 号驻军，在全局启用职责后自动报告 `role=outpost` 和对应任务标识。测试结束时已核对原大厅难度和任务列表恢复成功。

追猎合约事件的首个动作要求找到实际玩家。空专服能够初始化事件，出生后的职责验证使用合约指定的同一原生模板 `deep_ghost_hunter_elite`。从玩家接约到增援自然生成的完整链路仍待有人连接时验证。

第五版的专服对照把时限增至 1,200 帧。标记为推进和安静的开局共用相邻舱起点与原生自主 AI，单独标记的撤出开局执行一次出口移动。开局人数与地图分别变化，并记录每次实际换舱的帧号。自主陪练使用 DDA 海盗模板，本次结算只适用于这些试验遭遇。旧版和新版时限、起点及寻路同时变化，各自与同一版本的规则、固定追查和固定守点比较。

| 84 局专服对照 | 追猎者至少打倒一名参战者 | 哨站全歼 / 击退 / 超时 | 哨站平均分 | 哨站实际跨舱 |
| --- | ---: | ---: | ---: | ---: |
| 原规则 | 3/12 | 6 / 4 / 2 | 0.783 | 9/12 |
| 固定守点 | — | 6 / 4 / 2 | 0.783 | 6/12 |
| 固定追查 | 2/12 | 5 / 4 / 3 | 0.700 | 10/12 |
| 第五版网络 | 4/12 | 6 / 4 / 2 | 0.783 | 11/12 |

追猎者对固定追查有两组更好、十组持平。哨站对原规则有两组更好、八组持平、两组落后。种子 1101 的哨站精英从 97 号舱巡到 42 号舱、返回岗位，再到 71 号舱巡查。种子 1103 的精英收到队友报点后从监听转为调查，驻军全歼两名入侵者。追猎者记录到 9 种不同观测，哨站记录到 16 种，两者都实际用到了追查、守点与巡逻三项选择。全部 25 种组合均通过独立 Python 推理复核。[84 局原始记录](native-arrival.jsonl)

哨站压力组另取 6 个种子，每局将两名 Team1 的 GHOST 陪练分置于两个驻军岗位的舱室，由原生 AI 自主行动。每种策略各跑 6 局，时限 1,800 帧，撤出完全由角色的实际移动决定。

第五版网络、原规则和固定追查各有 6 局超时，平均分均为 0。固定守点有 5 局超时，另 1 局任务指定驻军被清除，平均分为 −0.167。网络组有 4 局实际跨舱，3 局击倒过入侵者，3 局结束时有任务指定驻军失去行动能力。这个强度下，巡逻和交战都发生了，网络仍未取得全歼或击退。[24 局压力组原始记录](native-pressure.jsonl)

## 追猎者的协同巡查

第五版仍负责追查、返回、巡逻三选一。进入巡逻时，另一组训练所得的权重为六个通行步以内的候选舱评分。每名精英独立决策。它在分配职责的船上知道地图自带的舱间通路、自己访问过的舱，以及队友已经报告的位置与目的舱。相同阵营、同船、可互通的电台或同舱目视才传递记录。目的舱预留在五秒后失效。登上另一艘船后沿用相邻舱巡逻。接触玩家后的视野检查和反应计时沿用该 NPC 原有难度。选舱模型不接收参战者名单、位置或生命状态。

在四张训练图上按找标记的速度和成功率优化六个选舱系数，两张验证图选定候选。六张迁移图每种队伍规模有 6,144 个新开局。单人找到标记的比例由 38.95% 升至 41.99%，双人由 38.18% 升至 62.86%。用同样的权重关闭队友通信，双人结果为 51.55%。单人模型在 R-29 上略低于第五版。找标记只考察巡查，角色胜负由专服另测。[逐图记录](route-transfer.jsonl)

在两张 DDA 实船地图上固定装备、房间与人数，每对各跑一局 N9 普通规则和一局协同巡查。32 对中网络赢 16 局，普通规则赢 14 局。四对只有网络获胜，两对只有规则获胜。差值 +6.25 个百分点，双侧精确 p=0.6875。16 个双人网络开局都记录到收到队友消息。32 局中有 24 局的追猎者实际换过舱，普通规则为 9 局。这一轮胜率没有达到预设条件。[专服原始记录](route-native.jsonl) · [实验判据](route-protocol.md)

用另外 32 对专服训练局比较两种巡查动作。候选会在第一次巡查和抵达舱内导航点后停留 1.5 秒转身观察，移动期间可请求游戏原生跑步。照常巡查使用相同选舱权重。每对的装备和初始位置相同。两种动作各赢 25/32，所有配对胜负一致。按预定训练规则，窄舱独行、宽舱独行、窄舱见到队友、宽舱见到队友四种条件均保留照常巡查，权重增量为零。这里没有观测到学习第三个选择器所需的胜负差异。[专服训练局](traversal-train.jsonl) · [训练出的动作差值](traversal-v7.json)

### 追猎胜率的独立专服复验

冻结模型后，取 96 个新开局，分别运行普通 N9 规则和协同追猎者。两张 DDA 地图各占一半，每张各有 24 个单人和 24 个双人开局。每局有一名原生 AI 海盗陪练。胜利要求陪练倒地或死亡，且最后攻击者属于本局追猎者。同一局在 30 秒结算一次，未决时继续到 90 秒。阈值事先定为成功率差至少 10 个百分点且双侧精确配对检验 p < 0.0125。[验收方案](route-protocol.md) · [224 局原始记录](route-confirmation.jsonl)

| 时限 | 普通 N9 | 协同追猎者 | 胜率差 | 差值的 95% 区间 | 精确 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 30 秒 | 39/96（40.6%） | 57/96（59.4%） | +18.75 个百分点 | +9.38 至 +28.12 | 0.000277 |
| 90 秒 | 43/96（44.8%） | 71/96（74.0%） | +29.17 个百分点 | +19.79 至 +38.54 | 2.46 × 10⁻⁷ |

两个时限都达到预设判据。90 秒时，30 对只有协同策略赢，2 对只有普通规则赢，其余 64 对结果一致。单人从 21/48 升至 32/48，双人从 22/48 升至 39/48。按地图看，`deep_close_combat_4` 从 24/48 升至 32/48，`deep_meet_on_the_battleground` 从 19/48 升至 39/48。区间按地图和人数分层，对开局成对重采样。

每隔三个种子额外运行手写主动巡查。在相同的 32 个开局中，30 秒协同策略赢 20 局、主动巡查赢 23 局（p=0.549），90 秒各赢 24 局（p=1，差值的 95% 区间为 −15.62 至 +12.50 个百分点）。本次证实了协同策略优于现有普通 N9 规则。与已经会主动巡查的脚本相比，专服胜率仍无法区分两者。

普通规则有 28/96 局发生追猎者跨舱，协同策略有 66/96 局。后者的 48 个双人开局里双方都收到了队友消息。种子 3607 中两名追猎者从 119 号舱出发，第 15 秒分别位于 97 和 119 号舱。第 34.5 秒有效击倒时，两名追猎者分别选择巡查和跟进线索。这些数据来自专服 NPC 对局，对真人体验、哨站全歼任务及其他装备组合应分别评估。

服务端回合输入 `ddaai duties adaptive` 启用这组权重。`ddaai duty ID` 可查看所选职责、目的舱和收发消息数。`ddaai duties on` 使用第五版，`ddaai duties off` 关闭实验。最终复验的专服在推进固定帧时平均约为实时时钟的 9.3 倍，未计入开服、换图和记录开销。

### 第八版双人追猎分工

两名追猎者同时出生时，第一名使用第七版协同搜索。第二名可以使用同一模型，也可以用手写主动巡查。训练时为两种分工分别估计窄舱、宽舱的回报，输入只有出生舱宽度。双主动巡查作为独立对照。此次分工由专服实验脚本分配，游戏插件使用上一版已验证的构建。[运行前方案](squad-v8-protocol.md)

在 32 个训练开局的 96 局中，90 秒内双主动巡查赢 24 局、双协同赢 26 局、混编赢 27 局。窄舱的 14 个开局里，混编比双协同多赢一局。宽舱的 18 个开局里，两种分工在 90 秒各赢 14 局，双协同在 30 秒多赢一局。按预定公式，冻结的选择器对窄舱选混编、宽舱选双协同。[逐局训练记录](squad-train.jsonl) · [冻结权重](squad-v8.json)

64 个新开局各跑两局。窄舱的 23 局分配混编，宽舱的 41 局分配双协同。表内区间按地图分层，对开局成对重采样。只有 90 秒是预设主要终点。[128 局独立复验记录](squad-confirmation.jsonl)

| 时限 | 双主动巡查 | 冻结分工模型 | 差值（百分点） | 95% 区间（百分点） | 双侧精确 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 30 秒 | 39/64 | 47/64 | +12.50 | 0.00 至 +25.00 | 0.0963 |
| 90 秒 | 52/64 | 53/64 | +1.56 | −3.12 至 +6.25 | 1.000 |

90 秒时有 2 个开局只有分工模型获胜、1 个只有手写策略获胜，61 个结果一致。按地图看，`deep_close_combat_4` 由 22/32 变为 23/32，`deep_meet_on_the_battleground` 两组各 30/32。30 秒时多出的 8 胜都在宽舱，窄舱两组各赢 16/23。冻结分工未达到相对手写主动巡查提升至少 10 个百分点且 p < 0.05 的采用条件，第八版仅保留为研究候选。

11 个候选未胜局和 12 个对照未胜局均没有采样到追猎者与陪练同舱。两组分别有 17 和 13 个有效击倒同样没有采样到同舱，同舱不能作为真实目视或胜负判据。候选的 11 个未胜局中有 9 个集中在 `deep_close_combat_4` 的 158、486 和 114 号舱开局。地图上 158 与 486 间有导航连边，边上的 122 号门初始关闭，地图文件中该门的 `toggle` 与 `set_state` 均无接线。该图独立复验的 64 局里，按半秒采样观察到追猎者在 158 与 179 之间换舱 130 次，158 与 486 之间为 0 次。这能定位需要检查的通路，不能单凭采样认定每次超时的原因。

复验后只针对 158 对 486 的布局取 4 个新开局。用冻结的分工模型各运行两次，唯一人为差异是出生前在临时专服场景将 122 号门设为开或闭。门闭时 4 局均超时，门开时 4 局均在 2.5 至 3.0 秒内取得有效击倒。开门组在结算前同样没有采样到追猎者进入 486 号舱，因此这组记录能说明门状态影响此次遭遇，无法单独量出门对通行与视线各自的影响。原图和游戏内策略未改动，这 8 局单独归档。[门状态诊断记录](squad-door-probe.jsonl)

### 第九版驻军与追猎者的无线电交接

哨站精英发出自己目击或听到的线索。追猎者收到报告后决定是否接手，精英根据自己离报告舱的距离和实际收到的确认，决定留守还是自己去查。接手的追猎者抵达报告舱后会回报查完，这只证明到过该舱。双向电台可用时才能确认接手，完成时须重新检验返程通信。超过 12 个模拟秒后，两人的任务交回原有职责模型。直接目视与战斗计时仍由原有规则处理。普通追查、同伴自主巡查也可能使角色进入报告舱，计分只认实际位置。[预设判据与试验条件](handoff-protocol.md)

24 个训练开局各执行了四种分工。原定查舱占 65%、守岗占 35%，选出的两个神经元权重都为零。收到报告时，追猎者继续第七版自主职责，精英留岗。两人仍可通过平时的巡查或追查抵达线索舱。训练均分为 0.675，逐次留出一个完整开局、由其余 23 个开局重新选权后，留出均分为 0.533。[训练原始轨迹](handoff-train.jsonl) · [冻结权重](handoff-v9.json)

32 个新开局按同一场景比较三种策略，每种各 32 局。原有组合有 22 局到达报告舱，精英守岗采样占 57.0%，团队均分 0.646。手写就近交接有 11 局到舱，守岗占 96.4%，均分 0.561。冻结候选有 16 局到舱，守岗占 99.6%，均分 0.674。候选相对原有组合提高 0.027（配对 p=0.639），相对手写交接提高 0.113（p=0.093），均未通过预设采用标准。候选只保留为实验。[三组独立验收原始记录](handoff-test.jsonl)

另取 24 个新开局，用有原生行为的海盗陪练做 30 秒遭遇配对，线索来自角色自身感知。原有组合有 14 局达成哨站清除入侵者的目标，候选有 15 局，其余均超时。逐对比较，候选多赢 3 局、少赢 2 局。追猎者得到有效打倒归属的局数从 7 增到 14，团队完成目标只多 1 局。候选有 20 局发出线索，接手和完成回执均为零，符合其冻结分工。这些数字衡量专服 NPC 遭遇，真人任务胜率仍待实测。[遭遇原始记录](handoff-transfer.jsonl)

另用固定接手策略单测两部耳机的收发。同频道时，发出一次、追猎者收到一次、精英收到一次接手确认。只把追猎者耳机改为另一频道，精英仍尝试发送一次，追猎者接收和精英确认均为零。

### 快速筛选高层决策

对巡逻选舱，先用地图自带的舱室连接图运行 `route-train`。对一次无线电交接，使用 `handoff.py replay` 复用四种分工的原生轨迹。每个候选只读取它在该开局会选的分工，重新计算到舱和守岗得分。两个神经元的 15,625 组整数权重在四种观测下产生 108 种不同策略，回放把每种行为只评一次。每个开局的四条记录一起留出，避免同一个场景同时出现在拟合和复查中。新增动作、连续二次决策、改变装备或难度后的行为需要新的对应轨迹。

本机一次路线训练约 0.51 秒，在六张留出地图上评估 12,288 个开局约 0.22 秒，权重与逐图报告均与归档逐字节相同。交接回放连同启动 Python、校验 96 条记录和逐开局留出，11 次冷启动中位约 0.08 秒。可以用 `--check-percent` 或 `--seconds` 快速比较不同目标和截断时长。以本批训练数据为例，6 秒时已有 40 局到达报告舱，9 秒和 12 秒都是 44 局。6 秒选出的分工与 12 秒不同。采集新任务或作独立验收时应保留预设的完整窗口。跨舱移动、通信和真实任务胜负由专服检验。

从第四版权重离线重训第五版的两种角色职责约 11.7 秒，随后在六张图上每种角色各评 24,576 个抽象开局，共约 2.0 秒。权重和报告均与归档逐字节相同。

上述 96 局专服独立验收按 `cProfile` 计时共 1,083.7 秒。其中 96 次开回合、等待地图就绪及暂停共 475.6 秒，15 次重启专服共 259.4 秒，全部固定帧推进调用共 163.5 秒。每局都新建世界，按既定装备预设生成角色，然后检查角色、出生舱和初始状态。原生采集支持 `--recycle-every N`，只调整专服进程多少局重启一次，默认 6。按 Ctrl-C 会收完当前操作再停服。用同一个文件续跑时，会验证构建、模型和开局，然后从缺少的组别继续。

48 局遭遇的前 6 局按原设置落盘，续跑的 42 局使用 `--recycle-every 12`。这 42 局共 459.6 秒，定期重启 3 次，合计 51.2 秒。同样 42 局若每 6 局重启一次，需要 6 次定期重启。两次采集的任务和模拟时长不同，直接对比每局用时不能分离重启周期的影响。

## 复现

在此目录运行以下命令。训练输出须使用新目录。第四版从该目录中的第一版候选出发。

```sh
python3 maps.py /tmp/dda-rooms.json
dotnet build DutyTraining.csproj -c Release
export DOTNET_ROLL_FORWARD=Major
dll=bin/Release/net8.0/DutyTraining.dll
run_dir=$(mktemp -d)
dotnet "$dll" train /tmp/dda-rooms.json "$run_dir/roles-v2a.b64"
dotnet "$dll" mission /tmp/dda-rooms.json "$run_dir/mission-v4.b64"
cmp "$run_dir/mission-v4.b64" mission-v4.b64
dotnet "$dll" final /tmp/dda-rooms.json "$run_dir/mission-v4.b64" > "$run_dir/final.jsonl"
cmp "$run_dir/final.jsonl" final.jsonl
dotnet "$dll" arrival /tmp/dda-rooms.json "$run_dir/arrival-v5.b64"
cmp "$run_dir/arrival-v5.b64" arrival-v5.b64
dotnet "$dll" transfer /tmp/dda-rooms.json "$run_dir/arrival-v5.b64" > "$run_dir/transfer.jsonl"
cmp "$run_dir/transfer.jsonl" transfer.jsonl
dotnet "$dll" route-train /tmp/dda-rooms.json "$run_dir/route-v6.json"
cmp "$run_dir/route-v6.json" route-v6.json
dotnet "$dll" route-test /tmp/dda-rooms.json "$run_dir/route-v6.json" > "$run_dir/route-transfer.jsonl"
cmp "$run_dir/route-transfer.jsonl" route-transfer.jsonl
python3 -m unittest test_judge
```

专服依赖同级 BarotraumaMCP 与已批准加载的 DDA 插件。使用独立的空专服，输出写到新文件。以下两组使用同一批种子，第二组补测驻军固定追查。

```sh
python3 native.py --start 801 --count 6 --arms rule fixed net --mission --model mission-v4.b64 --out "$run_dir/native.jsonl"
python3 native.py --start 801 --count 6 --roles outpost --arms follow --mission --model mission-v4.b64 --out "$run_dir/follow.jsonl"
python3 measure.py "$run_dir/native.jsonl" mission-v4.b64 --start 801 --count 6 --outpost-follow "$run_dir/follow.jsonl"
python3 native.py smoke
python3 native.py mission-smoke
python3 native.py --start 1101 --count 12 --arms rule fixed follow net --mission --search --model arrival-v5.b64 --out "$run_dir/arrival.jsonl"
python3 measure.py "$run_dir/arrival.jsonl" arrival-v5.b64 --start 1101 --count 12 --all-baselines
python3 native.py --start 1301 --count 6 --roles outpost --arms rule fixed follow net --mission --search --pressure --model arrival-v5.b64 --out "$run_dir/pressure.jsonl"
python3 measure.py "$run_dir/pressure.jsonl" arrival-v5.b64 --start 1301 --count 6 --roles outpost --all-baselines
python3 route_native.py --start 2400 --count 32 --arms rule route --out "$run_dir/route.jsonl"
python3 route_native.py --report --start 2400 --count 32 --arms rule route --out "$run_dir/route.jsonl"
python3 route_native.py --start 2704 --count 32 --arms route survey --out "$run_dir/traversal-train.jsonl"
python3 fit_traversal.py traversal-train.jsonl "$run_dir/traversal-v7.json"
cmp "$run_dir/traversal-v7.json" traversal-v7.json
python3 fit_traversal.py "$run_dir/traversal-train.jsonl" "$run_dir/new-traversal.json"
python3 route_native.py --start 3600 --count 96 --arms rule adaptive --contract --active-control --out "$run_dir/confirmation.jsonl"
python3 route_native.py --report --start 3600 --count 96 --arms rule adaptive --contract --active-control --out "$run_dir/confirmation.jsonl"
python3 native.py adaptive-smoke
```

第一条 `fit_traversal.py` 命令从随仓库保存的训练局复算已发布的权重。第二条使用新跑的专服记录。固定种子决定测试布局和出场顺序，游戏内角色和物理仍有随机性，重新实测时胜负可能变化。

第八版可按下列命令复算。给 `fit_squad.py` 的输出路径应为新文件。独立复验明确指定使用的模型，每条候选记录均保存模型的 SHA-256。

```sh
python3 -m unittest test_squad test_judge
python3 fit_squad.py squad-train.jsonl "$run_dir/squad-v8.json"
cmp "$run_dir/squad-v8.json" squad-v8.json
python3 route_native.py --duos --contract --start 4608 --count 32 --arms follow adaptive mixed --out "$run_dir/squad-train.jsonl"
python3 route_native.py --duos --contract --start 4800 --count 64 --arms follow squad --squad-model squad-v8.json --out "$run_dir/squad-confirmation.jsonl"
python3 route_native.py --report --duos --contract --start 4800 --count 64 --arms follow squad --squad-model squad-v8.json --out squad-confirmation.jsonl
python3 door_probe.py "$run_dir/squad-door-probe.jsonl"
```

第九版在本目录复现。训练器先核对配置、原生 C# 决策与 24 次位置采样，再从四种配对分工的全部回报拟合两个阈值神经元。报告命令复核已保存的原始数据，重新运行原生回合时物理结果仍有波动。

```sh
python3 -m unittest test_handoff test_squad test_judge
python3 handoff.py replay handoff-train.jsonl
python3 handoff.py replay handoff-train.jsonl --check-percent 65 --seconds 6
python3 handoff.py fit handoff-train.jsonl --model "$run_dir/handoff-v9.json"
cmp "$run_dir/handoff-v9.json" handoff-v9.json
python3 handoff.py report handoff-test.jsonl --model handoff-v9.json
python3 handoff.py transfer-report handoff-transfer.jsonl --model handoff-v9.json
python3 handoff.py radio-smoke
python3 handoff.py train "$run_dir/handoff-train.jsonl"
python3 handoff.py test "$run_dir/handoff-test.jsonl" --model handoff-v9.json
python3 handoff.py transfer "$run_dir/handoff-transfer.jsonl" --model handoff-v9.json --recycle-every 12
```
