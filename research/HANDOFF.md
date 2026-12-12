# Astra6.3 交接 · DDA 哨站精英与合约追猎者

**当前主线是让 N8/N9 在与玩家同等的感知条件下，按任务阶段学习何时改变团队职责。** 先用五人哨站整场记录检查职责机会、胜局影响和复跑波动，90 秒合约追猎另外核对。两项均需在独立专服开局中分别比同档主动手写至少高 10 个百分点，满足原配对显著性和公平要求，保留正式 AI 参照。训练、选模、验收按开局隔离。裁判全局信息只用于评分，首次动作分歧之后不能沿用旧胜负。地图发现、到达和消息量仅用于诊断，改选舱模型仍需满足既有地图门槛。暂停巡舱、出口、通报长度和寻路参数专项。

**日常复查先不开服。** 从仓库根目录进入 `research/guard-learning/duties`，运行 `python3 -B -m harness.research_check` 核对原有七份表。[原生复演已归档](guard-learning/duties/studies/native-replay.md)，`python3 -B -m patrol.native_replay --screen` 约 2 秒复查，`--rebuild` 约 6 秒重建。

## 本轮接手后的进展

已经完成下方原计划中的通信专项、移动校准、重新训练和地图筛选，并做了 72 局独立于训练的专服开发筛选。详见[计时巡舱实验](guard-learning/duties/studies/patrol-clock.md)。正式构建未改。新权重在原计时样本上通过地图门槛，换用新八局观察到的较慢时长后未通过。五人哨站三组均为 4/8，90 秒追猎候选 13/16，正式与主动手写均为 14/16。按采集前的约定停止晋级。

