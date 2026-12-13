# 追猎者与哨站精英

本页保留基线实验和复现命令。近期已停路线统一收录在[研究归档](../../ARCHIVE.md)，当前状态以[研究交接](../../HANDOFF.md)为准。

**先在本目录运行 `python3 -B -m harness.research_check`。** 默认读取归档，`--replay` 重判已有的专服轨迹和计时，`--rebuild` 重新编译训练器并重算七份表，三种方式均无需开服。[分舱和错时出发的通报对照](studies/peer-inference.md)包含十图五种安排，慢速原时差下三种固定方案的发现并集仍差 7 次。

[原生复演](studies/native-replay.md)用 `python3 -B -m patrol.native_replay --screen` 约 2 秒核对 1,354 次选择和实收位置规则，加 `--rebuild` 约 6 秒重算。巡舱专项已归档。

[改道与消息的四组对照](studies/peer-signal.md)用 `python3 -B -m patrol.peer_signal` 重判，加 `--rebuild` 仅补算新分支。用 `--screen` 看反馈预测训练。用 `python3 -B -m patrol.native_signal --details` 核对 144 段原生记录中的改报时机。

[首次改向和通报反馈](studies/peer-deadline.md)用 `python3 -B -m patrol.peer_deadline --direct` 检查直接让出第二站的结果，用 `--windows` 核对新开局的三条规则。两项均可加 `--rebuild` 离线重算。改报后队友按时到达的次数增加，合计发现数却减少。

[起步实收与本人计划](studies/opening-reply.md)用 `python3 -B -m patrol.exit_overlap` 核对 144 段原生记录。用 `python3 -B -m patrol.opening_reply` 检查三批八图对照、后续计划训练和固定路线重抽标记的分布。加 `--rebuild` 可离线重建六份结果。同步起步时，仅传首站并用本人原计划估计后续步骤，已在全部 49,152 次比较中复现四站实收的轨迹。

[绕行与双人复原](studies/detours.md)用 `python3 -B -m patrol.detours` 约 2 秒离线核对 144 段真实选路，`--missing` 查看本船图缺边时的实际到达和途中覆盖。用 `python3 -B -m patrol.scene_roster --diagnose` 重建 8 局清场记录，去掉选项复查另 32 段的配对成本和对象引用。双人复用未达标。

[原生一站与双人复用](studies/native-projection.md)用 `python3 -B -m patrol.native_projection` 重判 64 局真实选路，`--paths` 查看绕行，`--seed 23714` 查看一组决定帧。另用 `python3 -B -m patrol.paired_reset --details` 检查复原、重开与配对成本，改用 `--empty` 核对额外八局。全部使用归档，无需开服。

[分路机会与成对估分](studies/opportunities.md)用 `python3 -B -m patrol.pair_forecast` 核对三次筛选、原八图和新开局复测，用 `python3 -B -m patrol.native_forecast` 检查 96 段原生空场景的收报与出口建议，用 `python3 -B -m patrol.opportunities` 复核分路后的新舱和移动标记收益。三条命令加 `--rebuild` 可离线重建。

[决定帧的位置和慢速协作](studies/decision-origin.md)用 `python3 -B -m patrol.decision_origin` 核对旧回执，`python3 -B -m patrol.native_origin` 重判 16 局新记录及真实采集耗时。用 `python3 -B -m patrol.first_meeting` 和 `python3 -B -m patrol.first_meeting --moving` 核对两轮训练、选模与按时刻分解的误差。后两项加 `--rebuild` 重建，均不开服。

[任务中断和路程估计](studies/interrupted-travel.md)用 `python3 -B -m station.interrupted_travel` 复核巡查恢复和新请求，用 `python3 -B -m patrol.quiet_clock --cross-map` 复查去除整张目标图后的误差。执行 `python3 -B -m patrol.waypoint_order --rebuild` 重做四种通报时长对照。均为离线复查。

[首次选舱与复跑](studies/first-choice.md)用 `python3 -B -m station.first_choice --repeat` 核对五人手写记录和同开局复跑，用 `python3 -B -m patrol.hunt_choices` 复核 4 局追猎的逐次选择和原始终点。两者加 `--details` 可看明细。用 `python3 -B -m patrol.reported_visit --rebuild` 重建四种队友到访判断的训练结果。均无需开服。

[完整开局队列](studies/opening-queue.md)用 `python3 -B -m harness.queue_timing` 回放 240 局的四服排程。原生巡舱采集器可通过 `--queue-worker` 按整组领取开局，默认行为不变。两个隔离空服已实测六局配对和终点核验。

[分路后谁实际进入新舱](studies/split-arrival.md)记录 160 局分路、96 段实际收报与四种剩余时间规则。依次运行 `python3 -B -m station.split_arrival --repeat`、`python3 -B -m patrol.changed_destination` 和 `python3 -B -m patrol.replan_window`。最后一条加 `--rebuild` 会重建训练和选模。

[开局成本与异常提前返回](studies/empty-water.md)对照 12 对单角色移动，核对额外物品、主船路点和到达误差。用 `python3 -B -m patrol.empty_water --pairs` 离线核验。默认继续加载完整关卡。

[连续寻路失败后何时改道](studies/path-wait.md)可用 `python3 -B -m station.path_wait --repeat --maps` 复查 96 局、64 局原图复跑、已有舱图和通信对照。只看开发组可加 `--old` 并去掉 `--repeat`。

[巡查中断、时限和长舱入口](studies/movement-gaps.md)记录 64 局五人观察和 32 段单角色短测。运行 `python3 -B -m station.movement_gaps`、`python3 -B -m station.junction_delays` 和 `python3 -B -m patrol.entry_points` 可离线核验交还原生控制、到期与改向、实际路径和复测时间。

[首次目视后的巡查与 155 号舱导航](studies/after-contact.md)复核七个胜负变化的开局，比较同图清场复用、逐段重开和五人回归。运行 `python3 -B -m station.after_contact --controls`、`python3 -B -m patrol.step_height` 和 `python3 -B -m station.height_regression` 可离线复查。最后一条加 `--seed 22406` 可单看同一开局在四个实例上的轨迹摘要。

[五人任务目视与结果](studies/contact-outcomes.md)按开局比较两次目视时刻与整场结果。用 `python3 -B -m station.contact_outcomes` 重新核对 80 局。另用 `python3 -B -m patrol.single_receipt` 核对离线单条消息的效果上界。

[连续实收与同舱分头](studies/receipt-history.md)记录两类估时、原八图和出发后首段得失。在本目录执行 `python3 -B -m patrol.departure_value` 复核出发组和独立开局。用 `python3 -B -m harness.paired_design` 计算假设独赢和独输率下的[整场配对预算](studies/paired-design.md)。两条均不启动服务器。

[队友路径与巡查续行](studies/readiness.md)从原生记录分出首次与重复通报，检查到达后是否继续原计划和一至四站实收的差异。执行 `python3 -B -m patrol.keep_difference` 核对逐站归因及上游结果，`python3 -B -m patrol.plan_tail` 核对仅影响后续计划的选择。各阶段可独立加 `--rebuild` 重新生成并比较。

[收到目的舱时的寻路状态](studies/message-routes.md)区分正式通报和发件人实际路径。运行 `python3 -B -m patrol.message_routes` 从 96 段档案重算各舱的到访预测。

[首次目视与短暂同舱](studies/contact-frames.md)核对 32 局专服、按观察者重判并比较地图分数。运行 `python3 -B -m station.contact_frames`、`python3 -B -m station.contact_attribution`、`python3 -B -m patrol.contact_history` 和 `python3 -B -m patrol.contact_pair`。后两条分别加 `--retrain` 和 `--rebuild` 可离线重建。