[路径短测](guard-learning/duties/studies/patrol-clock.md#153-号舱的路径对照)复现了追猎开局 18438 中的滞留。取消空规划使 12 秒内的无效规划从 48 次降到 0 次，角色仍留在 153。只在临时副本补上两侧门口的寻路点后，用正式 DLL 在四个新开局分别检查，原图 0/4 离舱，临时图 4/4 在两秒内采到离舱。正式地图未改。

[后续 88 局与离线筛选](guard-learning/duties/studies/patrol-map.md)已分开验证地图和策略。48 局地图任务中，临时补点图能双向通过 153，但各策略胜场变化方向不同。新的重试权重在慢速单人条件下只比主动手写高 1.58 个百分点，未达门槛。梯口抵达判定实验使无对手到达平台高度的角色从 2/12 增到 9/12，90 秒任务却只赢 6/8，原组 7/8。没有替换正式策略。

[离梯诊断与计时专项](guard-learning/duties/studies/ladder.md)新增 144 局。18446 中有 293 次刚跨入上层就在同一帧离梯，均未站地。第一版上行保护在新梯口开局把折返从 3/8 降至 0/8，但两图常规任务从 13/16 降到 11/16。限定目视接触的第二版在 24 组新开局中只触发 4 组，所有胜负变化都发生在未触发的配对。两版均停止晋级。原图和正式 AI 未改。

[平台移动与任务对照](guard-learning/duties/studies/platform.md)完成 212 局。固定终点验证了两条路线都能走出梯口。自主选择落脚点使 A 图的无对手移动完成数从 0/8 升到 8/8，B 图保持 8/8，但 48 局任务对照的两组胜场均无增长。第三次上行时尝试恢复，在 64 局新样本中只触发两次，四场新增胜利均未实际触发。按事前约定停止晋级。正式地图和 AI 继续保持原状。

[五人哨站与实测舱图](guard-learning/duties/studies/station-survey.md)新增 131 局五人任务和 30 局空服采样。复查[共同超时的开局](guard-learning/duties/studies/crew-opposition.md#哨站超时复查)后发现，角色接近目标时固定五秒上限可能让它提前转向。方向选择配合限时延长在 17041 将 0/4 胜改善为 3/4，17025 仍为 0/4。新开局直接对照手写只从 11/16 到 12/16，低于开发门槛。另测仅保留本船路点，选舱确有改变，胜场没有改善。两项均未部署。

24 张地图共 7,801 个本船路径点。离线改用矩形中心后，归舱差异由 202 个减少到 4 个，残余均属于两张图的运行时附加舱。分别用修正坐标和专服实际连接重新训练，慢速单人发现率均只比手写高 1.40 个百分点，未通过原筛选。

[首次选路与通报兑现](guard-learning/duties/studies/sector.md)完成两轮离线筛选。第二轮常规通过，慢速单人在六图多发现 179/6144 次，至少需 185 次。慢速通台双人完整计划独有成功 31 次，只报下一舱独有 36 次。按全部 79 个起点计算，慢速单人仅凭本人到访历史的期望改善为 3.239 个百分点，即使知道时长分布也最多改善 3.253 个百分点。慢速双人可参考计划的 39,252 次重选中，只有 4,940 次发送人如约完成前两段。等待实际换舱才给后面几舱让路，慢速组发现数仍为 1,708/4,908。正式配置保持不变。

[长舱过路与 48 局任务](guard-learning/duties/studies/crossing.md)完成 48 个隔离空场景共 120 段短测。126 远端到 128 实际要下梯绕行。取消首段超时后首次进入中位数为 10.24 秒。新开局复验按路径估时使远端到达从 0/8 改善至 8/8。五人任务中按路程、统一上限与原手写三组各为 11/16 胜。两种实验各新增两胜也各丢两胜，没有晋级。没有改动正式游戏。

[位置报告和队友计划的到达时间](guard-learning/duties/studies/reach.md)已完成。32 局手写开局中有 28 局出现首次重复报同一舱、本人仍往别处巡查。按本船路点估时，预计抵达时 2 局原人仍在且可行动，24 局已失效，2 局截断。没有据此改成收到重复报告就转向。新的到达顺序模型在六图两档均通过单人和双人相对手写及正式的发现率要求，小图也通过，但完整计划仍落后只报下一舱。首次出发重选使两档通台双人各多发现 69、74 次，后续一次重试又各少 4 次，两版均未通过。正式 AI 与地图不变。

[双人巡查和改道对照](guard-learning/duties/studies/duet.md)已完成 64 段路径观察、48 段策略对照和 16 段原组复测。同舱 32 段中，18 段在实收时有共用出口的计划，11 段两人都照此进入。按目的舱或按出口让路都从原组的 44 舱增到 51 舱，少于要求的净增 8 舱。原策略用同一种子再跑就有 52 舱。两种候选都停止晋级。正式 AI 和地图保持不变。

[双人起步和分工复验](guard-learning/duties/studies/dawn.md)新增 152 段。第一人等待另一人时可能提前走动，首次寻路和原生目标排序也各有随机等待。用测试副本同步放行，复测沿用同一开局的两种初始等待时间。16 组新开局两次原策略的首秒位置、速度、路点头均逐帧一致，但 12 秒达标舱集合只在 7 组完全相同。两次原组覆盖 56、54 舱，目的舱让路 55 舱，按出口让路 46 舱。两项都停止扩大，正式配置不变。没有新增五人任务或 90 秒追猎胜率证据。

[第二人发现、接报改道与分舱复核](guard-learning/duties/studies/second-contact.md)离线重判 80 局、3,155 个采样点。手写 32 局有 10 局超时，5 局未见第二人，另 5 局在第 4 至 26.5 秒已见到。未见之前没有新接受的末条报告能单独匹配第二人所在舱。按新报到的未访舱改道，两批手写超时中预计仍有人在场的机会分别为 0、2。等概率选首个出口也未通过十图筛选。没有新开专服或修改正式 AI。

[巡查起步和恢复](guard-learning/duties/studies/patrol-resume.md)已完成。20 次侦听且带报告线索的首段中断，下一次半秒采样均已恢复巡查，15 次沿用原目标，5 次已进入原目标。按本人最初目视状态估计首次巡查时刻，前后两批两档时长的预测都好于立即出发和统一抽取。加整段等待都变差。把前 16 组的两人实际时差用于十图对照，常规六图的完整计划和只报下一舱各发现 2,575/6,144 次，慢速完整计划只比手写多发现 85 次。补记出发前等待历史的版本也停止晋级。本轮没有新开专服、部署策略或更新正式模型。

[两次换舱和通报兑现](guard-learning/duties/studies/transit.md)已校准。知道当前巡查目标后，按本船路程估时在安静复验和五人回归都更准，但按出生位置提前预测在前批变差。两版通报兑现率和只在路线冲突时重选都没有通过十图对照。慢速原时差组中，后者比旧完整计划新增 67 次发现，也丢了 66 次，最终 2,240/6,144，手写 2,154，需 2,339。未开专服、未改正式 AI。

[首次选路分歧与剩余时间](guard-learning/duties/studies/first-difference.md)已完成。慢速原时差 67 次新增中 57 次只改首次分歧即可找回。对比五版选路，优先未访邻舱并按剩余时间打分达到 2,270/6,144，离 2,339 还差 69 次。再补记等待后为 2,267。固定路线按各自分配重抽标记后，完整相对只报下一舱的平均增益四组都为负。五版均停止晋级，无新增原生任务胜率。

[重复通报与邻舱遗漏](guard-learning/duties/studies/renewal.md)完成两批共 98,304 条离线配对。原生记录中重复消息对两秒内到目的舱有预测价值。三种更新规则和两种分组估时都未稳定提高发现率。旧追猎手写组两次失败都没有采到进入对方停留的相邻舱，另有四次胜利没有采到双方同舱。给邻舱额外权重使相邻静止标记更容易被找到，原分布四组都退步。六个候选均不晋级，未新增专服对局或改动正式 AI。

[补查 80 局的首次发现](guard-learning/duties/studies/renewal.md#首次记录与同舱的快速核对)发现两批手写开局中，开局没与驻军同舱的来访者各有 9/16 先被目视记录或只有目视记录。半秒采样有四个开局按同舱与按目视选出的较早组相反，其中三个在两秒采样下仍相反。

[逐帧核对与巡查重训](guard-learning/duties/studies/contact-frames.md)新增 32 局隔离专服记录。16 个新开局中有 15 位来访者起点不同舱，10 位跨舱先被目视，其中 7 位到终点仍未采到同舱。开关记录无法证明轨迹不变，仅在各自轨迹内部重采样。10 次跨舱首次目视中有 4 次来自普通驻军。按全队和按两人估计时加入邻舱均能降低误差，单看追猎者则两批均未胜过直接同舱。10% 个人表通过六图与小图，通台双人常速、慢速的完整计划却比只报下一舱少发现 23、4 次。接报后为邻舱分工也未通过。没有替换正式 AI。

[通报路径的增量信息](guard-learning/duties/studies/message-routes.md)复核 96 段空服记录。正式通报给出当前舱与目的舱，发件人剩余路径是裁判额外记录。两批复测 274 条有效路径有 243 条可按拟合表查到前四站，查到的全部相符。知道寻路是否就绪后，两批预测到访误差略降，第一批去掉一个开局即可翻转。

[队友寻路就绪与续行](guard-learning/duties/studies/readiness.md)已完成。原生 25 条重复报相邻舱且没有有效路径的训练样本只来自两条路线，均显示当前路径不可达，两批复测没有这种组合。未新增通信字段。采用本人确实到达首站才优先续行、已访问舱取消优待的规则后，六图双人发现数从 2705、2135 提高至 2760、2178。单人、双人相对手写和正式版的增幅以及小图都过线。通台常速完整计划 2249 对下一舱 2234，慢速 1757 对 1774。慢速差 17 次，未晋级整场验收，正式模型未动。

[逐站复查](guard-learning/duties/studies/readiness.md#逐站与首次分歧)显示慢速第四站在 1018 次有效分歧中有 944 次发件人在两条轨迹里都未进入该舱。只在立即改出口时才采用远期站位的版本使常速到达后改选率略升，已停止。

[连续通报与同舱分头](guard-learning/duties/studies/receipt-history.md)已完成。实收历史提高了两档到达时间的预测精度，用来改选路线的两组选模都未通过。出发时主动分头的版本通过六图和小图的总发现率条件。六图通台完整对下一舱，常速 2267 对 2244，慢速 1766 对 1768。相对不改出口，积分发现率常速增加 0.811 个百分点，慢速降低 0.415 个百分点。只有改道者走到时损失最大。另用新开局按出口后方舱数决定是否分头，慢速选模仍比一站少发现 10 次。没有晋级、开专服或改动正式 AI。

[单次展开通报](guard-learning/duties/studies/receipt-history.md#单次通报能改变多少)的慢速选模四组，即使事后知道该不该展开，一条指定消息的收益上界也只有 0.086 至 0.166 个百分点。已停止逐条调条件。[复查 80 局五人任务](guard-learning/duties/studies/contact-outcomes.md)发现，第一次采到全队记录了任一来访者全部在第 30 帧。21600、21613 两种对照策略都独赢，手写反而更早记录齐两人。首次目视不足以替代任务结果。

[首次目视后的巡查与导航](guard-learning/duties/studies/after-contact.md)已复查七个胜负变化的开局。21600 批的八个胜负变化中，三次没有实际延期，另五次在延期前两版已经走出差异。A 图 155 到 157 有一处可重复的寻路问题。只在临时图调低 328 号路点，低位单角色从 0/8 到 8/8。24 局五人回归的五秒内到达从 0/12 到 7/12，整场从 8/12 到 12/12。六个已知开局中仅两个能连续两次复现到达改善，少于要求的四个。正式地图、DLL 和策略均未更换。

[巡查中断、计时和入口复查](guard-learning/duties/studies/movement-gaps.md)新增 64 局五人观察和 32 段单角色短测。155 的 23 个中断区间里，4,020 次更新中 4,013 次交还原生紧急任务。把这段时间还给巡查没有改善指定路线。另一类路径处理中断在 19 到 320 的专项里，暂缓计时让到达从 0/8 增到 5/8，只有一个开局稳定改善，16 局均未赢。两项均未晋级。原图 398 和 138 在所测起点双向没有取得有效路径，138 与 373 则能双向通过。正式地图、DLL 和策略均保持不变。

[连续寻路失败与改道](guard-learning/duties/studies/path-wait.md)已复核旧 80 局、另 16 局和原图 64 局复跑。旧多出口段连续五次取不到节点后仍有一次恢复。要求实际给出未访备选时，各档都没有两个开局支持提前改道。另一种从选舱算起的复核只在同一条连接上复现，停止筛选固定等待时间。正式 AI 未改。

[双人分路复查](guard-learning/duties/studies/path-wait.md#两人有机会分路时实际走到了哪里)用 `python3 -B -m station.joint_patrol --repeat` 重判。两人都在请求移动、且有人有选择时，旧手写 80 次中 3 次同目标，后批手写 37 次中 5 次同目标。选择两个不同新舱、可看满五秒时，两人都到达的次数分别是 19/36、2/13。按决定计数，不能当作独立开局或胜率。

[分路后谁实际到过](guard-learning/duties/studies/split-arrival.md)已经复查上述 17 和 11 次决定，分别来自 11 和 7 个开局。后批逐帧补回 3 次进舱，双人都到为 3/13。两批半秒未到的 38 人次中 34 次有过有效路径。原组与变体相同起终点、相同时刻的 15 次对照，4 次改变到达人数，整场结果都没变。另查 96 段双人实收，两批复测共 5 次适合检查的相邻舱改向，原目标后来都有人进入。没有采用自动接手。

[重选时计算剩余时间](guard-learning/duties/studies/split-arrival.md#训练与选模)四组离线训练中，连续收到同一起点与首站的版本进入选模。慢速实际发现 1628 对一站 1618，按预定分布积分却少 3.55 次。未进入原八图和任务验收。正式 AI、地图、权重和 DLL 不变。

[整场末段的字段核对](guard-learning/duties/studies/split-arrival.md#整场末段的字段核对)可用 `python3 -B -m station.split_arrival --forks` 复查。五人两批手写的 19 个超时开局都出现过至少一次有备选的自主巡查，且决定后可观察五秒。旧 90 秒追猎的两个手写失利只有舱位变化与终场回执，不能倒推当时的选择。

[首次选舱与五秒复查](guard-learning/duties/studies/first-choice.md)已完成。五人两批手写的超时组分别有 3/10、2/9 局在半秒采样中出现折返，未发现明确有未访备选仍主动选回已访舱的证据。后批逐帧补回两次进舱，三次看似未到就改向只剩一次。追猎原手写复跑 4 局，72 次决定都对上首次移动，半秒末只能对上 64 次。3 局胜负与原记录不同。暂缓把队友刚报的舱计为已访的四种方案均未通过离线训练。原八图和独立任务未开新一轮，正式构建不变。

[同一首段的首次分歧](guard-learning/duties/studies/first-choice.md#复跑能否复用胜负)也已核对。19 对中 8 对同舱不同目标，均为一侧换成 `Listen`、另一侧仍在巡查。6 对同舱同目标但请求不同，有记录的 4 对均存在原生任务接管。3 对舱号先不同，2 对在这五秒里没有分歧。不要把上述 14 对都解释为重新选路。

[巡查换任务与剩余行程](guard-learning/duties/studies/interrupted-travel.md)复查了 48 局五人、4 局追猎和 24 局无对手记录。85 个可看满两秒的首次中断中，恢复巡查 70 次，发出新请求 66 次，换舱 41 次。按动作估时没过后批半秒核验。按路程分组在同两张图上的预测有改善，四种队友通报计分都未通过慢速训练。另将目标图从拟合数据完全排除，用本人当次坐标的四项预测误差都比原时钟低，靠上个舱和舱中心推算的只改善一项。未改正式模型。

[固定表更换起点](guard-learning/duties/studies/interrupted-travel.md#固定表结果)进一步核对了两张图。未观察到上个舱号时 19/31 段距离分组不同，已有入口时为 20/105。使用第零帧位置没有稳定改善。固定各自的概率表，本人当次坐标在八项对照中均降低误差，但半秒末可能已经在移动。

[选舱瞬间和两轮选模](guard-learning/duties/studies/decision-origin.md)已完成。旧 85 个对齐回执只有 36 个上一拍在同舱。原 16 个开局重采 170 次决定，六秒完整 112 次，逐帧可多判定 30 次。决策坐标未通过整图留出，保留原模拟时钟。首次相遇的第 3 项、仅减半第三站起移动部分让路折扣的第 4 项分别通过训练，在慢速选模图上完整相对一站的预期差为 −3.076、−0.462 次。均停止，未送八图或独立任务。正式构建与地图不变。

[分路后机会与成对估分](guard-learning/duties/studies/opportunities.md)已完成。慢速四站进入更多新舱，每舱的移动标记相遇概率下降，新增数量未能抵消损失。比较全部出口的第 2 项通过原八图筛选，六图通台相对原一站常速多发现 65 次、慢速多 28 次。新开局慢速单人只比手写多 179/6144 次，离门槛差 6 次。给一站同样的估分后，四站反而少 23、36 次。没有扩充正式通报或更换正式策略。

[原生一站估分与复用对照](guard-learning/duties/studies/native-projection.md)已完成。64 局主批旧一站覆盖 46 舱，复跑 37，新一站 52。新组 23 次实际改选，14 次在下一次选择前或当帧进入新舱。A 图增加 7 舱，B 图少 1 舱。低于原开发要求，没有部署。另采 32 段成对计时和 8 局空场复查。首轮打印汇总失败的 8 段单列。

[决定前的绕行判断与双人清场](guard-learning/duties/studies/detours.md)已核对 144 段共 1,354 次真实选路。B 图缺少本船直接连边的 79 条可判路径全要绕行。新批其中 13 次实际到达，旧批另有 11 次未到目的舱但途中新增覆盖。允许从上一舱起步虽能识别 B 图全部绕行，却误报 92/434 条直达。没有把这些规则加入正式策略。

[起步实收与本人计划对照](guard-learning/duties/studies/opening-reply.md)已完成。144 段原生轨迹中，55 段在首报后 4 秒内走出同一出口。新批常速通过地图筛选，慢速通台四站与一站各有 17 次独有发现，未通过。更换一站估计方法后，收件人只用自己的原计划补全首站，在三批八图两档共 49,152 次可重选的同步起步中，与实收四站的出口、轨迹和结果完全相同。后续三站的四种权重均未过慢速训练。未更换正式策略或通信。

[分舱与错时的计划推算](guard-learning/duties/studies/peer-inference.md)已完成。六图慢速原时差通台组有 20,355 次可比较的决定，后三站有 2,941 次推算不同。实收四站相对推算首次改出口 110 局，多找 2 次、漏掉 6 次。全频道 6,144 个开局中，三套固定方案的发现并集 2,332 次，比基线加三个百分点少 7 次。同舱同步起步的首报仍可完全推算。未修改正式策略或地图。

[第一次改向与通报反馈](guard-learning/duties/studies/peer-deadline.md)已复核 49,152 次配对测量。直接让出第二站后，训练图和选模图分别新增 51、49 次按时到达，全部伴随队友提前改选。两组实际发现分别净减 17、21 次。新开局中缩短预测、保留相邻舱、两者合用均未通过四组训练条件。未晋级，未开服。

[改道和改报的四组对照](guard-learning/duties/studies/peer-signal.md)复用原轨迹，仅补算 8,703 条分歧的暂缓分支。直接让路时不发出口，训练图和选模图分别净少发现 6、2 次。保持原路线时不发出口分别净少 9、15 次。保留首站通报。新增三种反馈预测权重均未通过训练。144 段原生双人轨迹中有 89 次未换舱改报，其中 51 次在本段结束前给对方提供了使用机会。

[1,354 次原生复演与 20 段出口检查](guard-learning/duties/studies/native-replay.md)均已完成。85 次可用选择的原始记录全部复现。仅留位置后 51 段有 9 段改变选择。保留本人计划的新规则仅改变原组 1/16、复跑组 2/16 个开局，未扩大。保留六图、慢速单人、通信和两项独立任务验收要求。用[配对预算](guard-learning/duties/studies/paired-design.md)规划独立样本量。

**如何缩短等待**

- `python3 -B -m patrol.peer_signal` 约 1.7 秒重判四组，加 `--rebuild` 约 7.44 秒仅重建两组新分支。若改动了基线，先用 `python3 -B -m patrol.peer_deadline --rebuild` 检查原分歧清单。新权重用 `python3 -B -m patrol.peer_signal --screen --rebuild` 约 24 秒重算。原生记录用 `python3 -B -m patrol.native_signal --details` 约 2.1 秒复查。均无需开服。

- `python3 -B -m patrol.peer_deadline --direct` 约 1.5 秒，从归档重判一次改向的反馈。省略 `--direct` 看全部分歧，改用 `--windows` 只读固定规则训练表。分歧记录、固定规则各加 `--rebuild` 分别实测 16.72、26.80 秒。均无需开服。

- `python3 -B -m harness.research_check` 实测 0.05 秒核对交接版正式文件和归档。加 `--replay` 共 2.56 秒，重判 64 局原生计时和 144 段双人轨迹。加 `--rebuild` 共 53.55 秒，离线编译一次并逐字节核对七份表。只重建分舱推算可用 `python3 -B -m patrol.peer_inference --rebuild`。这几种检查都不会启动专服。

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.exit_overlap` 约 2 秒核对首报与 467 次后续选择。运行 `python3 -B -m patrol.opening_reply` 约 0.02 秒复核已生成的结果，加 `--rebuild` 约 43.30 秒重建六份表。以上均无需开服。[通报和配对复核](guard-learning/duties/studies/opening-reply.md#离线复核与下一步)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.detours --missing` 约 2 秒检查 144 段，`python3 -B -m patrol.scene_roster` 约 0.25 秒核对双人复用。A 图有一局编号匹配但对象引用检查未通过。新对照 A 图 4 对全重开，多用 9.41 秒。B 图 4 对累计省 40.77%，两段覆盖集合一致从 3 对降到 2 对。双人测量和任务对照仍每局重新加载。[计时约定与复查](guard-learning/duties/studies/detours.md#按对象核对的计时)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.native_projection` 约 0.56 秒复核 64 局，`--paths` 检查绕行。用 `python3 -B -m patrol.paired_reset --details` 核对 32 段计时，`--empty` 核对八局空场。主批加载和退局占 74.62%。将外部状态核验从每 30 帧减至 60 帧未稳定提速。B 图尝试清场复用的四对累计省 30.68%，A 图四对均需重开。保留分图结果，双人不全局开启复用，任务验收仍逐局重开。[实测成本](guard-learning/duties/studies/native-projection.md#等待花在哪里)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.pair_forecast` 约 0.20 秒核对三轮筛选、迁移和复测，`python3 -B -m patrol.native_forecast` 约 3.10 秒回放 96 段专服实收，`python3 -B -m patrol.opportunities` 约 4.55 秒重判 39,312 对盲走轨迹。改过规划逻辑时加 `--rebuild`。三条均无需开服。[计时和适用范围](guard-learning/duties/studies/opportunities.md#复核和下一步)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.native_origin` 约 1.49 秒重判 16 局决定帧和采集耗时。本次四个隔离实例各连跑四局，从启动到退出共 117.21 秒，单局中位 15.01 秒。开局到准备完成占单局计时累计的 55.49%，取回逐帧数据只占 0.16%。相同开局有 4/16 对终场结果不同。先离线验表和重算，只有缺新轨迹才开服。下次开服优先分开计时加载、角色就绪和初始读数。[命令和计时范围](guard-learning/duties/studies/decision-origin.md#专服耗时和离线复核)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m station.interrupted_travel` 约 0.6 秒复查实际恢复，`python3 -B -m patrol.quiet_clock --cross-map` 约 1.2 秒核对跨图误差，`python3 -B -m patrol.waypoint_order --rebuild` 约 12.72 秒复建四种双人训练对照。全程不开服。[八条复核命令和计时范围](guard-learning/duties/studies/interrupted-travel.md#离线复核)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m station.first_choice --repeat` 约 1.83 秒复查 48 局手写和 64 局复跑，排除实验计时和短测后 38 局可比较整场。19 对首段相同中 3 对胜负不同，不能据此提前结算。运行 `python3 -B -m patrol.hunt_choices` 约 0.04 秒复核 4 局导航和两个终点，真实两服成功批次为 54.92 秒。运行 `python3 -B -m patrol.reported_visit --rebuild` 约 10.43 秒重训并核对本轮结果。以上命令均无需开服。[记录、构建和计时范围](guard-learning/duties/studies/first-choice.md#训练结果与成本)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m station.split_arrival --repeat` 约 2.17 秒复查 160 局。`python3 -B -m patrol.changed_destination` 约 2.63 秒复查 96 段收报。用 `python3 -B -m patrol.replan_window --rebuild` 约 14.48 秒重跑训练和选模，无需专服。

- [完整开局队列](guard-learning/duties/studies/opening-queue.md)可选。历史 240 局四服回放合计估计省 2.68%，两批反而更慢。执行 `python3 -B -m harness.queue_timing` 约 0.40 秒复核。真实两服 6 局从启动到退出 70.92 秒，证明配对、原裁判与续跑可用，未实测新旧排程的提速比例。此次用的是原有两组，不能计入新候选验收。

- 在 `research/guard-learning/duties` 执行 `python3 -B -m station.path_wait` 约 0.63 秒重判 96 局，增加 `--repeat` 约 2.09 秒连同 64 局原图复跑一起核对。加 `--maps` 可复查图与上一轮迁移成绩。模拟中的停留不能当作真实寻路失败。

- [专服开局计时与错误处理](guard-learning/duties/studies/empty-water.md)可用 `python3 -B -m patrol.empty_water --pairs` 约 0.13 秒重判。12 对单角色短测只载主船累计耗时减少 60.96%，到达分类一致，但全船物品有差异，未替换默认流程。研究采集器现在能从同一进程的新日志识别开局协程异常，复现已知错误用时 1.62 秒。正常开局与缺少明确异常的慢加载保留原时限。

- 在 `research/guard-learning/duties` 运行 `python3 -B -m station.movement_gaps`、`python3 -B -m station.junction_delays` 和 `python3 -B -m patrol.entry_points`，本机约 0.67、1.16、0.57 秒。只诊断早期控制器中断时，十秒窗口与整场的判定 11/12 对一致，累计单局计时减少 9.15%。保留完整终点用于任务表现比较。不要将十秒截断计作平局。[计时边界](guard-learning/duties/studies/movement-gaps.md#逐帧结论和等待时间)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m station.after_contact --controls`、`python3 -B -m patrol.step_height` 和 `python3 -B -m station.height_regression`。本机约 0.58、0.16、0.53 秒，均不开服。确需新轨迹时，同图单角色三段短测在清场复核通过后复用，失败就重新加载。16 组中位数从 40.57 降到 20.39 秒，累计节约 49.7%，48 对到达判定一致，到达帧有差异。五人任务保持逐局重载，本轮四服并行 24 局共 107.37 秒。[复用范围和异常复测](guard-learning/duties/studies/after-contact.md#隔离场景的实测与复用成本)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m station.contact_outcomes` 约 0.09 秒重算 80 局的目视与整场结果。用 `python3 -B -m patrol.single_receipt` 核对单次展开记录，加 `--rebuild` 约 7 秒重建。

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.departure_value` 约 0.2 秒复核八图、首段分组和后续选模。用 `python3 -B -m patrol.receipt_order` 约 0.2 秒复核到达估计与两轮选路。重新模拟见[分阶段复算](guard-learning/duties/studies/receipt-history.md#复算与后续)。用 `python3 -B -m harness.paired_design` 开服前比较假设下的样本量和运行顺序。默认假设只作演示，不据此启动对局。

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.keep_difference` 约 0.2 秒核对本轮逐站归因及上游筛选，`python3 -B -m patrol.plan_tail` 约 0.2 秒核对另一次后续计划实验。快速核对检查归档和分组关系。需要重建时使用[各阶段命令](guard-learning/duties/studies/readiness.md#复算与后续)的 `--rebuild`。本轮没有启动专服。

- 日常先在 `research/guard-learning/duties` 运行 `python3 -B -m station.contact_frames --seed 21609`，约 0.4 秒复检 32 局。用 `python3 -B -m station.contact_attribution` 按观察者拆分，`python3 -B -m patrol.message_routes` 复算 96 段。个人表与接报对照分别用 `python3 -B -m patrol.contact_history` 和 `python3 -B -m patrol.contact_pair` 验表，均少于 0.1 秒，加 `--retrain`、`--rebuild` 约 31、7 秒。确需新轨迹时，四服并行、每服连续四局，局末集中压缩回读。本轮新 16 局含启动与退出共 97.21 秒，单局计时中位数 17.16 秒，读回中位数 0.024 秒。尚无同局优化前后对照。[实测与命令](guard-learning/duties/studies/contact-frames.md#复算与耗时)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.renewal` 约 0.07 秒核验两批记录，加 `--rebuild` 约 28 秒重新模拟。`python3 -B -m patrol.native_renewal` 重判 96 段实收消息约 2.66 秒，`python3 -B -m patrol.hunt_neighborhood` 重判 48 局追猎约 0.01 秒。`python3 -B -m station.contact_clock` 比较 80 局两种首次发现时刻约 0.26 秒。`python3 -B -m patrol.adjacent --rebuild` 约 14 秒重建邻舱对照。[通报与邻舱复算](guard-learning/duties/studies/renewal.md#复算与下一步)
- 仅需判断两项任务是否能同时通过时，用 `python3 -B -m harness.joint_budget` 回放旧排程。按四个完整开局一批先跑追猎，旧候选在 36/144 局时已无通过可能，可省 108 局。这是历史计算，未实测新局墙钟。要报告两项完整胜率时仍需全跑。[联合验收条件](guard-learning/duties/studies/renewal.md#两项任务同时通过需要多少局)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.first_difference` 约 1.6 秒复核 40,960 条配对记录。运行 `python3 -B -m patrol.novel_exit` 和 `python3 -B -m patrol.marker_allocation` 分别约 0.22、0.16 秒。最后一条加 `--rebuild` 约 4 秒重建十图路线和两种各 256 组标记重抽。[命令和解释](guard-learning/duties/studies/first-difference.md#复算命令)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.promise_screen`，约 0.16 秒检查两张十图表。加 `--replay` 约 4.06 秒从原始记录复算换舱和通报，加 `--rebuild` 约 21.15 秒完成复算、编译和两轮十图对照。[复算命令](guard-learning/duties/studies/transit.md#复算)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m station.resume` 复核两批巡查中断，`python3 -B -m patrol.onset` 从历史移动记录重建换舱预测，两条各用时不到一秒。`python3 -B -m patrol.schedule --rebuild` 约 8.6 秒重建十图错时出发对照，省略 `--rebuild` 约 0.11 秒验表。[离线复算](guard-learning/duties/studies/patrol-resume.md#离线复算)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m station.second_contact --seed 21608`，约 0.14 秒重判 80 局并展开一组。执行 `python3 -B -m patrol.first_fork --rebuild`，约 5.9 秒从地图重新生成首步与分舱对照。省略 `--rebuild` 可直接验表。[诊断与命令](guard-learning/duties/studies/second-contact.md#复算)
- 用 `python3 -B -m harness.pair_budget` 按每四个开局一批回放旧任务。若只判断能否满足原采用条件，即使余下全部独赢也不能过线时可省去后续批次。历史排程估算可少开 24/144 局，未测墙钟节省。需完整结果或只做开发筛选时继续原计划。[批次上限](guard-learning/duties/studies/second-contact.md#批次何时可以少开几局)

- 在 `research/guard-learning/duties` 执行 `python3 -B -m patrol.dawn --seed 21909 --seconds 3 6 9 12`，重判本轮 152 段数据。原生开局的取值和同组复测的时钟均保留在归档。先定位最早不同的输入，再决定是否值得取新轨迹。[原生起步与配对复测](guard-learning/duties/studies/dawn.md)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.duet --seconds 3 6 9 12`，约 1.11 秒重判 128 段已有轨迹。另加 `--dwell 30` 可比较连续停留半秒的结果。双人 12 秒新短测同场复用中位数 3.246 秒，重新加载加采集 9.947 秒。41 次清场有 6 次未通过，已冷加载补齐。策略对照和正式任务不沿用上一组场景。[计时与限制](guard-learning/duties/studies/duet.md#等待时间和复算)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.reach` 核对预计抵达时的报告有效性，`python3 -B -m patrol.order` 复算选模和三组对照。两者各不到一秒，后者加 `--retrain` 约 12 秒重建并核对全部结果。[实验记录](guard-learning/duties/studies/reach.md#复算)

- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.crossing --seconds 5 9 10 11`，本机约 0.7 秒核对 120 段短测、48 局五人任务和指定固定时限。仅在首次可能改变决策前复用轨迹。两批实测清理加复测 12 秒模拟的中位耗时分别为 2.39、2.36 秒。[归档与复采](guard-learning/duties/studies/crossing.md#复算与复采)
- 在 `research/guard-learning/duties` 运行 `python3 -B -m patrol.coverage`，本机约 0.4 秒复核两轮筛选、通报、上界表与两个真实岔路。加 `--retrain` 约 13 秒重新生成并核对两份模型及七份结果。均不开服。[首次选路复算](guard-learning/duties/studies/sector.md#复算与下一步)
- 在 `research/guard-learning/duties` 目录运行 `python3 -B -m station.replay_survey`，本机 1.49 秒重判本轮 161 局及两套地图筛选。追加 `--retrain` 会连同两套地图重训一起核验，本机 14.59 秒。[七批专服归档](guard-learning/duties/archives/station-survey-native.zip)
- 只重判旧数据时，在仓库根目录运行 `python3 -B research/guard-learning/duties/patrol/replay_clock.py`。本机重判 530 局用时 3.97 秒，追加 `--workers 1` 串行用时 12.51 秒，17 份报告一致。追加 `--platform-only` 只查最近 212 局，用时 1.85 秒。
- 重训与地图结果核对在 duties 目录运行 `python3 -B -m patrol.check_moves`。重复走同一条固定路线时可用[隔离空服短测](guard-learning/duties/studies/platform.md#复算和重新采集)。每段 8 秒模拟，首段加加载中位数 9.821 秒，清理加复测 1.754 秒。独立复跑完整命令，含创建和清理共 94.38 秒，8 局完成 40 段。
- 新策略的任务验收仍需新轨迹。四个隔离空服并行、批内换局、每 30 帧核对原生舱号。同图连续换局没有稳定提速，不按地图重新排序。[分阶段计时](guard-learning/duties/studies/ladder.md#分阶段耗时与复算) · [无对手采集与视线读取顺序](guard-learning/duties/studies/patrol-clock.md#采集速度与独立校准)

## 原始交接与历史基线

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

## 接手时的实验计划

1. **先校准快速训练器的通信和移动。** 两张 DDA 图的八局安静专服中，不同频道却同舱的追猎者在首次分开前各实收 3 条报告。33 段可评估的相邻舱指令只有 14 段在两秒内观察到抵达。快速训练器把断台当完全静默，并按每两秒抵达一舱推进。先用这批记录校准，再用独立的无对手开局检验。地图图结构无法表达朝向和遮挡时，可把完全静默与同舱允许通报作为两种假设分别报告。[通信与到舱采样](guard-learning/duties/studies/itinerary.md#用正式构建校准通信和到舱时间)
2. **核对双方实际收到的消息。** 八局中有五局，首帧的发送数比对方实收多一条，之后差额保持不变。追猎者首次观察前尚未建立舱图，会提前返回。研究时以收件人计数判定模型可用的信息。用接收端初始化前后的单帧复验区分计数和实际丢报，再决定是否改游戏代码。[报告分发](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/GuardSystem.cs) · [接收端](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/HunterPatrol.cs)
3. **再冻结候选和独立验收。** 保留四张图训练、两张图选模的分割。沿用该研究的门槛，六张迁移图单人、双人对手写与正式模型均至少提升 3 个百分点，小图回退不超过 3 个百分点。满足地图门槛后，用新种子、相同装备和同档主动陪练做专服任务对照。沿用相对主动手写至少提升 10 个百分点和预定的配对显著性要求，分别报告哨站与 90 秒追猎结果。已公开的留出开局可以回归，下一项独立验证应另取开局。[巡舱筛选标准](guard-learning/duties/studies/itinerary.md) · [专服验证设计](guard-learning/duties/studies/crew-opposition.md)

## 接手后先跑的检查

从 DDA 仓库根目录执行以下命令。需要 Python 3、.NET SDK 和本机 DDA 与原版地图文件。结果写入新临时目录。下面的回放均读取已采集数据，可在游戏关闭时运行。

```sh
cd research/guard-learning/duties
python3 -B -m harness.research_check
python3 -B -m patrol.peer_signal
python3 -B -m patrol.peer_signal --screen
python3 -B -m patrol.native_signal --details
python3 -B -m patrol.native_replay --screen
python3 -B -m patrol.peer_deadline --windows
python3 -B -m patrol.peer_deadline --direct
python3 -B -m patrol.peer_inference --radio connected
out=$(mktemp -d)
python3 -B -m unittest discover -p 'test_*.py'
python3 -B -m patrol.exit_overlap
python3 -B -m patrol.opening_reply
python3 -B -m patrol.detours --missing
python3 -B -m patrol.scene_roster --diagnose
python3 -B -m patrol.scene_roster
python3 -B -m patrol.native_projection
python3 -B -m patrol.native_projection --paths
python3 -B -m patrol.paired_reset --details
python3 -B -m patrol.paired_reset --empty
python3 -B -m patrol.pair_forecast
python3 -B -m patrol.native_forecast
python3 -B -m patrol.opportunities
python3 -B -m patrol.decision_origin
python3 -B -m patrol.native_origin
python3 -B -m patrol.first_meeting
python3 -B -m patrol.first_meeting --moving
python3 -B -m station.interrupted_travel
python3 -B -m patrol.interruption_clock
python3 -B -m patrol.departure_clock
python3 -B -m patrol.waypoint_clock
python3 -B -m patrol.quiet_clock
python3 -B -m patrol.quiet_clock --cross-map
python3 -B -m patrol.quiet_clock --fixed
python3 -B -m patrol.waypoint_order
python3 -B -m station.first_choice --repeat
python3 -B -m patrol.hunt_choices
python3 -B -m patrol.reported_visit
python3 -B -m patrol.dawn --seed 21909 --seconds 3 6 9 12
python3 -B -m patrol.duet --seconds 3 6 9 12
python3 -B -m patrol.coverage
python3 -B -m patrol.crossing
python3 -B -m patrol.report_window
python3 -B -m patrol.reach
python3 -B -m patrol.order
python3 -B -m station.resume
python3 -B -m patrol.onset
python3 -B -m patrol.schedule
python3 -B -m patrol.promise_screen --replay
python3 -B -m patrol.first_difference
python3 -B -m patrol.novel_exit
python3 -B -m patrol.marker_allocation
python3 -B -m patrol.renewal
python3 -B -m patrol.native_renewal
python3 -B -m patrol.hunt_neighborhood
python3 -B -m station.contact_clock
python3 -B -m station.contact_frames
python3 -B -m station.contact_attribution
python3 -B -m patrol.contact_history
python3 -B -m patrol.contact_pair
python3 -B -m patrol.message_routes
python3 -B -m patrol.readiness
python3 -B -m patrol.continuation
python3 -B -m patrol.keep
python3 -B -m patrol.keep_length
python3 -B -m patrol.keep_difference
python3 -B -m patrol.plan_tail
python3 -B -m patrol.receipt_history
python3 -B -m patrol.receipt_order
python3 -B -m patrol.shared_departure
python3 -B -m patrol.departure_value
python3 -B -m patrol.single_receipt
python3 -B -m station.contact_outcomes
python3 -B -m station.after_contact --controls
python3 -B -m patrol.step_height
python3 -B -m station.height_regression
python3 -B -m station.movement_gaps
python3 -B -m station.junction_delays
python3 -B -m patrol.entry_points
python3 -B -m harness.paired_design
python3 -B -m patrol.adjacent
python3 -B -m harness.joint_budget
python3 -B -m station.second_contact
python3 -B -m patrol.first_fork
python3 -B -m harness.pair_budget
python3 -B -m station.contract_replay
python3 -B -m perception.obstacle_replay
python3 -B -m patrol.itinerary_native report results/patrol/itinerary-native.jsonl.gz
python3 -B -m harness.maps "$out/maps.json"
dotnet build DutyTraining.csproj -c Release -o "$out/bin" -p:NuGetAudit=false
DOTNET_ROLL_FORWARD=Major dotnet "$out/bin/DutyTraining.dll" itinerary-duration-test "$out/maps.json" models/itinerary-duration.json > "$out/duration.jsonl"
cmp "$out/duration.jsonl" results/patrol/itinerary-duration-transfer.jsonl
```

预期结果为 384 项 Python 测试通过。同步出发的 12 秒覆盖按原组、目的舱、出口、复测依次为 56、55、46、54。上一批双人 12 秒覆盖汇总按原组、目的舱、出口和原组复测顺序为 44、51、51、52，合约回放能重判三个场景和各自的三波追猎者，巡舱专服回放汇总为 33 段、24 段观察到抵达、14 段在两秒内抵达。最后的 `cmp` 成功时无输出。要重判表中的两组任务胜场，先按[历史归档说明](README.md#运行历史归档)设置临时导入目录，再解压同档安保归档，按包内 README 的 `wing.py ... report test` 和 `hunt.py ... report` 执行。包内脚本的 duties 参数仍指向上面的工作目录。[同档安保专服归档](guard-learning/duties/archives/crew-opposition-native.zip) · [其余实验和文件索引](README.md)