[重复通报、起点邻舱与联合验收](studies/renewal.md)汇总两批离线选路、96 段原生消息与 48 局追猎。运行 `python3 -B -m patrol.renewal`、`python3 -B -m patrol.native_renewal`、`python3 -B -m patrol.hunt_neighborhood`、`python3 -B -m patrol.adjacent` 和 `python3 -B -m harness.joint_budget` 即可复核。第一、第四条加 `--rebuild` 可重新编译和计算。另用 `python3 -B -m station.contact_clock` 比较 80 局五人任务的首次目视记录和首次同舱。

[首次选路分歧与剩余时间](studies/first-difference.md)核对两人首次选择不同的时刻、个人访问记录和实收消息。运行 `python3 -B -m patrol.first_difference`、`python3 -B -m patrol.novel_exit`、`python3 -B -m patrol.marker_allocation` 复核配对得失、五组出口选择和标记重抽。各自加 `--rebuild` 可离线重建。

[两次换舱和通报兑现](studies/transit.md)比较按本船路程估时、实际收到计划后的兑现率和仅在冲突时重选。运行 `python3 -B -m patrol.promise_screen` 核对两轮十图结果，加 `--replay` 从原始轨迹复算，加 `--rebuild` 还会编译和重新模拟。均不启动专服。

[五人哨站的巡查起步与恢复](studies/patrol-resume.md)复核两批 64 条首段。运行 `python3 -B -m station.resume`、`python3 -B -m patrol.onset` 和 `python3 -B -m patrol.schedule` 检查侦听恢复、换舱时间和十图的配对结果。最后一条加 `--rebuild` 可重新编译并核对整张表。

[五人哨站的第二次发现与接报转向](studies/second-contact.md)复核 80 局和十图的起点差异。运行 `python3 -B -m station.second_contact`、`python3 -B -m patrol.first_fork` 和 `python3 -B -m harness.pair_budget`，可以离线检查发现时间、首步出口与分舱结果，以及候选是否还有机会达到原定配对门槛。

[原生起步和配对复测](studies/dawn.md)核对目标移动量、原生走跑选择与首次寻路时刻。在同一目录执行 `python3 -B -m patrol.dawn --seed 21909 --seconds 3 6 9 12` 可离线复算 152 段观察和对照，含 16 组再次验证的两种改道策略。

[双人巡查、改道和原组复测](studies/duet.md)包含 128 段空服短测。运行 `python3 -B -m patrol.duet --seconds 3 6 9 12` 离线重判实收通报、原生路径、改道和双人覆盖。加 `--dwell 30` 可比较连续停留半秒的结果。

[位置报告与巡查计划的到达时间](studies/reach.md)复查来访者位置和队友计划两种通报。运行 `python3 -B -m patrol.reach` 和 `python3 -B -m patrol.order` 可离线核对。后者加 `--retrain` 从头重训并比较四张结果表。

[长舱与巡舱改向](studies/crossing.md)记录 120 段空服移动、48 局五人任务和通报有效期。用 `python3 -B -m patrol.crossing --seconds 5 9 10 11` 在已有轨迹上检查固定时限，`python3 -B -m patrol.report_window` 检查两批位置报告。

[首步选舱与队友计划兑现率](studies/sector.md)包括两轮离线筛选、单人搜索上界与起步通报检查。运行 `python3 -B -m patrol.coverage` 可复核结果，添加 `--retrain` 重新生成两份模型和七张结果表并与归档比较。

[五人哨站与路径图复验](studies/station-survey.md)记录了巡舱超时、原生路点归属及两版地图重训。运行 `python3 -B -m station.replay_survey` 可离线核对七批记录。

[专服换局成本与移动短测](studies/platform.md)给出离线重判和隔离空服复测命令，包括可复用的场景、计时范围和实际任务复验结果。[哨站超时复查](studies/crew-opposition.md#哨站超时复查)列出三种分工共同超时的开局及采样限制。

[跨舱后离梯与再入梯](studies/ladder.md)记录了原生离梯来源、两轮上行保护、安静巡舱、压缩读取与单局耗时。执行 `python3 -B -m patrol.replay_clock` 可以直接重判已归档的专服记录，无需开服。

[实际到舱时间、同帧采集与 72 局原生任务筛选](studies/patrol-clock.md)包含实验版权重和复算命令。后续的[计划外换舱、地图连通性与梯口折返](studies/patrol-map.md)记录了逐帧对照和新的移动压力测试。两轮候选均未达到晋级条件，正式游戏配置不变。

[研究目录](../../README.md)列出了训练代码、权重及原始记录的位置。本文的相对命令从 `research/guard-learning/duties/` 运行。复跑 ZIP 中的 Python 程序时，先按[历史归档说明](../../README.md#运行历史归档)设置临时导入目录。

追猎者的回合得分取决于本波实际参战角色中是否至少一人被追猎方打倒。哨站按小队结算。全歼得 1 分，击退得 0.85 分，任务指定的驻军被清除扣 1 分，超时得 0 分。这让哨站可以主动支援队友，也可以用赶走突入者来守住任务。第五版让两个角色共用一个 75 参数网络。

这些分数用于训练和专服试验裁判。实际战役由游戏的任务系统结算，训练中的撤出计时只影响试验成绩。

例如，两名玩家进入哨站，一人倒地后又被救起。若归因给追猎方，这波追猎者已经达成一次打倒。此时哨站仍未全歼，可以继续防守或促成撤退。留在艇上、从未进入的船员不计入本波。

双人同时入场的专服对照按每个人的持续倒地与撤离结算，并单独记录第一人倒地后，守卫能否找到另一人。[双人裁判与正式分工](studies/obstacle-transfer.md#哨站面对两名同时进场的角色) · [指挥官派普通队员巡查的独立结果](studies/scout-team.md) · [追猎者按可见区域巡舱](studies/view-route.md)

两名精英会按各自的线索切换巡逻方式，候选按团队结局筛选。陪练开局同时核对枪内弹数，并用专服记录区分认敌、开火和受击归因。[双精英巡逻实验](studies/role-patrol.md) · [陪练与实战标定](studies/sparring.md)

两名精英互报短程巡舱计划，在地图模拟中可以减少重复选路。延长计划后，双人组比每步重选多找到 196/6,144 个标记，比正式选舱多 59 个，尚未达到专服对抗筛选条件。[巡舱计划与通信对照](studies/itinerary.md)

使用安保职业与任务内同档装备后，陪练能给完整装备的必杀驻军造成伤害并使其倒地。后续分工训练以这种对手的独立任务胜负为指标。[安保船员、装备对照与分工训练](studies/crew-opposition.md)

守卫亲眼看见对手失去行动能力时，是否应结束对原位置的调查，也用双人开局检验。专项同时检查了隔墙消失的角色和恢复行动后的反应延迟。[目击倒地后的任务分工](studies/witnessed-contact.md)

灰熊高难驻军另取任务名单中的精英首领和普通政委，同时计入歼灭裁判。指挥官的无线索巡舱选择器在 32 个独立开局赢 19 场，正式分工 21 场，主动手写巡逻 24 场。[任务名单、主动陪练和指挥官巡舱试验](studies/mission-roster.md)

## 合约战役回放

在两个新建的 Mac 专服战役中，把测试船定位到地图上已经生成相应任务的交战哨站。任务自动把“永恒追猎”放进终端。测试船员在原生交互距离内取出物品；物品在手中消耗并移除后，原生父事件按每 180 秒一波推进。两场战役的角色生命倍率均为游戏默认的 1，合约父事件、波次和追猎者都由游戏生成。全程零客户端连接。测试通过船员角色的玩家标志驱动服务端条件，真人客户端的领取界面和输入仍未验收。

| 战役任务 | 从物品移除到首次观察到各波两人的时间（模拟秒） | 自动分配追猎职责 | 接令并参与完成查舱 | 确认过接防 |
| --- | --- | ---: | ---: | ---: |
| N8 幽灵 | 184 / 195，364 / 375，544 / 555 | 6/6 | 5/6 | 0/6 |
| N9 灰熊 | 185 / 196，365 / 376，545 / 556 | 6/6 | 5/6 | 3/6 |

两场中，每个追猎者均在首次观察到出生后的两秒内获得正式追猎职责并使用原生战斗执行方式，也收到了事件施加的追猎状态。灰熊开局的任务名单另有 5 名哨站指挥和 5 名普通驻军，追猎者从增援点加入后实际接到了哨站命令。表中后三列按不同角色计数，同一人多次接令只算一人。

合作任务另设对照。只手动启动发约父事件，将物品留在终端 190 个模拟秒，耐久保持 100，没有增援。船员取走物品后，第五秒耐久归零，第六秒观察到移除。再经过 190 秒，首波已经启动，仍在等待玩家角色。随后把同一名仍存活的船员设为玩家角色，4 秒后观察到首名追猎者，三波最终共六人。试验夹具仅在隔离专服延后空服自动结束回合的倒计时，以跑完整个合约。

运行 `(cd research/guard-learning/duties && python3 -B -m station.contract_replay)` 可从归档重判物品移除、玩家标记、逐波出生与职责计数。归档包含三份原始记录、专服构建指纹、夹具源码和复测命令。首次战役夹具误用网络反序列化构造器，两项生命倍率均为零，该轮已剔除。[专服回放包](archives/contract-waves.zip)

## 游戏内试用

战役和合作任务从开局自动分配职责。DDA 歼灭任务产生的 N8/N9 首领、精英担任哨站指挥，普通驻军担任队员。DDA 合约追猎者模板自动承担追猎职责。普通驻军的归属按任务生成名单判断，沙盒默认沿用分级规则。以下指令可在服务端开启作弊后用于检查或切换本回合的配置。

| 指令 | 用途 |
| --- | --- |
| `ddaai duty ID` | 查看职责、原岗位、实际命令目的舱，以及接令、接防、完成或中断计数 |
| `ddaai duties station` | 启用正式任务的完整混编配置 |
| `ddaai duty ID ordinary station` | 指定一个可受令的普通队员 |
| `ddaai duties on` 或 `ddaai duties adaptive` | 选择第五版职责，或第五版加学习巡查，供回归对照 |
| `ddaai duty ID hunter on` 或 `ddaai duty ID outpost on` | 将内置网络应用于单个 DDA 守卫 |
| `ddaai duty ID off` | 本回合单独关闭该角色的实验 |
| `ddaai duties off` | 解除整轮职责分配 |

用 `ddaai ID` 可查看当前实际动作。有视觉接触时，`ddaai duty ID` 显示上一次移动选择，当前动作可以已经进入识别或瞄准。

失去接触时，网络可选择追查线索、守住或返回岗位、巡查连通舱室。追猎者失去新鲜线索后会继续搜索。输入包括角色职责、线索新鲜度与岗位的关系、自己所在的舱、最近目击的留守队友、重复丢失目标的门口和无线电报点。枪声、脚步、热成像和无线电沿用 DDA 的感知层。视觉接触与刚听见线索时优先执行原策略，识别、瞄准和开火继续经过原有延迟。

## 训练与地图留出

从游戏随附的 `.sub` 舱室和寻路节点提取连通图。训练器在同一地图、同一开局与同一组随机结果下，比较改变一个观测的动作会怎样影响整局得分。先搜索候选网络，再用训练集改善动作表，按验证集选表，最后将动作表拟合回六个隐藏单元。训练器用回合抽样近似接触与恢复，专服另行运行真实角色 AI、装备和物理。

所有模型都只在四张 DDA 图上训练，用另外两张图选择候选。第一版的驻军集中在岗位，第三版加入分散的队友和无线电报点，第四版按任务分别指定必保驻军与增援。每次修改场景后都启用新一批留出图。地图名单在 [harness/maps.py](harness/maps.py)，各版本的结果在[首次评估](results/baseline/evaluation-a.jsonl)、[第二批](results/baseline/confirmation.jsonl)、[分散驻军评估](results/baseline/audit.jsonl)和[最终留出](results/baseline/final.jsonl)。

最终留出包含 Humpback、Orca2、Azimuth 和 DDA 的 ‘Typhoon’，每图每种角色每种策略 384 局。

| 高层策略 | 追猎者成功数 / 1536 | 哨站平均分 |
| --- | ---: | ---: |
| 模拟器规则 | 1019 | 0.8737 |
| 固定追查 | 1044 | 0.8914 |
| 固定守点 | 862 | 0.7111 |
| 固定巡逻 | 786 | 0.7661 |
| 冻结网络 | 1052 | 0.8981 |

网络哨站在这批图上全歼 1,148 局、击退 310 局、驻军被清除 32 局、打平 46 局。相对最强固定策略的优势很小，单图上也有落后。

第四版随后在六张新图上每图复测 4,096 个开局。追猎者比固定追查多成功 5 局，共 24,576 局。六张图按舱室连通性选择。最初考虑的三张 DDA 模块缺少足够的连通舱室，在计算回报前即排除。[第四版独立复测](results/baseline/replication.jsonl)

第五版新增一个守卫自己就能判断的输入，即当前舱室是否就是最近线索所在舱。线索过期时这个输入为零。用原训练地图重新训练，在另六张地图上按相同开局对照固定追查，每种角色各 24,576 局。

插件内置的[第五版权重](models/arrival-v5.b64)文件 SHA-256 为 `5789d5c9e424565b70dc7f4abb9c9a3d707f31f1a61f8c12479244d4fa3ceb11`。从初始随机种子完整重跑，第四版、第五版的权重和留出报告均逐字节复现。

| 第五版离线迁移测试 | 网络 | 固定追查 | 配对差值的 95% 区间 |
| --- | ---: | ---: | ---: |
| 追猎者成功率 | 72.86% | 69.76% | +2.77 至 +3.43 个百分点 |
| 哨站团队平均分 | 0.8951 | 0.8940 | −0.0018 至 +0.0039 |

追猎者在六张图上均有提升，单图提升介于 2.61 和 3.42 个百分点。区间是在每张图内重抽配对开局 4,000 次得到，描述这批模拟场景中的抽样波动。[第五版逐图结果](results/baseline/transfer.jsonl)

按陪练行为分，追猎者对安静探索型的改善最大，为 8.71 个百分点，对反复佯动型为 0.24 个百分点。哨站网络全歼 18,334 局、击退 5,068 局、驻军被清除 645 局、打平 529 局。固定追查依次为 18,419、4,958、662、537 局。另试过让哨站网络进一步区分线索是否已过去两秒，在两张验证图的 8,192 局中，得分从 0.8961 升至 0.8988。内置模型沿用八项观测。

## 专服采样

使用两张 DDA 原图的专服沙盒。每局使用真实 DDA 模板生成 1–2 名 Team1 陪练和一名追猎者，或一名哨站精英与一名异舱队友。每个种子固定地图、人员与进场方式。装备和原生 AI 仍有波动。推进、撤出和从其他舱室开局三种场景各占三分之一。撤出场景在第 180 帧后将仍能行动的陪练各移到出口一次，之后它们可以自行重返。每局最多 900 个固定更新，约 15 秒模拟时间。

计分器每 30 帧读取专服状态。只有进入试验区域的成员加入本波名单。全员失去行动能力须持续 120 帧，最后一名能行动的参战者离开后须持续 240 帧，队友获救或有人重新进场会重新计时。任务指定驻军死亡、移除或在主艇上被铐算玩家清除驻军，优先结算。追猎者的打倒还要求游戏记录的最后攻击者属于追猎方。裁判读取的角色列表、位置与状态不会进入网络。早期[无武装校准局](results/baseline/native-v2.jsonl)单独保存。

第四版在 6 个开局的 42 局专服校准中，追猎者与固定追查均成功 3 次，原规则成功 2 次。哨站四种策略均获 0.45 分。这批角色的巡逻存在坐标转换错误。[校准回合](results/baseline/native-final.jsonl)与[补测对照](results/baseline/native-follow.jsonl)保留以供复核。

第五版改用游戏原生接口把寻路目标换算到角色所在潜艇的物理坐标。在同一张 DDA 图的无对手测试中，修复前追猎者连续 12 秒停在 381 号舱。修复后它通过原生移动经过 158、179、381 号舱。测试还覆盖通过合约模板自动识别追猎者、普通沙盒驻军保持关闭、指定哨站职责和单独禁用。完整战役的任务触发及真人联机体验另需实测。

第五版在专服合作任务模式下，种子 6930 实际抽到 `deep_destory_ghost_base_hard`。任务生成了 7960 号驻军，在当时手动启用职责后自动报告 `role=outpost` 和对应任务标识。当前版本的默认入口见下文的混编验收。

终端发放合约的父事件在物品被消耗后计时，每一波增援的子事件才检查玩家角色。早期空服验证手动生成了合约模板 `deep_ghost_hunter_elite`。后续在独立战役专服使用测试船员，验证了父事件自动发约、物品消耗和三波自然增援。[合约战役回放](#合约战役回放)

第五版的专服对照把时限增至 1,200 帧。标记为推进和安静的开局共用相邻舱起点与原生自主 AI，单独标记的撤出开局执行一次出口移动。开局人数与地图分别变化，并记录每次实际换舱的帧号。自主陪练使用 DDA 海盗模板，本次结算只适用于这些试验遭遇。旧版和新版时限、起点及寻路同时变化，各自与同一版本的规则、固定追查和固定守点比较。

| 84 局专服对照 | 追猎者至少打倒一名参战者 | 哨站全歼 / 击退 / 超时 | 哨站平均分 | 哨站实际跨舱 |
| --- | ---: | ---: | ---: | ---: |
| 原规则 | 3/12 | 6 / 4 / 2 | 0.783 | 9/12 |
| 固定守点 | — | 6 / 4 / 2 | 0.783 | 6/12 |
| 固定追查 | 2/12 | 5 / 4 / 3 | 0.700 | 10/12 |
| 第五版网络 | 4/12 | 6 / 4 / 2 | 0.783 | 11/12 |

追猎者对固定追查有两组更好、十组持平。哨站对原规则有两组更好、八组持平、两组落后。种子 1101 的哨站精英从 97 号舱巡到 42 号舱、返回岗位，再到 71 号舱巡查。种子 1103 的精英收到队友报点后从监听转为调查，驻军全歼两名入侵者。追猎者记录到 9 种不同观测，哨站记录到 16 种，两者都实际用到了追查、守点与巡逻三项选择。全部 25 种组合均通过独立 Python 推理复核。[84 局原始记录](results/baseline/native-arrival.jsonl)

哨站压力组另取 6 个种子，每局将两名 Team1 的 GHOST 陪练分置于两个驻军岗位的舱室，由原生 AI 自主行动。每种策略各跑 6 局，时限 1,800 帧，撤出完全由角色的实际移动决定。

第五版网络、原规则和固定追查各有 6 局超时，平均分均为 0。固定守点有 5 局超时，另 1 局任务指定驻军被清除，平均分为 −0.167。网络组有 4 局实际跨舱，3 局击倒过入侵者，3 局结束时有任务指定驻军失去行动能力。这个强度下，巡逻和交战都发生了，网络仍未取得全歼或击退。[24 局压力组原始记录](results/baseline/native-pressure.jsonl)

## 追猎者的协同巡查

第五版仍负责追查、返回、巡逻三选一。进入巡逻时，另一组训练所得的权重为六个通行步以内的候选舱评分。每名精英独立决策。它在分配职责的船上知道地图自带的舱间通路、自己访问过的舱，以及队友已经报告的位置与目的舱。相同阵营、同船、可互通的电台或同舱目视才传递记录。目的舱预留在五秒后失效。登上另一艘船后沿用相邻舱巡逻。接触玩家后的视野检查和反应计时沿用该 NPC 原有难度。选舱模型不接收参战者名单、位置或生命状态。

在四张训练图上按找标记的速度和成功率优化六个选舱系数，两张验证图选定候选。六张迁移图每种队伍规模有 6,144 个新开局。单人找到标记的比例由 38.95% 升至 41.99%，双人由 38.18% 升至 62.86%。用同样的权重关闭队友通信，双人结果为 51.55%。单人模型在 R-29 上略低于第五版。找标记只考察巡查，角色胜负由专服另测。[逐图记录](results/patrol/route-transfer.jsonl)

在两张 DDA 实船地图上固定装备、房间与人数，每对各跑一局 N9 普通规则和一局协同巡查。32 对中网络赢 16 局，普通规则赢 14 局。四对只有网络获胜，两对只有规则获胜。差值 +6.25 个百分点，双侧精确 p=0.6875。16 个双人网络开局都记录到收到队友消息。32 局中有 24 局的追猎者实际换过舱，普通规则为 9 局。这一轮胜率没有达到预设条件。[专服原始记录](results/patrol/route-native.jsonl) · [实验判据](studies/route-protocol.md)

用另外 32 对专服训练局比较两种巡查动作。候选会在第一次巡查和抵达舱内导航点后停留 1.5 秒转身观察，移动期间可请求游戏原生跑步。照常巡查使用相同选舱权重。每对的装备和初始位置相同。两种动作各赢 25/32，所有配对胜负一致。按预定训练规则，窄舱独行、宽舱独行、窄舱见到队友、宽舱见到队友四种条件均保留照常巡查，权重增量为零。这里没有观测到学习第三个选择器所需的胜负差异。[专服训练局](results/patrol/traversal-train.jsonl) · [训练出的动作差值](models/traversal-v7.json)

### 追猎胜率的独立专服复验

冻结模型后，取 96 个新开局，分别运行普通 N9 规则和协同追猎者。两张 DDA 地图各占一半，每张各有 24 个单人和 24 个双人开局。每局有一名原生 AI 海盗陪练。胜利要求陪练倒地或死亡，且最后攻击者属于本局追猎者。同一局在 30 秒结算一次，未决时继续到 90 秒。阈值事先定为成功率差至少 10 个百分点且双侧精确配对检验 p < 0.0125。[验收方案](studies/route-protocol.md) · [224 局原始记录](results/patrol/route-confirmation.jsonl)

| 时限 | 普通 N9 | 协同追猎者 | 胜率差 | 差值的 95% 区间 | 精确 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 30 秒 | 39/96（40.6%） | 57/96（59.4%） | +18.75 个百分点 | +9.38 至 +28.12 | 0.000277 |
| 90 秒 | 43/96（44.8%） | 71/96（74.0%） | +29.17 个百分点 | +19.79 至 +38.54 | 2.46 × 10⁻⁷ |

两个时限都达到预设判据。90 秒时，30 对只有协同策略赢，2 对只有普通规则赢，其余 64 对结果一致。单人从 21/48 升至 32/48，双人从 22/48 升至 39/48。按地图看，`deep_close_combat_4` 从 24/48 升至 32/48，`deep_meet_on_the_battleground` 从 19/48 升至 39/48。区间按地图和人数分层，对开局成对重采样。

每隔三个种子额外运行手写主动巡查。在相同的 32 个开局中，30 秒协同策略赢 20 局、主动巡查赢 23 局（p=0.549），90 秒各赢 24 局（p=1，差值的 95% 区间为 −15.62 至 +12.50 个百分点）。本次证实了协同策略优于现有普通 N9 规则。与已经会主动巡查的脚本相比，专服胜率仍无法区分两者。

普通规则有 28/96 局发生追猎者跨舱，协同策略有 66/96 局。后者的 48 个双人开局里双方都收到了队友消息。种子 3607 中两名追猎者从 119 号舱出发，第 15 秒分别位于 97 和 119 号舱。第 34.5 秒有效击倒时，两名追猎者分别选择巡查和跟进线索。这些数据来自专服 NPC 对局，对真人体验、哨站全歼任务及其他装备组合应分别评估。

服务端回合输入 `ddaai duties adaptive` 启用这组权重。`ddaai duty ID` 可查看所选职责、目的舱和收发消息数。`ddaai duties on` 使用第五版，`ddaai duties off` 关闭实验。最终复验的专服在推进固定帧时平均约为实时时钟的 9.3 倍，未计入开服、换图和记录开销。

### 第八版双人追猎分工

两名追猎者同时出生时，第一名使用第七版协同搜索。第二名可以使用同一模型，也可以用手写主动巡查。训练时为两种分工分别估计窄舱、宽舱的回报，输入只有出生舱宽度。双主动巡查作为独立对照。此次分工由专服实验脚本分配，游戏插件使用上一版已验证的构建。[运行前方案](studies/squad-v8-protocol.md)

在 32 个训练开局的 96 局中，90 秒内双主动巡查赢 24 局、双协同赢 26 局、混编赢 27 局。窄舱的 14 个开局里，混编比双协同多赢一局。宽舱的 18 个开局里，两种分工在 90 秒各赢 14 局，双协同在 30 秒多赢一局。按预定公式，冻结的选择器对窄舱选混编、宽舱选双协同。[逐局训练记录](results/patrol/squad-train.jsonl) · [冻结权重](squad-v8.json)

64 个新开局各跑两局。窄舱的 23 局分配混编，宽舱的 41 局分配双协同。表内区间按地图分层，对开局成对重采样。只有 90 秒是预设主要终点。[128 局独立复验记录](results/patrol/squad-confirmation.jsonl)

| 时限 | 双主动巡查 | 冻结分工模型 | 差值（百分点） | 95% 区间（百分点） | 双侧精确 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 30 秒 | 39/64 | 47/64 | +12.50 | 0.00 至 +25.00 | 0.0963 |
| 90 秒 | 52/64 | 53/64 | +1.56 | −3.12 至 +6.25 | 1.000 |

90 秒时有 2 个开局只有分工模型获胜、1 个只有手写策略获胜，61 个结果一致。按地图看，`deep_close_combat_4` 由 22/32 变为 23/32，`deep_meet_on_the_battleground` 两组各 30/32。30 秒时多出的 8 胜都在宽舱，窄舱两组各赢 16/23。冻结分工未达到相对手写主动巡查提升至少 10 个百分点且 p < 0.05 的采用条件，第八版仅保留为研究候选。

11 个候选未胜局和 12 个对照未胜局均没有采样到追猎者与陪练同舱。两组分别有 17 和 13 个有效击倒同样没有采样到同舱，同舱不能作为真实目视或胜负判据。候选的 11 个未胜局中有 9 个集中在 `deep_close_combat_4` 的 158、486 和 114 号舱开局。地图上 158 与 486 间有导航连边，边上的 122 号门初始关闭，地图文件中该门的 `toggle` 与 `set_state` 均无接线。该图独立复验的 64 局里，按半秒采样观察到追猎者在 158 与 179 之间换舱 130 次，158 与 486 之间为 0 次。这能定位需要检查的通路，不能单凭采样认定每次超时的原因。

复验后只针对 158 对 486 的布局取 4 个新开局。用冻结的分工模型各运行两次，唯一人为差异是出生前在临时专服场景将 122 号门设为开或闭。门闭时 4 局均超时，门开时 4 局均在 2.5 至 3.0 秒内取得有效击倒。开门组在结算前同样没有采样到追猎者进入 486 号舱，因此这组记录能说明门状态影响此次遭遇，无法单独量出门对通行与视线各自的影响。原图和游戏内策略未改动，这 8 局单独归档。[门状态诊断记录](results/patrol/squad-door-probe.jsonl)

后续逐节点核对了这道门，以及两套原配追猎者的原生通行权限。旧对照的五个共同败局都发生在其两侧。另一种按岔路搜索的模型在六张迁移图的双人搜索中略有提升，单人退步，未达到晋级标准。[分组胜负、装备交互与迁移结果](studies/branch-search.md)

### 第九版驻军与追猎者的无线电交接

哨站精英发出自己目击或听到的线索。追猎者收到报告后决定是否接手，精英根据自己离报告舱的距离和实际收到的确认，决定留守还是自己去查。接手的追猎者抵达报告舱后会回报查完，这只证明到过该舱。双向电台可用时才能确认接手，完成时须重新检验返程通信。超过 12 个模拟秒后，两人的任务交回原有职责模型。直接目视与战斗计时仍由原有规则处理。普通追查、同伴自主巡查也可能使角色进入报告舱，计分只认实际位置。[预设判据与试验条件](studies/handoff-protocol.md)

24 个训练开局各执行了四种分工。原定查舱占 65%、守岗占 35%，选出的两个神经元权重都为零。收到报告时，追猎者继续第七版自主职责，精英留岗。两人仍可通过平时的巡查或追查抵达线索舱。训练均分为 0.675，逐次留出一个完整开局、由其余 23 个开局重新选权后，留出均分为 0.533。[训练原始轨迹](results/patrol/handoff-train.jsonl) · [冻结权重](models/handoff-v9.json)

32 个新开局按同一场景比较三种策略，每种各 32 局。原有组合有 22 局到达报告舱，精英守岗采样占 57.0%，团队均分 0.646。手写就近交接有 11 局到舱，守岗占 96.4%，均分 0.561。冻结候选有 16 局到舱，守岗占 99.6%，均分 0.674。候选相对原有组合提高 0.027（配对 p=0.639），相对手写交接提高 0.113（p=0.093），均未通过预设采用标准。候选只保留为实验。[三组独立验收原始记录](results/patrol/handoff-test.jsonl)

另取 24 个新开局，用有原生行为的海盗陪练做 30 秒遭遇配对，线索来自角色自身感知。原有组合有 14 局达成哨站清除入侵者的目标，候选有 15 局，其余均超时。逐对比较，候选多赢 3 局、少赢 2 局。追猎者得到有效打倒归属的局数从 7 增到 14，团队完成目标只多 1 局。候选有 20 局发出线索，接手和完成回执均为零，符合其冻结分工。这些数字衡量专服 NPC 遭遇，真人任务胜率仍待实测。[遭遇原始记录](results/patrol/handoff-transfer.jsonl)

另用固定接手策略单测两部耳机的收发。同频道时，发出一次、追猎者收到一次、精英收到一次接手确认。只把追猎者耳机改为另一频道，精英仍尝试发送一次，追猎者接收和精英确认均为零。

### 正式任务的混编职责

哨站精英收到异舱的新鲜区域线索时，可以指定一名同阵营队员检查报告舱，或派其接防并亲自出发。同一人同时只接一单。双方需要能双向通话，或在同舱相互看得见。普通队员按当前位置接防或查舱。追猎者通常去查，已在精英岗位且报告舱较近时也可接防。接令、实际到岗、查完是三个不同的事件。失联、停滞受阻、线索过期、失去接防或接触对手都会交回职责。上述交接由规则执行，驻军与追猎者分别沿用已有职责和路线模型。

在无对手的专服场景中，普通队员在第 18 帧确认接防。精英在第 105 帧进入 114 号舱，第 123 帧回到 157 号岗位，期间普通队员始终留在那里。撤销命令的场景中，第 111 帧精英已离岗，第 129 帧观察到其回岗。长走廊的普通队员在第 18 帧接防，精英在第 108 帧离岗，第 330 帧判定线索过期，到第 597 帧回岗时队员仍在原舱。另一次在精英离岗后切换接防者频道，第 276 帧确认失联，第 387 帧精英重新进驻原舱。另验证了追猎者接防、两种队员各自主动查舱、换频道失联、路径受阻和无人可接防。每局均保存实际舱位与双方分工的结果。[十项专服验收记录](results/station/station-native.jsonl)

在本目录运行 `python3 -m station.station_native <新记录路径>` 可复验以上场景，或用 `python3 -m station.station_native results/station/station-native.jsonl --replay` 直接重查位置与回执顺序。独立遭遇采用两张 DDA 地图，使用原生 NPC 陪练，不向 AI 注入报点。运行 `python3 -m station.station_benchmark run <记录路径>` 采集或续跑，`python3 -m station.station_benchmark report results/station/station-encounters.jsonl` 从原始轨迹重算胜负。[预设判据](studies/station-protocol.md)

24 个新开局各跑四组，均使用一名精英、一名普通队员、一名追猎者和一名海盗陪练。30 秒内击退或全歼算守住任务，其余按裁判记为清除驻军或超时。岗位覆盖是额外的行为观察，按每局半秒采样中原岗位有可行动守军的比例取平均。[96 局原始轨迹](results/station/station-encounters.jsonl)

| 分工 | 全歼 | 击退 | 超时 | 原岗位有人 |
| --- | ---: | ---: | ---: | ---: |
| 普通规则 | 11 | 1 | 12 | 80.9% |
| 原有 V5 职责与 V7 路线 | 16 | 0 | 8 | 69.0% |
| 手写主动巡逻 | 15 | 0 | 9 | 61.6% |
| 混编职责 | 14 | 0 | 10 | 93.0% |

混编组有 17 局自然发生派令。追猎者在 10 局接手，10 局至少回报一次查完。普通队员在 9 局接手，4 局确认接防，1 局回报查完。两种角色可在同一局接任务。与普通规则相比，有 3 个开局只有混编组获胜，1 个只有普通规则获胜，净增 8.3 个百分点，配对双侧 p=0.625。相对原组合少赢 2 局（p=0.625），相对手写主动巡逻少赢 1 局（p=1.000）。本轮证明了自然交接和岗位覆盖，胜率未达到预设标准。默认启用沿用第五版职责、第七版路线和这次实现的交接规则。第八、第九版候选仍作为对照实验。

遭遇使用提交 `ff2782e6` 的服务端构建，逐局保存 SHA-256。后续修正了线索过期后接防者等到精英回岗才交班，并将单人调试指令 `ddaai duty ID auto station` 的角色识别对齐整轮默认分配，以上 96 局分别显式指定各组职责。

将首批已完成的配对记录另用于一次离线筛选。用一个阈值神经元根据开局时普通队员是否与精英同舱、岗位是否至少有三个相邻舱，在混编职责与原 V5/V7 组合间选择。125 组整数权重按团队胜局数拟合，相同时取绝对值之和最小的一组。权重为 `[0,0,0]`，训练和逐开局留一复验均为 16/24，与固定使用原组合持平。因此没有部署这个开局选择器。可用 `python3 -m station.station_benchmark screen results/station/station-encounters.jsonl` 复算。

在单独启用赞助包的空专服中，`python3 -m harness.native mission-smoke-support` 抽到真实的 `deep_destory_ghost_base_hard`。没有执行职责启用指令，任务生成的 N8 精英和普通驻军分别获得 `outpost`、`ordinary`。测试随后按合约 XML 各生成一个原生追猎者，本体 5 个模板和赞助包 6 个模板全部自动分配为 `hunter`。还核对了单人 `auto station` 重设能保留两类驻军的职责，并恢复了大厅任务选择。玩家接受合约、事件检查玩家条件并自然刷出援军的完整链路需要有人连接。[正式任务默认分配与全部模板回执](results/station/station-mission.json)

修正后的构建 `c1416408` 另跑 24 个全新开局。两个空专服分别承担前、后 12 个开局，实际加载包序相同，游戏、DDA、VCE、MCP 的服务端程序集及两张地图均核对一致。每个开局的四个对照在同一实例完成。下表中的成功均为全歼陪练，其余均为超时。[修正后独立 96 局与原生轨迹](results/station/station-return-encounters.jsonl)

| 最终版独立对照 | 守住任务 | 原岗位有人 |
| --- | ---: | ---: |
| 普通规则 | 13/24 | 84.0% |
| 原有 V5/V7 组合 | 17/24 | 79.6% |
| 手写主动巡逻 | 17/24 | 63.9% |
| 混编职责 | 15/24 | 94.1% |

混编组自然派令 18 局，普通队员在 13 局接令、7 局确认接防，追猎者在 10 局接令、8 局回报查完。相对普通规则，混编独胜 4 局、独负 2 局（+8.3 个百分点，双侧精确 p=0.6875）。相对 V5/V7 独胜 0 局、独负 2 局（p=0.5000）。相对手写主动巡逻独胜 2 局、独负 4 局（p=0.6875）。这批记录再次观察到更高的岗位覆盖，团队胜率没有达到预设提升标准。

用 `python3 -m station.station_benchmark report results/station/station-return-encounters.jsonl --start 8200` 可直接重算最终版结果。采集新记录可将 `report` 改为 `run` 并使用新的输出路径。两个独立专服可分别加 `--half first` 和 `--half second` 写入不同文件，完成后按前后半顺序拼接 JSONL。


### 安静时由普通队员轮巡

两批混编遭遇的 19 个超时局里，10 局全程没有派令。候选指挥员安静时留岗，通过双向无线电或同舱互相可见的队友派令。普通队员沿地图自带路点进入相邻舱，在舱内路点附近停留并搜索 1.2 秒后回报。现有第五版职责网络、第七版追猎路线和各难度反应时间继续生效。这次训练只选普通队员的轮巡等待时间。[实验方案与命令](studies/rounds-protocol.md)

首次开发试验有 72 局。无对手复现时，巡查员刚移动，指挥员就听到脚步并撤销轮巡。修正版允许能通信的队友核对自己最近的步伐和大致方位。三项专项复验中，快、慢两种节奏分别在 3.1、9.0 秒发令，在 8.2、12.3 秒收到查完回报，指挥员全程留在原舱。另一局新报点使轮巡在 3.4 秒让位给正式派令。原有十项交接场景也全部通过。[开发记录](results/station/station-rounds-pilot.jsonl) · [脚步诊断](results/station/station-rounds-pilot-checks.jsonl) · [13 项专服轨迹](results/station/station-rounds-checks.jsonl)

修正版重新跑 24 个配对开局。9 秒方案赢 17 局，3 秒方案和当前默认均赢 14 局。窄岗位 20 个开局中慢方案多赢 3 局，宽岗位的 4 个开局打平，两档均冻结为 9 秒。逐开局留一选择共赢 17 局。冻结文件同时记录训练集和服务端构建的 SHA-256。[72 局训练数据](results/station/station-rounds-train.jsonl) · [冻结参数](models/station-rounds-model.json)

冻结后在 24 个全新开局跑完五组对照，共 120 局。每局限时 30 个模拟秒。已入场陪练全体失去行动能力持续 2 秒，或尚能行动的入场者全部撤出任务区持续 4 秒，记为守军成功。岗位覆盖按每局实际在岗的半秒采样比例取平均。[独立专服记录](results/station/station-rounds-holdout.jsonl) · [实例与内容校验](results/station/station-rounds-hosts.json)

| 分工 | 成功 | 超时 | 岗位覆盖 |
| --- | ---: | ---: | ---: |
| 冻结的 9 秒轮巡 | 18/24 | 6 | 98.5% |
| 正式默认混编 | 14/24 | 10 | 95.1% |
| 普通规则 | 12/24 | 12 | 75.3% |
| V5 驻军与 V7 追猎 | 16/24 | 8 | 66.2% |
| 手写主动巡逻 | 17/24 | 7 | 67.2% |

候选相对普通规则独胜 7 局、独负 1 局，净增 25.0 个百分点，配对双侧精确 p=0.0703125。相对默认混编独胜 5 局、独负 1 局，p=0.21875。相对 V5/V7 独胜 3 局、独负 1 局，p=0.625。相对主动巡逻独胜 4 局、独负 3 局，p=1。候选有 17 局产生线索派令，4 局发起安静轮巡，其中 3 局查完。这 4 局最终全部超时。9 秒前已结束的回合没有机会派出轮巡，候选也同时改变了空闲留岗和队友脚步核对，因此团队胜率只能评价这整组行为。正式默认继续使用原有混编设置。复核时运行 `python3 -m station.station_rounds report results/station/station-rounds-holdout.jsonl --model models/station-rounds-model.json`。

同一个冻结候选又在 64 个独立开局各跑五组，共 320 局。两张地图各 32 个开局。同一开局五组使用相同 NPC、装备、起始舱和裁判。四个空专服分担 16 个完整分片，约 22 分钟内完成 5,819 个有效遭遇模拟秒，耗时包含启动、换图、回收与逐分片重判。[320 局复验轨迹](results/station/station-rounds-replication.jsonl) · [实际分片与耗时](results/station/station-rounds-hosts.json)

| 分工 | 成功 | 全歼 / 撤出 | 超时 | 岗位覆盖 |
| --- | ---: | ---: | ---: | ---: |
| 冻结的 9 秒轮巡 | 40/64 | 39 / 1 | 24 | 99.8% |
| 正式默认混编 | 36/64 | 35 / 1 | 28 | 98.8% |
| 普通规则 | 36/64 | 36 / 0 | 28 | 88.7% |
| V5 驻军与 V7 追猎 | 35/64 | 34 / 1 | 29 | 82.2% |
| 手写主动巡逻 | 42/64 | 42 / 0 | 22 | 65.1% |

候选相对普通规则独胜 8 局、独负 4 局，净增 6.25 个百分点，双侧精确 p=0.387695。相对正式默认也是 8 比 4，p=0.387695。相对 V5/V7 为 8 比 3，p=0.226562。相对手写主动巡逻为 5 比 7，p=0.774414。首批 25 个百分点的优势没有在 64 个新开局中复现，候选保留为单角色实验选项。运行 `python3 -m station.station_rounds report results/station/station-rounds-replication.jsonl --model models/station-rounds-model.json --replication` 可复算。

64 局中有 46 局自然产生线索派令。8 局触发安静轮巡，7 局有队员查完。这 8 局共赢 1 局。按开局位置再看，陪练与追猎者同舱时，候选和普通规则均为 16/16。陪练从第三舱入场时，普通规则 12/32，正式默认 15/32，候选 16/32，手写主动巡逻 22/32。第三舱是离线裁判的分组信息，运行中的守军无法读取。继续仅调整等待时间缺少胜率证据。要检验换岗前压和查舱选路，应分别保留留岗与脚步核对作对照，并检验队员实际抵达后的发现或追踪收益。

接防巡舱和追猎者通报另在两批新开局中完成 216 局比较。全队核对脚步让实际完成交岗巡舱的开局更多，第二批胜局为 12/24，同构建的搭档核对为 17/24。该方案仅供单轮试验。[完整对照、回放和到舱时间模型](studies/sweep-protocol.md)

又离线训练了一个开局选择器，只读取精英岗位宽度是否至少为 700、是否连通至少三个舱。一个阈值神经元从 125 组整数权重中选择保留正式默认或启用冻结轮巡。两种选择只改变指挥员，其他成员保持同一分工，因此能直接重放该开局真实采过的对应轨迹。用修正版训练与首批验收的 48 个开局拟合，权重为 `[1,-1,1]`，训练赢 36/48，逐开局留一赢 34/48，固定轮巡赢 35/48。在另 64 个开局上回看，两者都是 40/64。这是读过总体结果后的探索性回放，选择器未部署。复算命令为 `python3 -m station.station_rounds screen results/station --model models/station-rounds-model.json`。

正式 N8 歼灭任务自动分配了精英指挥和普通队员。空服还在合作任务中分别用控制台激活原有的战役合约脚本及波次，确认脚本把“永恒追猎”物品放进原生终端。20 个模拟秒后，波次仍在等待玩家标记。随后按合约生成的本体 5 个和赞助包 6 个模板都自动成为追猎者。真人领取并自然刷出追猎者的链路仍待联机验证。[正式任务、合约阶段与 11 个模板回执](results/station/station-rounds-mission.json)

### 快速筛选高层决策

对巡逻选舱，先用地图自带的舱室连接图运行 `route-train`。对一次无线电交接，使用 `python3 -m patrol.handoff replay` 复用四种分工的原生轨迹。每个候选只读取它在该开局会选的分工，重新计算到舱和守岗得分。两个神经元的 15,625 组整数权重在四种观测下产生 108 种不同策略，回放把每种行为只评一次。每个开局的四条记录一起留出，避免同一个场景同时出现在拟合和复查中。新增动作、连续二次决策、改变装备或难度后的行为需要新的对应轨迹。

本机一次路线训练约 0.51 秒，在六张留出地图上评估 12,288 个开局约 0.22 秒，权重与逐图报告均与归档逐字节相同。交接回放连同启动 Python、校验 96 条记录和逐开局留出，11 次冷启动中位约 0.08 秒。可以用 `--check-percent` 或 `--seconds` 快速比较不同目标和截断时长。以本批训练数据为例，6 秒时已有 40 局到达报告舱，9 秒和 12 秒都是 44 局。6 秒选出的分工与 12 秒不同。采集新任务或作独立验收时应保留预设的完整窗口。跨舱移动、通信和真实任务胜负由专服检验。

从第四版权重离线重训第五版的两种角色职责约 11.7 秒，随后在六张图上每种角色各评 24,576 个抽象开局，共约 2.0 秒。权重和报告均与归档逐字节相同。

上述 96 局专服独立验收按 `cProfile` 计时共 1,083.7 秒。其中 96 次开回合、等待地图就绪及暂停共 475.6 秒，15 次重启专服共 259.4 秒，全部固定帧推进调用共 163.5 秒。每局都新建世界，按既定装备预设生成角色，然后检查角色、出生舱和初始状态。原生采集支持 `--recycle-every N`，只调整专服进程多少局重启一次，默认 6。按 Ctrl-C 会收完当前操作再停服。用同一个文件续跑时，会验证构建、模型和开局，然后从缺少的组别继续。

48 局遭遇的前 6 局按原设置落盘，续跑的 42 局使用 `--recycle-every 12`。这 42 局共 459.6 秒，定期重启 3 次，合计 51.2 秒。同样 42 局若每 6 局重启一次，需要 6 次定期重启。两次采集的任务和模拟时长不同，直接对比每局用时不能分离重启周期的影响。

## 复现

在此目录运行以下命令。训练输出须使用新目录。第四版从该目录中的第一版候选出发。

```sh
python3 -m harness.maps /tmp/dda-rooms.json
dotnet build DutyTraining.csproj -c Release
export DOTNET_ROLL_FORWARD=Major
dll=bin/Release/net8.0/DutyTraining.dll
run_dir=$(mktemp -d)
dotnet "$dll" train /tmp/dda-rooms.json "$run_dir/roles-v2a.b64"
dotnet "$dll" mission /tmp/dda-rooms.json "$run_dir/mission-v4.b64"
cmp "$run_dir/mission-v4.b64" models/mission-v4.b64
dotnet "$dll" final /tmp/dda-rooms.json "$run_dir/mission-v4.b64" > "$run_dir/final.jsonl"
cmp "$run_dir/final.jsonl" results/baseline/final.jsonl
dotnet "$dll" arrival /tmp/dda-rooms.json "$run_dir/arrival-v5.b64"
cmp "$run_dir/arrival-v5.b64" models/arrival-v5.b64
dotnet "$dll" transfer /tmp/dda-rooms.json "$run_dir/arrival-v5.b64" > "$run_dir/transfer.jsonl"
cmp "$run_dir/transfer.jsonl" results/baseline/transfer.jsonl
dotnet "$dll" route-train /tmp/dda-rooms.json "$run_dir/route-v6.json"
cmp "$run_dir/route-v6.json" route-v6.json
dotnet "$dll" route-test /tmp/dda-rooms.json "$run_dir/route-v6.json" > "$run_dir/route-transfer.jsonl"
cmp "$run_dir/route-transfer.jsonl" results/patrol/route-transfer.jsonl
python3 -m unittest tests.test_judge
```

专服依赖同级 BarotraumaMCP 与已批准加载的 DDA 插件。使用独立的空专服，输出写到新文件。以下两组使用同一批种子，第二组补测驻军固定追查。

```sh
python3 -m harness.native --start 801 --count 6 --arms rule fixed net --mission --model models/mission-v4.b64 --out "$run_dir/native.jsonl"
python3 -m harness.native --start 801 --count 6 --roles outpost --arms follow --mission --model models/mission-v4.b64 --out "$run_dir/follow.jsonl"
python3 -m harness.measure "$run_dir/native.jsonl" models/mission-v4.b64 --start 801 --count 6 --outpost-follow "$run_dir/follow.jsonl"
python3 -m harness.native smoke
python3 -m harness.native mission-smoke
python3 -m harness.native --start 1101 --count 12 --arms rule fixed follow net --mission --search --model models/arrival-v5.b64 --out "$run_dir/arrival.jsonl"
python3 -m harness.measure "$run_dir/arrival.jsonl" models/arrival-v5.b64 --start 1101 --count 12 --all-baselines
python3 -m harness.native --start 1301 --count 6 --roles outpost --arms rule fixed follow net --mission --search --pressure --model models/arrival-v5.b64 --out "$run_dir/pressure.jsonl"
python3 -m harness.measure "$run_dir/pressure.jsonl" models/arrival-v5.b64 --start 1301 --count 6 --roles outpost --all-baselines
python3 -m patrol.route_native --start 2400 --count 32 --arms rule route --out "$run_dir/route.jsonl"
python3 -m patrol.route_native --report --start 2400 --count 32 --arms rule route --out "$run_dir/route.jsonl"
python3 -m patrol.route_native --start 2704 --count 32 --arms route survey --out "$run_dir/traversal-train.jsonl"
python3 -m patrol.fit_traversal results/patrol/traversal-train.jsonl "$run_dir/traversal-v7.json"
cmp "$run_dir/traversal-v7.json" models/traversal-v7.json
python3 -m patrol.fit_traversal "$run_dir/traversal-train.jsonl" "$run_dir/new-traversal.json"
python3 -m patrol.route_native --start 3600 --count 96 --arms rule adaptive --contract --active-control --out "$run_dir/confirmation.jsonl"
python3 -m patrol.route_native --report --start 3600 --count 96 --arms rule adaptive --contract --active-control --out "$run_dir/confirmation.jsonl"
python3 -m harness.native adaptive-smoke
```

第一条 `patrol/fit_traversal.py` 命令从随仓库保存的训练局复算已发布的权重。第二条使用新跑的专服记录。固定种子决定测试布局和出场顺序，游戏内角色和物理仍有随机性，重新实测时胜负可能变化。

第八版可按下列命令复算。给 `patrol/fit_squad.py` 的输出路径应为新文件。独立复验明确指定使用的模型，每条候选记录均保存模型的 SHA-256。

```sh
python3 -m unittest tests.test_squad tests.test_judge
python3 -m patrol.fit_squad results/patrol/squad-train.jsonl "$run_dir/squad-v8.json"
cmp "$run_dir/squad-v8.json" squad-v8.json
python3 -m patrol.route_native --duos --contract --start 4608 --count 32 --arms follow adaptive mixed --out "$run_dir/squad-train.jsonl"
python3 -m patrol.route_native --duos --contract --start 4800 --count 64 --arms follow squad --squad-model squad-v8.json --out "$run_dir/squad-confirmation.jsonl"
python3 -m patrol.route_native --report --duos --contract --start 4800 --count 64 --arms follow squad --squad-model squad-v8.json --out results/patrol/squad-confirmation.jsonl
python3 -m perception.door_probe "$run_dir/squad-door-probe.jsonl"
```

第九版在本目录复现。训练器先核对配置、原生 C# 决策与 24 次位置采样，再从四种配对分工的全部回报拟合两个阈值神经元。报告命令复核已保存的原始数据，重新运行原生回合时物理结果仍有波动。

```sh
python3 -m unittest tests.test_handoff tests.test_squad tests.test_judge
python3 -m patrol.handoff replay results/patrol/handoff-train.jsonl
python3 -m patrol.handoff replay results/patrol/handoff-train.jsonl --check-percent 65 --seconds 6
python3 -m patrol.handoff fit results/patrol/handoff-train.jsonl --model "$run_dir/handoff-v9.json"
cmp "$run_dir/handoff-v9.json" models/handoff-v9.json
python3 -m patrol.handoff report results/patrol/handoff-test.jsonl --model models/handoff-v9.json
python3 -m patrol.handoff transfer-report results/patrol/handoff-transfer.jsonl --model models/handoff-v9.json
python3 -m patrol.handoff radio-smoke
python3 -m patrol.handoff train "$run_dir/handoff-train.jsonl"
python3 -m patrol.handoff test "$run_dir/handoff-test.jsonl" --model models/handoff-v9.json
python3 -m patrol.handoff transfer "$run_dir/handoff-transfer.jsonl" --model models/handoff-v9.json --recycle-every 12
```
