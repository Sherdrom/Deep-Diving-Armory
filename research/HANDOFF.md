# 守卫学习研究交接

**长期目标**是建立一套能够自主训练、自主对抗、自主评估和持续进化的 AI 系统。阶段复盘看系统能否自动生成对局、训练新版本、对固定及历史对手独立评估，并依据结果晋级或回退。五人哨站和 90 秒追猎仍须分别通过下文的独立实服验收。

**长期分工。** [AI 自主训练 · 工程开发](t3-thread://v2/582e6181-71dc-4c89-af3f-a4dbe42f72e9/mcp:launch:6c92131480e02c1242f4fe9ad6174493aaf987388b02bbcf9b11d5eeb423f8eb) 负责引擎、模型与训练框架、接口、工程自测和缺陷修复。[AI 自主训练 · 训练](t3-thread://v2/582e6181-71dc-4c89-af3f-a4dbe42f72e9/mcp:launch:b01c778d8a39d734dcf4c8809851a6f92e0dd81b5a35bde04324ad265d6eb773) 负责在冻结版本上训练、对抗、独立验证和复现，发现缺陷时保留失败证据交工程修复。[AI 自主进化 · 方向与评审](t3-thread://v2/582e6181-71dc-4c89-af3f-a4dbe42f72e9/mcp:launch:65d424ad9f6fd82bf24d00c87d19c1c8ec658b2a2ea3f3dd0e953be842aa655c) 负责选题、预算、判据、独立裁决和提交协调。两条研发线可并行，训练验证使用只读快照与独立输出目录，避免同时写入同一份材料或争用专服。

**本地提交约定。** 用户已授权每个工程里程碑完成后提交对应源码、测试和说明，每三轮系统复盘时整理并提交研究成果与交接。工程和训练验证分别提交。交付时列明文件清单、冻结版本与摘要、检查结果、库外归档和仍在写入的文件。评审统一操作共享 Git 索引，按清单暂存已完成的改动，逐批核对差异、执行 `git diff --cached --check` 和相关测试，再做本地提交。保留未完成和无关改动，批量训练数据、运行日志和模型快照留在库外。未经用户另行明确指示不推送。

**轮次交付。** 两条研发线在归档和全部写入结束后核对评审状态，确认 `auto` 且可发信时按轮次去重，直接排队通知一次。权限不符或发送失败则仅在最终答复交付，不重发、不等待、不自行续题。同一局部问题最多连续两轮，每三轮整体复盘，无新证据则换方向或暂停。

**后续开服约定。** 从第 104 轮起，所有无头测试专服必须在隔离副本显式设置唯一的 `RequireAuthentication=False`，不依赖 Steam 正版验证。启动前回读实际配置，缺失、重复或覆盖均拒启。保持 `IsPublic=False`、强随机口令，关闭 UPnP 和自动重启。用户已授权评审按证据决定是否安排本机隔离、非公开、随机密码保护的纯 AI 专服实验，无需逐轮再向用户请示。评审在当轮派题中明确预算与停机条件。研发不自行开服或续题，不碰现有客户端、正式模组和存档，收尾必须核实关服。

**加载期约定（第 106 轮起）。** 开局加载与正式对局分相。仅在 `start_sub_test` 正常受理后、首次确认 `inRound` 前，每局加载最多等 180 秒墙钟，成功即继续。只在同一归属 PID、同局键、隔离不变且明确返回 `update-timeout` 时，间隔重查只读 `game_status`。缺测不能算零客户端，先核健康、空服与局身份。不重发、不重启，不改插件全局超时。进程退出、换 PID、隔离失效、真人接入、非过渡错误或超限立即停，入局后严格保护不变。保留 `RequireAuthentication=False`。本条不单独授权开服。

**内存调度约定（第 127 轮起）。** 用户要求由 macOS 管理普通内存压力。新批次的启动、运行和回放共用[压力判断](guard-learning/host_guard/macos_pressure.py)。正常和警告均允许继续，警告保留原始读数。严重压力立即阻止新任务，已运行任务若连续 5 秒仍严重则停批，恢复后重新计时。5 秒为评审初始值。保留读数异常、磁盘、单进程与合计 RSS、超时和隔离保护。严禁人为制造主机压力或改系统设置。原 124、125 的冻结材料与停止判定不变。

**当前优先级 · 跑通双局训练闭环，随后两线并行。** 用户于 2026-12-15 确认分工。首批双局已合并更新，防重与异进程复载通过。接下来用真实子版接续下一批原生采集。首次接续所得的合格对局直接供训练使用，无需另跑演示局。

**闭环通过后的分工。**

- 训练线程负责批量训练。使用已验收的双进程方案，每进程一局，连续执行采集、独立复核、整批更新、保存和下一批复载。真实训练权重、优化器状态及抽号仅由训练线推进。训练无需等待常驻方案。
- 工程线程并行推进有限常驻。使用独立副本和单独的测试记录，验证同一引擎连续运行有限局数后退出重建。先验证跨局状态隔离、资源占用和退出回收，再逐步增加复用局数。工程实验不占用真实训练抽号，不写训练检查点，不把测试局混入训练。常驻方案通过对照验收后再考虑切换。
- 评审按批核定预算和停止条件，优先保障训练产能。两线共享本机资源预算，开发和核验可同时进行，重负载测试按余量错峰。若常驻试验影响训练，优先暂停试验。以每小时完整签收的可训练局数为主，同时记录新多选数、推进帧数、失败和内存峰值。分别报告从首份准备到整批签收的耗时、构建耗时、更新与重载耗时及全流程吞吐。

**第 131 轮训练任务 · 用实际第 12 步接续。** 评审已离线组装和逐项核验，原生结果待收。由训练线负责。长期库为 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives`。清单在 `probe129-reviews/<PIN>.json`，PIN 为 `ee32749cbfeb35110b162dbfb33974862622e63c6d625475e847b6028ee42523`。独立采集批准在 `probe129-approvals/<PIN>.json`，SHA-256 `abbda556a4c7458689d8f5a1fc109f1d1aa5d25b2ad5197b043517ca9e5c7f68`。计划 `b4be0996a46e3d9711fe9c805218f7027704eab6ab5d1ec68aa56b6252aee661`，采集许可 `a46f240d0c8ac62734330d0d1d8a23baf93b1466276d2e542bd65e04f92e0acc`。此许可只适用于已见开发批 `p131-27255-pair-01`。槽 0、1 分别为 `p131-27255-P1-L`、`p131-27255-P2-L`。仅按 [129 接续入口](guard-learning/probe129/README.md) 启动两个私有进程，每个一局，至少错峰 4 秒。原生预跑、联网、开服、重启和补局均为零。沿用压力、隔离、首终点及清场检查。父版、批键与两槽独占，种子 110，从 279 按 `279+2k+槽号` 消费。先预约后采样，中断锁止。禁重签、重用第 128 轮及合成版本。

仅在该精确计划的双槽均完成原生独立签收、复核实际第 12 步加载、首终点、行为与清场后，闭环方可记为通过。完整采集包先独立封存。采集入口不可更新。评审仅对这一对签收的原始记录另授训练端一次整批更新，须将采集包、冻结、签收、绑定、两槽原件的摘要先锁进独立核验和消费记录，逐票核对并锁定预期梯度后才能执行。使用 130-V 同一学习规则，局内求和、各自团队回报一次、分母为二。整批无信号则跳过动量和更新，保留消费与退役号。复载后重入须零新增。若采集或更新任何关口失败，停止并分别保全首错及已经验收的阶段。无第三局、追加更新、晋级或部署。有限常驻工程仅用隔离测试域，训练活动期间先做离线准备。

**第 130 轮训练验证 · 首次真实双局更新通过。** 已从第 128 轮原始两流独立核回 37 个多选、1263 个候选与两份负回报，含 252 号截尾。真实第 11→12 步，64 项权重均变。评审复算梯度、速度与权重的最大绝对差分别为 1.34×10⁻¹⁵、1.34×10⁻¹⁵、1.12×10⁻¹⁶ 以内。游标 229→279，13 个空号退役。新进程复载一致，重入新增前向、消费和更新均为零。首批许可已耗尽。构建、采集、核验与更新等已测阶段合计 66.602 秒，不含轮间等待，持续产能和胜率待测。

长期包 `native-pair-130V-S062jZVa.zip`，SHA-256 `5542fe87a1b332307788e0b0a2ad7bb7ef721c6bf0bd34c171ca154804d9bff5`。模型 `55b41a8e8d57c6b41dd2a75a3971de94a1cc6ab65cfd2b84157b5fd7e979803c`，检查点 `471cc3921dc700ca75ead86727d767f228d39e1128ddf2dfa693649d4a0b90af`，收据 `995f594bae03ad5d465e08caa3a86d4ee035cf6cb113bf19d7382814279a4bec`，优化证明 `d69e63350bb1f0b540a9f411a12f4900cb1fcb44a9342159a583293aa0d726f0`。解包进同名根，执行 `set -eo pipefail`、`shasum -a 256 -c SHA256SUMS`、`sh verify.sh | cmp - receipt.json`。只读入口不重复训练。

**第 127–129 轮复盘。** 第 127 轮双进程固定选路可并行。第 128 轮真实模型并行采集两局，时长 58.848 秒。第 129 轮验证主核误读运输序号，正式停止。工程端接续入口离线通过，评审另用真实 130-V 后继组装，核实两条原始局、三次历史单局更新和一批双局更新，父子动量与下一号均吻合。下一步检验子版能否驱动完整新批。上述各局均属开发样本。有限常驻仍需隔离与资源验收，旧模拟器保留，五人哨站和 90 秒追猎仍各自独立验收。

第 129 轮工程本地提交 `b712539e`。长期包 `probe129-offline-20261215-dznrFhIM.zip`，SHA-256 `523ebab62f8625436c645c7648d559cd37107876735d68d19be6b40e71fe8b97`，收据 `1d8af8489d7b746bcd947489af8cf7b00434f8e11789eb8eb4e592586abe8a53`。解包进 `evidence`，执行 `set -eo pipefail`、`sh verify.sh | cmp - receipt.json`、`python3 -I -B code/resume.py root store | cmp - root.json`。原 34 个负例、两代合成流与 11 份冻结源码均核回。

**第 128 轮工程与 129 轮训练验证 · 首批真实双局。** 第 127 轮固定选路的双签收证明一次并行可行，本次检验第 11 步模型控制双席时的产能。评审仅批准新批 `p128-27255-pair-01`，两席均按 119 的本人六列及合法掩码，开发场景 27255；固定槽 0 为 `p128-27255-P1-L`，槽 1 为 `p128-27255-P2-L`。只认 120-V 真实父状态 `bad9f7443500554173e6964e3fb048ece33b962ae45d7c74643f5553ed2971a9`、模型 `5edb8ee3bc5df29babfc7e4f9c7b11611a98c8857403aa4d10206306cdb06a01`。保留种子 110 和原抽样算法，从 229 起，同槽两席共用局内序号 k，按 `229+2k+槽号` 取号。新请求先留证后消费，空集和强制均计，缓存、送达、重试回调不另耗号。双签后下一号为 `229+2×max(n0,n1)`，未用号退役，中断锁止，不派重号。

只准一次采集，两份独立私有进程，错峰至少 4 秒，原生预跑、重启、补局、开服及联网均为零。沿用 127 的监护、压力策略、身份、时间和资源保护、单命和 107 首终点、归档及独立清场。未签收不算完整局。仅批准采集供训练审核，不得使用合成子版、代替训练端写入权重、改旧版本或作留出。训练验证先在冻结数据和手写样本上准备读者，接到审核过的来源后再消费。两个完整终点等权，按槽位顺序归并，局内梯度求和只乘一次本局团队奖，整批除二且仅优化一次。零决定局保留，整批无信号跳过动量更新。首次训练收据须锁定两份原生来源和父子版本，证明重复进入零新增。若未达标，优先修复首个阻断点。

**第 129 轮训练验证 · [主核停止及复核说明](guard-learning/validation129/STATUS.md) STOP。** 反序样例 0B 第 3 行的进程请求序号是 14，主核误按每份日志从 1 开始而拒收。该票在槽 1，局内序号 0、训练抽号 230。评审从第 126 轮原包按冻结顺序读回 51 次响应，请求序号从 1 到 51 连续，逐项预约、抽号和随机数均相符。不同到达顺序下同一票据的选择一致。独立复核仅核回四组合成向量及九种顺序，64 维梯度最大绝对差约 1.11×10⁻¹⁵。中断保持锁止，未验证本轮成功提交后的重入。没有读取第 128 轮实局、更新模型或改变真实游标。修订和唯一真实更新按下文第 130 轮条款执行，不补跑第 129 轮。

第 127–129 轮验证侧 25 件本地提交 `a07e2f1c`。本轮长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/batch-129V-WoK17qYF.zip`，SHA-256 `e604c7abab9b330da00ad4f4fbe15981a98a39598b29775768fe2f2e70365efc`，收据 `9ef65bf452cb9d8a3229fb814fa9e3f1a35d38f3f5c2a3d083e71ac5899b4c4b`。解包进入同名目录执行 `set -eo pipefail`、`shasum -a 256 -c SHA256SUMS` 和 `sh code/audit.sh | cmp - receipt.json`，该入口只复现停止记录及独立复核。

**第 128 轮工程 · [真实双局采集](guard-learning/probe128/RESULT.md) PASS。** 本地提交 `463dbb4c`。评审从第 11 步父状态复算两席原始六列、1263 个候选、37 个已消费多选、抽样和实发目标，概率最大绝对差小于 7e−17。两个独立进程共 581 次身份采样，均无 IP 或派生，1183 条压力记录正常，退出和删树通过。槽 0、1 各 25、12 次多选，各 5400 帧、181 点首次终局均为未胜。槽 1 的 h1 于 4611 帧死亡，h0 的 252 号在 5072 帧发出，5400 帧截尾，仍计入。合计两个团队回报，各 −1。首份准备至整批独立签收用时 58.847892 秒，推进重叠 9.889013 秒，折合每小时 122.35 局、2263.46 次多选，构建加批次约 64.40 秒，未计训练和重载。仅一批，不能推断持续产能和强弱。进程退出前各有 5/6 个弱引用尚活，暂不常驻。采集许可已耗尽。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe128-pass-20261214-27RESgwW.zip`，SHA-256 `5cbaee7d9c6150cd232dd2bab04abf0f1064dbb6968d126710baeab7ac344c39`。内层 `evidence` 执行 `set -eo pipefail` 后 `sh verify.sh | cmp - receipt.json` 及 `python3 -I -B capacity.py | cmp - capacity.json`。包内 314 个文件，含校验清单所列的 313 项及清单本身。原收据、产能和仓库 12 份文件均核回。

**第 130 轮训练验证 · 原一次性更新条款（已消费）。** 仅针对第 128 轮首批整对及真实第 11 步父版。批键 `p128-27255-pair-01`。当时按下列外部摘要核对，原始 `authorized=false` 表示工程未获训练授权，保持原文件不动。下列记录供复核，不能再次执行。

- 计划 `544e59fd13661424248d2900b6b064050052a59237500416d981d8bffd112a49`，冻结 `278758457f6b4c2f995d7b3709f2c61ea778448ad63bbbbd3acedbba0259ec57`，整批收据 `f09e6f43d129bd86ae9e6956de06c2db859dcc8190a64bf66efb2073d2d86e0c`。
- 仅批绑定 `503de0e9ebe73f6afe5358ce6c49620a5ad6c5a5ecb8c1c22f35ed6122bafc5f`，签收 `5257d0a0b975546c1969b057e0b16fd14cce75d64da8f40a0e8c6b64cb34563b`。槽 0、1 的原生记录分别为 `d5c21cb75885909a59dceeb216146ca69f644686365c97ef8e149c10418062c1`、`3f21fde12d1a2f99a90ff995438e370221b3bd0ec0d8fbfe32f2683df464323c`，两份单局收据及两流按批绑定逐项核。
- 先在独立新版本修复验证器预检。126 合成日志中的运输响应号随进程连续增长，0A、0B、0S 首号分别为 1、14、27，与各批训练抽号分开校验。保留 129 原判。完成原四组九序和变异预检，按 128 真实导出结构适配原始流，独立核两局动作、终局、梯度和父状态。开发阶段可在禁优化条件下查错，封存后只允许整批更新一次。沿用固定优化器及真实动量，37 个多选按局内求和，两份回报各乘一次再除二，229→279，13 个空号全部退役。无新局、补跑、另选模型、部署或晋级。先独占登记批键和绑定后更新，失败锁止。子状态须可独立复载，重入不得新增前向或更新，保留后续接续所需模型、状态、双局谱系和可复核耗时。

**第 129 轮工程 · 让下一批能直接接续。** 离线准备双局批次的可复用采集入口，将真实父版、双局训练收据和分槽边界作为输入。沿用 128 的预检及清场，按父摘要、批键和槽位隔离。固定真实 11 步根，独立校验双局来源、一次更新证明、后继模型与父子动量链，允许由外部审核的新父版与精确计划接入。合成后继只作隔离测试，不作原生许可。此阶段不授予引擎启动、取新号或更新许可。待真实后继复载与去重验收后，再签小批连续采集计划。

**第 128 轮训练验证 · [六列候选](guard-learning/validation128/README.md) AUDIT_MATCH。** 评审从 115、117、119 三局原始输入与执行概率复算 69 次新多选，总计 2364 个候选，逐票分类数之和 1511。26 次原选存在同类替身。平均每票落到非单例类的概率为 48.30%，类内熵占总熵 15.46%。69 次原选梯度均非零。限制仅在同组区分，不能把同组候选当无效训练票。零开局、零优化。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/six-128V-ye6M2zrn.zip`，SHA-256 `f1719423579fb74e9a6cdeec219772f615ca3295cb08289430775fbc39fe5a92`，收据 `fd845572252377daa834402539ebf1e18a0716c2137dde0e95cf7c5fcef824dd`。解包内层执行 `shasum -a 256 -c SHA256SUMS` 与 `sh code/verify.sh | cmp - receipt.json`。

**第 127 轮工程 · [错峰双进程](guard-learning/probe127/RESULT.md) PASS。** 本地提交 `be34e292`。固定 N、已见 27255，两局各 5400 帧。评审核实 555 次身份观察、1131 条资源记录、各局裁判及清场，两进程均退出。由两份 stage 与 life_endpoint 算得实际推进重叠 9.441 秒。首份准备至最后一局签收 52.792 秒，折合 136.38 局/小时。第 124 轮同帧数串行 92.832 秒，折合 77.56 局/小时。两轮独立测试，仅描述观测差异。含整批核验 54.069 秒，另计构建 6.363 秒。实测无内存警告或严重压力，仅离线覆盖。未训练。许可 `a2ad2bbd…` 已耗，长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe127-pass-20261214-STuXVHZe.zip`，SHA-256 `8d361a062e0473775ff3c467cf17fbbbd6a0f42abec0fec49218c6bd2c4b1331`，收据 `2c678d5cedafac9093d4294dcc86f4f1ac0fe1c40b9aeea5416582486019f123`。在解包 `evidence` 用 `python3 -I -B source/offline.py | cmp - offline.json` 以及 `sh verify.sh | cmp - receipt.json` 复核。

**第 127 轮训练验证 · [已发选路的在途覆盖](guard-learning/validation127/README.md) AUDIT_MATCH。** 评审从 115、117、119 三份原生开发局的选择、实发和闭合重算。场景均为 27255，各有 44、8、17 次新多选，按任一席处于 `[实发帧, 闭合帧)` 的时间取并集，分别覆盖 3465/5400、704/5400、2268/3960 帧。最长双席均无在途选路的时段分别为 4.27、78.23、12 秒。第 117 轮的末次选路于第 706 帧闭合，至第 5400 帧终点没有新请求或选路回调。评审另查该段 `life_motion` 的 4694 个逐帧位置，两席各换舱 3 次，无法据此判定移动由谁控制。三局最长无新选段仍各有 224、128、967 次回调。后续分列每局新多选、在途帧、完整终点和墙钟吞吐。仅已见场景，未新增局或训练，不推断强弱。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/inflight-127V-RWp5tiil.zip`，SHA-256 `765f7a86b6f0320f43ca6ded5b4690e933cbae1cd1c15da7991f33be05e1888e`，收据 `28ba1951f6de93d44819bf508d0c34fe213266569b841feb515786317ff637cb`。解包进同名目录执行 `shasum -a 256 -c SHA256SUMS` 和 `sh code/verify.sh | cmp - receipt.json`。

**第 124–126 轮复盘。** 两个独立原生进程串行跑完两局，用时 92.83 秒。两次双进程实验只观测到启动重叠，未能测得并行吞吐。第 125 轮确认压力警告触发旧停机条件，不能由此判断警告的来源。第 126 轮已在合成数据上验证双局可以共享同一父版，完成顺序不影响抽号或更新。真实模型仍为第 11 步，下一抽 229。下一阶段先验证用户要求的内存保护调整。实际双局训练还需独立进程预约、两局完整签收和一次性更新审核。旧模拟器保留，未放行常驻、扩批或晋级。五人哨站和 90 秒追猎仍各自独立验收。

**第 126 轮工程 · [两局共用父版](guard-learning/policy126/README.md) 仅合成通过。** 评审从 125-V 对照向量和 120-V 第 11 步原件复核 4 批共 9 种执行顺序。19 个新请求逐一先预约再消费，9 个空号退役，两个终点齐备后以两局为分母。首批两种交错和一种串行的分局梯度、整批梯度及合成子状态逐字节相同。重入零前向、零更新。双零和无多选各跳过优化。合成第 12 步不能替换真实父版。未启动引擎，未改变真实抽号。工程本地提交 `9600e122`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/policy126-synthetic-20261214-VeyOzkH7.zip`，SHA-256 `382b61fa1c8d1cbf13f00186e57757ace9fa739dc2776b78a3598f688b9f760f`，冻结 `c41fc527…`，收据 `692d97ed…`。解包进 `evidence`，执行 `shasum -a 256 -c SHA256SUMS` 和 `sh verify.sh | cmp - receipt.json`。

**第 126 轮训练验证 · [独立进程同策略对照](guard-learning/validation126/README.md) AUDIT_MATCH，未找到同步改选。** 评审核回 124 两份串行原始记录。N/27255 的真实关卡种子为 832 和 918。两局各 6、7 次新选，只有第 2 帧两席的两次能按帧、席位和次序对齐，六列同序，原分不同，均选择目标 125。h1 在第 15 帧位置先异，移动回调共同前缀止于第 37 帧。第三次新选均到 40，时点为第 86 和 54 帧。未观察到同帧异目标，无法验证本对是否由角色号改变选择。整局仅按场景分组，不作严格同轨归因。124 整批 STOP 不变。验证 124–126 共 20 件本地提交 `e643d72a`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/prefix-126V-mbJxUewr.zip`，SHA-256 `1831129e53f6d89634f748d8e935897bd5455bcd6371f9d0b6e8b79621ba8b35`，收据 `aa456dd1…`。解包进同名目录执行 `shasum -a 256 -c SHA256SUMS` 和 `sh code/verify.sh | cmp - receipt.json`。零新增局和训练。

**第 125 轮工程 · [双进程错峰启动](guard-learning/probe125/RESULT.md) STOP。** 计划 `7f5e39c4…`、许可 `fc8e5ede…` 已耗。评审从原日志核回 543 次资源检查，前 540 次通过，第 541 次为 P1 冷启时的采样前检查。物理内存 16 GiB、余盘 23526354944 B，唯一越界项为主机内存压力 2，要求 1。P2 在记录首错后 6.834 毫秒确认取消。两进程共 264 次身份采样，合计 RSS 采样峰 738.91 MiB，同 PID 回收和删树核对通过。创建相隔 4.005746 秒，仅启动期重叠 14.209945 秒，签收 0/2，实际推进重叠及吞吐缺测。不能据此确定压力来源或追认 124 的触发项。暂缓双引擎并发，不放宽保护。工程本地提交 `17cb01bd`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe125-stop-20261214-IOagH2Mw.zip`，SHA-256 `3f25eaa99833c6258d4e270fb8286ae6eb5c50339c68f9da0639fd1f9e5bd721`，冻结 `1ad873b6…`，负收据 `9c410917…`。解包到 `evidence` 执行 `sh verify-stop.sh | cmp - receipt.json`，仅复现停批及清场。

**第 125 轮训练验证 · [双局并行抽号与整局梯度](guard-learning/validation125/README.md) MATCH，仅合成。** 第 11 步父版的真实下一号仍为 229。若两份旧串行读者都从该父版各自起步，首号会重复。手写批次按预登记槽位 i 取 `b+2k+i`，每局两席共用本局第 k 次新消费。双终点后退役到 `b+2×max(n0,n1)` 之前，未使用的号也不再发放。评审核回四批 19 次消费、9 个跳号，逐批反转完成顺序仍同判，双零和无多选均跳过优化，8 次重入零新增前向。两局各乘一次整局回报后按两局平均，独立复算 256 项梯度最大绝对差 5.55e−16。中断锁止仅在同一合成账本验证。未运行原生并发、持久恢复或真实更新，旧读取器不能直接使用新步距。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/striped-125V-2vRFtf5e.zip`，SHA-256 `3f4bfb581f35d624b886585978b797957db53e3a5ff52c1e905a3dd2e328461b`，收据 `b7b77224…`。解包进入同名目录执行 `shasum -a 256 -c SHA256SUMS` 和 `python3 -I -B code/independent.py | cmp - receipt.json`。工程对照用 `inputs.json`、`vectors.json`。

**第 124 轮工程 · [独立进程吞吐](guard-learning/probe124/RESULT.md) STOP。** 计划 `dd8af251…`、许可 `e29e3aad…` 已耗。串行两局独立签收，各 5400 帧、181 个采样点，合计 92.832278 秒，折合 77.56 局/小时，构建另计。并发仅启动重叠 17.029 秒，未进入任务，速度比缺测。P1 在主机资源检查处停批，P2 取消。评审核回四份原始监护、818 次身份采样、两份串行收据及四个 PID 清场。P1 已落盘的 150 次采样均在限内，最后一份距首错约 164 毫秒。冻结 `supervise.py` 在下一采样前另做 `control.check()`，`batch.py` 第 113 行直接判定后丢弃原值，无法确认物理内存、压力或磁盘具体何项越界。两进程合计 RSS 离散采样峰为 908.68 MiB。未证明提速，无训练或常驻放行。工程本地提交 `c130cd5d`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe124-stop-20261214-v2L7yXu2.zip`，SHA-256 `5ae88beba2cfe981f6d97a0f6e89bd9c222d11f8faa2db63a769ff7b76c1bce2`，冻结 `9f368b00…`，负收据 `5d03bac4…`。解包进入 `evidence` 仅执行 `sh verify-stop.sh | cmp - receipt.json`。

**第 124 轮训练验证 · [同策略首差](guard-learning/validation124/README.md) AUDIT_MATCH，拒绝严格同轨配对。** 122 的两局 N/27255 场景相同，实际关卡随机种子 973、871，第 2 帧末位置已经不同。评审从原流复算第 362 帧 h1 的 68 个分数，两局 34 个候选的顺序和六列相同，前序回执不同。84、360、400 基础分并列，角色号 6929、6933 参与的评分末项足以使 84 和 400 换序，实际分别发往这两个目标。可按场景分组，无法仅凭开局号把差异归因于换模型或常驻。核回 54 层结果、七件源码和只读收据。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/prefix-124V-qXV6Fvrd.zip`，SHA-256 `8a308a563b6a264f01369b11815dfde05c7b17d0b8248a51e0ab032b68c99eaf`，收据 `47505c00…`，解包进同名目录只读 `shasum -a 256 -c SHA256SUMS` 和 `sh code/verify.sh | cmp - receipt.json`。无新局或训练，原资源结论不变。

**第 124 轮范围。** 测量每局启动独立进程时，双并发能否提高有效吞吐。仅批准一次隔离批次，计划 `dd8af2510241e66774b9f1389460fd995ac0ed396c86cad9e2f76e54086b26ef`，许可 `e29e3aadff5a9fba28eeac97c91b71bd5abc4ae3ff8a84411697fa2b3203449f`。同 N、已见 27255，先串行 S1、S2，均独立签收且退出后才可并发 P1、P2。最多四个全新进程各一局，同时最多两个，无预跑、补跑、训练、晋级或开服。安全检查失败立即停批并回收。计入私有准备、核验与清场，单列共享构建。四局均合格、并发实际重叠、两组推进帧数相差不超过串行的 5%，且合格局数与推进帧数两项单位时间产出均提高至少 20%，才建议继续验证双并发。固定顺序小样本只能用于初筛。验证仅查 122 旧局同 N 首次分歧。

**第 121–123 轮复盘。** 121 的选路对照因到期闭合插在进入与前序读取之间而中断，验证端的十进制精度也不足。122 让同一引擎连续完成两局，123 独立确认已查运行表重置、死亡席停止决策、存活席继续和逐局判胜。资源回收仍未过关。两局清场后托管堆相差 113.92 MiB，无法由此估算长期增长率。123 诊断在查找程序集时退出，没有定位持有者。暂停扩展常驻局数，保留常驻方向。现有三次原生反馈更新停在第 11 步，尚未实测该版。旧模拟器、原联赛、旧判及五人哨站和 90 秒追猎独立验收均保留。

**第 123 轮工程 · [清场后引用路径诊断](guard-learning/probe123/RESULT.md) STOP。** `p123-27255-01-N` 计划 `a82249a1ef9641aab79ff6bc03bd543730aedfd5074d7440850f2797cc96913e`，许可 `27f77b49c1b38210eac9b718013b49a0f2b520804604a7e8f4c38c4f2f47269b` 已耗。唯一进程到 5400 帧。评审核到事件 11055–11057 活动表清空、会话释放，世界、主艇和三名角色仍可达。11058 异常源于 `Paths.cs` 第 54 行按程序集短名查得多个匹配，未记录具体实例或持有路径。266 次监护无 IP 或派生，未完成放行握手，原 PID 退出码 1，独立确认进程消失、临时树清除及原指纹一致。零训练资格。工程本地提交 `70f9b6ff`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe123-stop-20261214-rFPeO7P1.zip`，SHA-256 `c8f1f5802179a4932ea8bb3d4bfbbb7db1d6342074d6f7a2d7d3fbd2d008e4e7`，冻结 `457bee3f…`，负收据 `1f21e5eb…`。解包进入 `evidence` 只读 `sh verify-stop.sh | cmp - receipt.json`，仅复现拒收。

**第 123 轮训练验证 · [原生同场景双局独立复核](guard-learning/validation123/README.md) AUDIT_MATCH。** 只读 122 工程记录，顺读与异进程反查一致。评审核回四次第 362 帧同席到期先闭合再收件。第二局 h1 最后动作在 704 帧已闭合，1175 帧死亡，2977 帧移除。死后至移除前 1802 帧、从移除起 2424 帧始终引用同一死亡凭据，无新选路请求；队友 1408 帧仍新选，9 个回调后于 1417 帧闭合。不能由此推断死亡打断了在途动作，或移除后仍有选路回调。两局各一个 5400 帧终点。已查活动表归零，旧对象未全回收，122 工程维持 PARTIAL，零训练资格。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/resident-life-123V-riq4aux3.zip`，SHA-256 `72359272d861b981a6cc8f08e829d71b9d9233730becf46b893c76f74c3b65b4`，收据 `20e95ae4…`，解包内层只读 `shasum -a 256 -c SHA256SUMS` 和 `sh code/verify.sh | cmp - receipt.json`。121–123 验证提交 `63d55ffd`。124-V 仅核同 N 同开局的首个选路分歧与此前的观测差异，不运行新局，不假定锁定引擎随机流。

**第 122 轮工程 · [一次启动连续两局](guard-learning/probe122/RESULT.md) PARTIAL。** 已见 27255 同 N，一次启动、两局各 5400 帧、181 个采样点，逐局结算。评审从原流核对 348 次进程监护、两份放行原字节和各局部署绑定。两局各 11、5 次新选均闭合，收到本人前序 9、3 次。第二局 h1 在 1175 帧死亡、2977 帧移除，1200 帧起 141 个采样点用已证死亡引用，合计 402 条实态及 141 条引用；h0 在 1408 帧仍选择。清场后已检运行表归零，两次 GC 检查仍有 5/6、10/12 个跟踪对象可达，均含物理世界、主艇及三名角色。两次清场后托管堆相差 +113.92 MiB，未定位根，不能推断按局线性增长。冷启 22.238 秒仅一次，全窗 59.763 秒，未测稳态或并行。旧许可已耗，零更新。提交 `7086c947`，长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe122-partial-20261214-X4obQemM.zip`，SHA-256 `b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43`，冻结 `e3c11729…`，收据 `f350cecd…`，解包进入 `evidence` 只读 `sh verify.sh | cmp - receipt.json`。

**第 122 轮训练验证 · [跨局边界检查](guard-learning/validation122/README.md) STOP。** 独立复核未执行。适配器误取 121 场景模板的构建 `2af4145a…`。评审只读查证冻结清单、构建清单及实际加载模块均为 `0fc71748…`，将实装构建和局键写入场景副本，并按原入口对单元素作业数组计算摘要，得到 `eac31e68…`，与启动意图及引擎绑定一致。保留原判，不改封存程序或补签。108 双局第二局首次回执均为空，清场后事件数均为零，但两次集中回收后仍能访问 5/6、10/12 个旧对象；这不能证明实际串局，也不能证明资源已释放。本次旧档检查未覆盖 122 工程同场景双局。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/resident-boundary-122V-39DJ3GHl.zip`，SHA-256 `f4826ffda7dc1f9af2fbd327b4137d3ac7e53364c6e18159037ab6555b003df2`，停止收据 `2ee9c30e…`。解包内层按 `STOP.md` 只核清单与首差，不运行主核或 `code/verify.sh`。

**第 121 轮裁决与下一步。** 两线均 STOP。评审已核实两份原始归档、源码清单和负收据。用户优先推进原生引擎跨局复用。第 122 轮仅批准一次隔离进程内依次运行 `p122-27255-01-N` 与 `p122-27255-02-N` 两局已见开发诊断，计划 `065928e86c2fbf41a050f2e513299a1249bcaf20f079789099c8b326ef2abf1a`，一次性许可锚 `145c2876d41502ec7fa9acf1623302ddf5e72da71015e36a07f1a20842ceefd3`。同场景、同 N、独立结算和清场，身份与隔离失败即停，零预跑、重启、训练和晋级。弱引用、托管堆和运行表分别核，不能用进程退出证明局间回收。验证线只读 108、121 两份旧包和合成例，独立查跨局污染。并行吞吐尚未实测。

**第 121 轮工程 · [双进程评估](guard-learning/probe121/README.md) STOP。** 旧许可 `d31126c6…` 已耗尽。N 独立完成 5400 帧，260 次外监护无 IP 或派生，进程退出并清场。评审核到帧 449 的 h1 和 519 的 h0 都在调用进入后、读取前序前结算上一动作，到期记录与本人所收逐字段相等。冻结读者要求两行紧邻，首处拒收。L 未启动，0 个完整对，差值缺测。冷启动 21.164 秒、推进 9.255 秒，44.709 秒为到首错的耗时。工程本地提交 `812c57e4`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe121-stop-20261214-EykU9Zht.zip`，SHA-256 `d16cb8683f0000b6ddca24f3d37968f9af94ea8fbfb967b13750259bbcffe8f8`，负收据 `44e59dec…`。

**第 121 轮训练验证 · [同输入分布变化](guard-learning/validation121/README.md) STOP。** 独立算法给抽数保留 50 位十进制有效数字，却要求与精确浮点转换完全相等。评审以原 115 第 160 号抽数核出精确值需 52 位，复现首差。分解及漂移表未通过独立验收，零新局、零更新，第 11 步和旧判不变。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/policy-shift-121V-MlEVXx1t.zip`，SHA-256 `bf533118a0bb93ec4a8901dd3a0adc058246868ab443c43ce58e394957218013`，负收据 `ec3fde1f…`。两包均在内层根只读执行 `sh verify.sh | cmp - receipt.json`，仅复现 STOP。

**第 118–120 轮复盘。** 原生开发已连续完成第 8→9→10→11 步三次反馈更新。第 8、9、10 步在同一已见开局分别运行一局，前两局未胜，第三局第 3960 帧首胜。第 11 步只核了旧输入，尚无实局。单局胜负不能分离版本和环境影响，选路回调也只覆盖部分时段。正回报更新在旧输入上的方向导数为正，完整步长却降低原选平均对数概率。验证线下一轮对三次既有更新分别核对非线性和分布变化，禁重训。工程线下一轮以一对独立原生进程验证 N 与冻结第 10 步 L 的评估隔离和首终局，不用第 11 步替换既定对照。

**基线和放行边界。** N 使用带训练来源的 `route-v6`，只能比较同一职责下选路模块的差别。历史主动手写参照 `follow` 明确排除该选路，后续须独立核对角色、分工、地图与开局资格，按完整任务做对照。开发局不能作留出或晋级，不估计泛化胜率。独立新开局、手写比较、持续成长、死亡移除实测仍缺。保留旧模拟器、旧判、原联赛以及五人哨站和 90 秒追猎两项原生验收。

**第 120 轮工程 · [成对评估入口](guard-learning/probe120/README.md) 仅无引擎通过。** 评审核对 9 个正式进程的存证和 4 对夹具，逐项复算 L 的 21 次独立抽样，N 不耗号。首票原建议同为 85，N、L 分别实际派发 85、40。零决定保留，8 份评估记录均拒训。工程提交 `b02e69f3`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe120-offline-20261214-4nOEnsfB.zip`，SHA-256 `6ce17a4299f19557c6ca7a4b699706028e1f088fe3911c9060c434af77af0f4d`，收据 `d9718457…`，内层根只读 `sh verify.sh | cmp - receipt.json`。原包无启动许可。仅另放行 121-E 开发评估 `p121-27255-01`，先 N 后 L，每臂最多一局，首错即停，不重试、训练或写回。计划 `019b722caa208b2b7eece4c5f2b8cf076727361ae041eef57994366141d2f89a`，独立许可锚 `d31126c6b5c3d44880a59ed62e7997600433eb675b3c9190ab227c7ed84812e8`。

**第 120 轮训练验证 · [首个正回报更新](guard-learning/validation120/README.md) 通过接续与算术复核。** 仅消费开发局 `p119-27255-01` 的 `99efc395…` 一次。第 10→11 步，17 个多选含未送达的末两次，整局分母 1、+1 计一次，游标 212→229。重入零更新，许可已耗尽。评审从 569 行候选重算，64 维五点差分最大误差低于 7.5×10⁻¹²。旧输入上 6 次原选概率升、11 次降，相同抽数改选 15 次。原选平均对数概率从 −3.4594 到 −3.6051。按两版实际参数之差做只读线性插值，起点方向导数 +0.33805，走 25% 时 −3.4082，50% 时 −3.4391。完整一步在这份记录上越过了改善区间。未择优插值、未改学习率，未验证第 11 步实局表现。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/native-positive-120V-YpbbsEEG.zip`，SHA-256 `7764d9969306fa9eeac11518d74d5c5f40ea6cc0bb9495e404267ea13aac599a`，收据 `2144de58…`，模型 `5edb8ee3…`，检查点 `bad9f744…`，在内层根只读 `sh verify.sh | cmp - receipt.json`。第 118–120 轮验证提交 `d19e3428`。

**第 119 轮工程 · [第十步原生接续](guard-learning/probe119/README.md) PASS。** 评审复核 110→115→116-V→117→118-V 原件与第 118 轮独立草案，只有采集计划 `d480cda7…` 获准，发布锚 `1d0a41f5…`。该计划已在 `p119-27255-01` 消费，不得复用。236 次监护无 IP 或派生，同 PID 正常退出清场。原始 17 次选择、569 项分数概率及抽号 212–228 核对一致，全部实发闭合，16 次旧有效、15 次送达，263 次缓存未耗号。133 个时点、399 条实态无缺失，第 3960 帧首胜，整局 +1。仅倒地，未覆盖死亡或移除。开发局与 115、117 同开局，不评强度，不作留出。工程提交 `4c55c07d`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe119-pass-20261214-8lH04Ivf.zip`，SHA-256 `15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83`，收据 `46cedb78…`。内层根只读 `sh verify.sh | cmp - receipt.json` 和 `python3 -I -B source/report119.py | cmp - summary.json`。120-V 仅获准按 `99efc3953ac119c2cb665350c109ab3490dec0d510efab9ecc8d133fe9a940be` 独立复核后更新一次，120-E 仅做无引擎手写 N 与学习版对照入口。

**第 119 轮训练验证 · [选路回调审计](guard-learning/validation119/README.md) PASS。** 双席任一有回调的帧数，115 为 3343/5400，117 为 688/5400。117 在第 706–5400 帧连续 78.25 秒没有这类回调，稀疏标签无法证明逐帧由谁接管。评审按原始回调与两层返回独立复算两局，另核 119 为 2269/3960 帧，最长空窗第 738–1457 帧。回调次数、决策次数与任务胜负分开，不能据此判因果。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/route-coverage-119V-vYWEC5g8.zip`，SHA-256 `c7e576e5d667b4ab8f43a9e194d729fee4064bb6a3a76e4b1ae30c1d3f761501`，收据 `af32539f…`，内层根只读 `shasum -a 256 -c SHA256SUMS` 与 `sh verify.sh | cmp - receipt.json`。

**第 118 轮工程 · [多代计划与策略复载](guard-learning/probe118/README.md) 仅离线通过。** 同一纯策略构建载入两个合成第 10 步分支及第 11 步，四个正式进程共 16 个请求，复载一致。开发期错动量例拒收后末次监护为 −14，随后同 PID 退出 1 且消失，不能算正常交接。工程提交 `83cf8819`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe118-offline-20261214-r9X7F7Pz.zip`，SHA-256 `cb43855d759e1c45c17d236cb66706f127a3da2552371da961827f9622652d6c`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `776fd284…`。评审另以 110、115、116-V、117、118-V 原件重建两次真实更新，独立核对原第 10 步模型及状态，离线草案可验且未获准执行。下一轮仅批准 `p119-27255-01` 一次隔离原生开发采集，计划 `d480cda7b4dd7f8b7889c65d015ef437dda08a4a469b2fd5c11a98d3f2b1db56`，从 212 号接续，不含训练或晋级。

**第 118 轮训练验证 · [第二次原生反馈接续](guard-learning/validation118/README.md) PASS。** 仅用已见开发局 `p117-27255-01` 一次。两席共 8 次多选均计入，80 次缓存未耗号，6 次收到前序回执。首终局 5400 帧未胜，回报 −1 按整局计一次。独立复核第 9→10 步、游标 204→212、原动量和双父链，许可已消费，重入零更新。评审从原始输入对 64 维做五点差分，梯度最大绝对差低于 1.8×10⁻¹¹。继承动量和新反馈的增量长度 1.2453、0.5786，夹角 85.64°。固定八次输入与原抽数，相对第 9 步仅动量改选 3 次，完整更新改选 6 次。第 10 步尚未在原生引擎运行，未评估强度。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/native-resume-118V-EFN3iXHO.zip`，SHA-256 `3cb786ab08b1762f47beb316e54bed18ae6111b1c3ba71239be23d66364ea4f0`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `ebbb78be…`，模型 `adccd5fc…`，检查点 `77ca2fc8…`。旧局禁再训，不能作留出、晋级或实服验收。

**第 115–117 轮复盘。** 已在隔离引擎中跑通一次“第 8 步实际选择 → 以一局团队结果更新 → 第 9 步接管下一局”。115 和 117 是同一已见开局的两次运行，均未胜，不能推断新旧策略或手写基线的相对实力。第 117 轮最后一次新选择在 634 帧，最后一次选路闭合在 706 帧，余下 4694 帧无新的模型选路。末段仍可能受先前行动影响，不能将失败直接归于某次选路。当前每局需人工核准，加载器还固定在第 8 步根及其直接子版。下一轮独立核验第二次原生反馈，分开报告新增反馈和原动量，同时在无引擎环境验证多代接续。原生实测未覆盖死亡移除。保留旧模拟器，两项独立实服验收均未执行。

**第 117 轮工程 · [首次用原生反馈更新后的策略完成新局](guard-learning/probe117/README.md) PASS。** 评审核过唯一计划 `95e6d8a8…`、原第 9 步模型与检查点、267 次进程观测、清场和收据。开发局 `p117-27255-01` 共 5401 帧位，181 点 543 条实态，双席存活，5400 帧到时追猎未胜。抽号 204–211，273 候选，8 项均实发、有后继且闭合，6 项送达，80 次缓存未耗号。用 117-V 按同输入同抽数复核，首个选择由父版的舱 97 改为 124，后来另 5 处变化仅为条件对照。外部对照计划 `f6a8c71e…`，结果 `4d1df0f5…`。本轮训练 0，原采集许可已用完。审批前待审绑定 `b80e69f3…`，下一号 212。工程提交 `25695b81`，新入口也已复现 116 原独立 reload 收据。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe117-pass-20261214-OpTZKo3I.zip`，SHA-256 `c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2`。内层根只读 `sh verify.sh | cmp - receipt.json` 和 `python3 -I -B report117.py | cmp - summary.json`，收据 `fb56582d…`。

**第 117 轮训练验证 · [同输入同抽数对照](guard-learning/validation117/README.md) PASS。** 仅用第 115 轮已见局的 44 次多选、1522 个候选。评审独立从本人输入和原模型重算，固定原抽数后第 9 步相对第 8 步改选 37 次（h0 18/19、h1 19/25）。第 2 帧首次选择即从舱 40 改到 41，之后 43 次只作旧输入上的条件对照。按原顺序共用均匀抽数的预期改选率 87.52%，两版独立重抽为 96.95%。两版概率分布的平均总变差距离 38.07%，各自距均匀分布 35.92%→12.60%。新策略在这批输入上更接近均匀选择，未证强弱。无新局或新更新。训练验证 115–117 本地提交 `3d778eaf`，保留 8 份脚本封存的末尾空行。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/common-draw-117V-QS8tujjS.zip`，SHA-256 `5522410499e4ad7296c80562caf0c684eff42b937c570a324d0bb01a1fbbfc8b`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `10dd44c1…`。下一局需另核真实来源、首终局与时钟，独立固定归档及流清单后才做行为对照。

**第 116 轮工程 · [模型与抽样接续](guard-learning/probe116/README.md) 仅离线通过。** 4 个无引擎进程共 16 次请求，原第 8 步和合成第 9 步均核回，空集和强制选择耗号，缓存与送达不耗号。冻结读者的独立 reload 命令漏导出 compare_file，归档入口直接调用原比对函数，评审复核收据一致。工程提交 `ba685682`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe116-offline-20261214-wge3zSBz.zip`，SHA-256 `89428cfcd2b97fcb73fb22e82548187c144eb6a56ea8e97a32501c98018aa080`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `769c25cc…`。评审另从 115 原局与 116 真实更新重建并核对五件套，仅放行第 117 轮原生开发采集 `p117-27255-01` 一局，计划 SHA-256 `95e6d8a8afa070163bb8894af57452227766a345fd892ff6ce8acf4e82ef9bad`，第 9 步从 204 号接续。无训练、留出或晋级许可。

**第 116 轮训练验证 · [首次原生整局反馈更新](guard-learning/validation116/README.md) PASS。** 仅用 115 的已见开发局 `p115-27255-01`。独立重建 5400 帧未胜，44 次已消费多选均计，含未送达的第 198、203 号。双席一局，回报 −1 只乘一次。110 的第 8 步经一次原生更新到第 9 步，游标 160→204，重入零更新，单次许可已耗尽。评审由原始输入和所选动作对 64 个分量作中心差分，最大误差 4.43×10⁻¹⁰ 以内，动量与参数复算相符。新模型 `3b626f78…`，状态 `5dba2223…`，与 113 合成第 9 步分开。同 44 份输入的最高概率项全变，最高选择概率均值 16.81%→4.52%，均匀基准 2.89%。同抽数会改选 37 次，仅诊断，不能沿用原局后果。未验证新局强度，不晋级或部署。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/team-feedback-116V-cQUVwmb9.zip`，SHA-256 `0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `74f278aa…`。

**第 115 轮训练验证 · [采集格式对账](guard-learning/validation115/README.md) STOP。** 主核在旧 114 负对照的 `27255/policy.sb` 停止，未触及 115 原生候选。ZIP 清单核脱敏传输字节，原收据核同账户内存还原三处 `$HOME/Library/` 后的字节。评审已从原 ZIP 分别核回两份摘要。夹具、拒错和独立核算未完成，本轮未授权或训练。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/admission-115V-8DYjfWVe.zip`，SHA-256 `9bfb139b2c3f8013aa757d9341695ba7fc269d74e190f95366a4184620964515`，内层根 `sh verify.sh --source | cmp - receipt.json` 只复现首差，负收据 `d895df68…`。

**第 115 轮工程 · [首份原生双席开发候选](guard-learning/probe115/README.md) 工程 PASS。** 唯一新局 `p115-27255-01` 在已见开发场景运行。退出交接六步齐全，229 次身份观测、同 PID 回收及清场通过。评审独立核 5401 帧位、181 时点及 543 条角色状态，首次终局为 5400 帧未胜，无死亡或移除。按 110 第八步原件重算 1522 个候选，44 次抽样及选择全部一致，游标 160→204。44 次实发与闭合、43 次旧有效、42 次本人后续收到回执。完整链中 40 条与原 N 选择不同。训练只按整局计一次回报，不能用送达数筛选已消费选择。工程签收时 `authorized=false`，更新 0。该局仅供隔离训练管线开发，永不用于留出、晋级或实服验收。工程提交 `c8ff08d1`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe115-pass-20261214-JN9StBSI.zip`，SHA-256 `01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `0bbd807f…`，待审清单 `ca04fd36d05cac088a2b94549017195e3beb6b42bb36623425f51eb0ff51af59`。

**第 112–114 轮复盘。** 112 已在引擎中消费双席请求，死亡移除后缺少完整终局。113 将个人终止与团队结算分开，证明合成整局更新可以保留死前选择。114 在原生局逐帧核实单命条件，跑完整局，但退出阶段丢失一次进程身份证据。三轮仍无获准训练的原生局，实际死亡后的新采集路径仅有合成覆盖。下轮先让子进程完成清场后保持可查，监护核过最终身份再通知退出。另须对齐采集侧的质量标志、收据回报和验证侧的只读准入，质量通过后仍需评审独立批准精确批次。继续保留旧模拟器和两项独立原生验收。

**第 114 轮工程 · [原生单命接线](guard-learning/probe114/README.md) STOP。** 唯一开发局 `p114-27255-01`，同一 PID 有 278 次有效观测，第 280 行返回 `-101`，无法区分系统调用错误和身份表项不符。随后同 PID 回收返回 0，清场与指纹通过，原关口仍拒收。事后仅诊断，5401 帧资格及运动记录、181 个裁判点、543 条角色状态完整，首次终局在 5400 帧，未胜。双席各消费 1 次 34 选 1，游标 160→162，两次实发、闭合，无新回执送达。未观测死亡或移除。工程提交 `0c20c6b1`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe114-stop-20261214-oggExltJ.zip`，SHA-256 `2ba88d3c034c16e5c275d28bf6f63486ccfcec4f2930a2f693b0df4f42f476b5`，内层根只读 `sh verify.sh | cmp - receipt.json` 仅复现拒收 `42c68c66…`。

**第 114 轮训练验证 · [单局训练前对账](guard-learning/validation114/README.md) 仅合成通过。** 4 个正例和 24 个拒错例通过。漏计死前已消费但未实发的一项会使梯度分量最大偏移约 0.0152，完整零决定局仍占一个分母。评审复核 64 项，独立差分最大误差 1.50×10⁻¹⁰ 以内。现版验证器仅接收双假标志，工程端拟签收的 PASS 是双真且另有核算回报，实际兼容性待验。112–114 验证提交 `2e983f79`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/whole-audit-114V-C7g4GB8Y.zip`，SHA-256 `9e882b1984653a091208c6de5d05036cd36342f984a92b083f9c9acb5b78f6b9`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `575eed93…`。

**第 113 轮工程 · [个人死亡终止](guard-learning/probe113/README.md) 与[整局更新](guard-learning/policy113/README.md) 仅合成通过。** 单命规则须局前声明并核实无补员、身份连续及原生死亡回调。确认后只留终止记录和身份监测，队友继续，死前动作计入整局一次回报。评审逐帧核过单人死亡后至 5400 帧和两人先后死亡至 60 帧的样例。4 条合成序列消耗 19 个抽数，游标 160→179，64 项更新独立复算相符；无信号时只推进游标。新采集库已用引擎引用编译，整套模组、原生 v2 收据和真实训练尚未验证。合成第 9 步不得用于实局，原生授权表为空，111 STOP、112 PARTIAL 不变。工程提交 `f2bc8a1a`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/policy113-synthetic-20261214-gGK2vhJt.zip`，SHA-256 `68e77d503030be935cdd0db277eb09a7e07c2e031c7446426436ba26565ff34c`，内层根只读 `sh verify.sh | cmp - receipt.json`，收据 `b877b2a9…`。

**第 113 轮训练验证 · [个人死亡与首次终局](guard-learning/validation113/README.md) 仅逻辑通过。** 两份独立核算在 5 条旧记录、857 个裁判时点、144 个单拍组合和 24 个样例上结论一致。第 112 轮 h1 于 754 帧死亡，750 帧仍存活，780 帧首次按死亡判，2557 帧移除。仅对已证无复活、身份连续的场景，保留死亡前已消费动作，死亡后停该角色常规采样，队友和裁判继续。仅倒地、失踪、复活或身份冲突不能沿用死亡标记。胜负相同也可能有两个不同的首次终局。第 112 轮仍为 PARTIAL，新采集接口尚待原生验证，旧记录放行 0。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/first-terminal-113V-mDRE8Px3.zip`，SHA-256 `0a30f84fe4915d784a2dc42b54bc670f5d9ca6d940a8cea2e5aab4508f5208fc`，解包只读 `shasum -a 256 -c SHA256SUMS && python3 -I -B inspect113.py`，收据 `9206743c…`。

**第 112 轮工程 · [双席变长记录](guard-learning/probe112/README.md) PARTIAL，接线局部结束。** 新局 27255 启动顺序及身份清场通过。41 次调用含 38 次缓存，3 次新抽样共 99 项，全部实发、闭合，1 条完整本人回执链。h1 在 754 帧死亡、2557 帧移除，2580–5400 帧出现 95 条仅含移除标记的短行。181 个时点中 86 个三方齐全，角色行完整 448/543。时限未胜仅供诊断，`verdict.complete=false`，不得取作训练回报。评审核过抽数、动作、逐帧移除和三份收据。总窗 49.17 秒，未训练、未迁移，111 STOP 不变。工程提交 `e02e970a`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe112-partial-20261214-TXxn0ivh.zip`，SHA-256 `22d047149230b7bd51adfa70c5926ac4bf926c6badfa4ba0208a0695b8487c31`，原账户进入解包内层目录后只读 `sh verify.sh | cmp - receipt.json`，收据 `754f03c3…`。

**第 112 轮训练验证 · [变长整局梯度](guard-learning/validation112/README.md) 仅合成基准通过。** 四条手写序列共 19 次抽样（3 空、5 强制、11 多选），全局游标 160→172→175→179→179。终局按局等权，含完整零决定局。评审由逐请求分量汇总的 64 项梯度与主表一致，中心差分最大误差 1.90×10⁻¹²。末两局无信号，游标仍前进 4，预期跳过优化。110 的 state-8 有 64 项非零动量，须区分既有动量与新增反馈。未执行优化或训练，未生成权重，未放行任何实局。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/whole-return-112V-hCQnlisX.zip`，SHA-256 `ed95b78ddc3949c9f845654380c26f424e54f66fa069932e99e469cdc63218bb`，解包只读 `shasum -a 256 -c SHA256SUMS && python3 -I -B inspect112.py`，收据 `fe0d3a23…`。

**109–111 复盘。** 109 短局证实外部选择能影响原生执行，110 在合成样例上完成训练和断点接续，111 用同一模型跑满原生 90 秒，但整局未获签收。原生训练资格与权重更新均为 0。实录有 11 次抽样，110 的 [更新函数](guard-learning/policy110/head.py#L159) 每局只接收 1–6 步，且以梯度项数推进游标。下一步要同时验证完整事件流和变长双席计数，禁止拆局、截断或重复计奖。新地图资格另判。旧模拟器、默认值、联赛在位及旧 STOP 均保留，五人哨站和 90 秒追猎仍须分别实服验收。

**第 111 轮工程 · [单局神经网络控制](guard-learning/probe111/README.md) STOP。** 只运行一次 27255。模型绑定先于 `boot`，冻结读者在 `probe109/receipt.py:111` 拒收，未出成功收据。进程退出和清场有证。仅事后诊断，双席共 11 次抽样、369 项候选，评审独立核对所有抽数与实发选择，4 次与同抽数零残差选择不同，8 条完整本人回执链均在 h1。181 个裁判时点至 5400 帧，追猎未胜。含指纹及清场 48.62 秒，推进 10.19 秒，未测连续训练吞吐。工程提交 `357aa762`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe111-stop-20261214-TbJObaaR.zip`，SHA-256 `9d2ef4d56694aedb0a11956980d23b08646212abb70a8bc287454562883828aa`，原账户进入解包内层目录后只读 `sh verify.sh | cmp - diagnostic.json`，诊断 `75e48f34…`，仅复现拒收及诊断。

**第 111 轮训练验证 · [整图隔离](guard-learning/validation111/README.md) BLOCKED，开局容量核查结束。** 四张候选中，C1、C2 登记为训练图，C3 登记为验证图，W1 使用历史不全。按两张独立评估图的要求，至少缺一张。独立重算在整表比较时被拒，原始直方图键转为字符串后排序改变，首次差异在字符 1142。独立对象未留存，无法排除其他差异。主表未获签收，放行与预约均为 0，未重算或开局。第 109–111 轮验证工具单独提交 `fc8330a8`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/layout-capacity-111V-pDJcRUTC.zip`，SHA-256 `bcf1b1d36b5b540c42fc2803f82d048ce2dcb6c79c112e95018a5f89b93ff548`，解包只读 `python3 -I -B inspect_receipt.py`，阻断收据 `e89da8f4…`。

**第 110 轮工程 · [六列残差策略头](guard-learning/policy110/README.md) 合成验证通过。** 从 109 外部线性策略迁入，原六项冻结，另加 6→8→1 共享残差。64 条合成整局共 160 次抽样、8 次更新，预封 C# 贪心下标 0→1，第 4 步断点接续与连续训练 44 文件逐字节相同。未接入原生角色，无胜率结论。工程本地提交 `0912ba98`。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/policy110-20261214-8FdRtjJx.zip`，SHA-256 `0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996`，解包只读 `sh verify.sh | cmp - receipt.json`，收据 `e01bed93…`。

**第 110 轮训练验证 · [原生开局清单](guard-learning/validation110/README.md) 静态复核通过，实际使用 BLOCKED。** 原两图 4096 个种子中双席 N8 各 512 个，起点距离档随布局分别限于 1/2 和 0/1。去重与排除后首图 0 组、次图仅 2 组（开发候选 111463、评估候选 111783），均未绑定且历史覆盖不完整。实际可用独立留出 0，不增加开局或训练资格，109 STOP 不变。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/opening-isolation-110V-gENobMT4.zip`，SHA-256 `32e96af38bc447c863962215af98653d6ce018c5aa555aedbae674c8b0cb029e`，解包只读 `python3 -I -B verify.py "$REPO" . | cmp - verification.json`，收据 `f7d454ad…`。

**第 109 轮工程 · [单局 Probe](guard-learning/probe109/README.md) STOP，本局部关闭。** 开发 2 次，正式 0 局。27255 开发 283 世界帧，4/4 时点、12/12 实态，双席 4 次偏离 N 且实发、178 组原生回调，2 次进房并收到本人回执，另 2 次截尾。27262 监督器清场时进程组信号报权限错误，遮住原触发原因，PID、帧数和退出凭据未知，立即停批。事后两次核查未见进程、文件或 IP 端点残留，副本已清。持久化首错的修订仅纯夹具通过。工程清单 `918051bc…`，未验连续回收、完整局和首次终局，不训练、不迁移、不改 108。脱敏包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe109-stop-20261214-ZKE3111R.zip`，SHA-256 `7b4b4bd9806330367f4d970a404a8afce618252b61033db7f1d9e3b169c9a012`，解包只读 `sh verify.sh | cmp - diagnostic.json`，诊断 `c4a740b4…`。

**第 109 轮训练验证 · [候选核验](guard-learning/validation109/README.md) 通过，训练资格仍为 0。** 第 107、108 轮四条记录共用两组开局，39 次排名中 7 次选中项存在六列同值替身。108 有 1 次选了同值组的非首项。评审逐对核对 340 对同值项，分差均与 N 的微量破平项量级及步长一致。保留明确的并列规则，不将角色 ID、原分数或赢家加入模型输入。未测 109 接口兼容性。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/candidate-audit-109V-BdD29k2d.zip`，SHA-256 `b6de17643568839df4c343801a632a5119ea5eefeee33695dd3061d46095275c`，解包只读 `python3 -I -B audit109.py evidence`，收据 `63edec2c…`。

**第 108 轮 · [进程内原生 Probe](guard-learning/probe108/README.md) 跑完双局，冻结验收未通过，未迁移。** 本机引擎 1.15.38.1，8 次受限开发探测，正式 1 进程共 57.295 秒，无专服、客户端、MCPHost 和网络服务。正式 195 次外查均无 IP 套接字和子进程。27255 至 5400 帧未胜，840 帧已死的追猎者自 2640 帧缺失，93 个时点仅可一致性诊断。27262 在 3960 帧首次满足追猎方胜利。独立核 181、133 点，旧口径有效决定 5、4 次，仅工程诊断。活动表清零，但退出前两局各有世界、主艇及三角色仍可达。冻结复核器拒绝开发 7 最后一条零 RSS 的 `(Probe)` 路径记录。保留拒绝，不补跑、不签收。9 个 PID 均退出，运行副本已清除。冻结 `f24e2344…`，长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe108-20261214-uj4IVRne.zip`，SHA-256 `1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46`，解包只读 `sh verify.sh | cmp - diagnostic.json`，诊断 `c1ee34d1…`。

**106–108 复盘。** 106 分离加载和对局，因状态缺项 STOP。107 用原始行、本人回执和独立终点核回双局。108 证明无网络服务也可驱动原生对局和 N 基线，暴露跨局对象保留、短行覆盖与退出监测不一致。旧双边同步决策、逃脱奖励和历史回放仍有独立依赖，不能凭这两局替换。未训练、晋级或变更默认入口，两项原生胜率验收独立保留。

**第 107 轮 · 真实同局首例通过，已核关服。** [逐次脱敏](guard-learning/duties/harness/raid_wire.py)与[独立重判](guard-learning/duties/harness/raid_audit.py)核回两局。隔离 12/12，预检、宿主、启动各 1。N8 模式 N 双席 27255、27262 各 181 个任务时点至 5400 帧，完整签收 2，两个 `at90.win` 均为 false。六列候选共 435 项，29 次排名、28 次排名实发，旧口径有效决定分别 6、20。匿名首例 27255 h0 序号 1，帧 2 实发、66 闭合、82 向本人送达。短行诊断仅经合成验证，不追认 106。独立核三 PID、四口、口令副本及原路径，耗时 110.955 秒。仅开发证据，不授训练资格，不评强弱，69、105 三表 2048、既有裁决、五人哨站和 90 秒追猎各自验收不动。长期包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-adjudication-20261214-V8P4Knmk.zip`（SHA-256 `7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825`，收据 `e70b64448810db1368cbe14ee10253f20adb3158d45b896c0e2252b5fe95c415`），解包禁启动只读 `sh verify.sh | cmp - receipt.json`、`python3 -I -B recount.py | cmp - recount.json`。本局部结束。

**第 106 轮长期包。** 评审逐字节保全于 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-loading-20261214-IsNDvL3Z.zip`，SHA-256 `c8e9cce45f475450e7aafdc05193a66768ce55c5799f914dd9b0703e6b807249`，收据 `0deac142…`，原判 STOP。

**第 106 轮 · STOP，已核关服。** [加载等待](guard-learning/duties/patrol/n8_native_edge.py)与[控制器](guard-learning/duties/patrol/n8_controller.py)实测通过受理至入局。隔离 12/12，宿主、启动、27255 派发各 1 次。受理时尚未入局，加载两次更新超时后 8.084 秒确认同 PID 在线入局、零客户端，超时样本人数未知。两席各 4 次排名、实发和中断闭合，各收到 3 次前序回执。独立状态采样 81 份至 2400 帧，2430 帧 `raidstate` 回执未过 `state fields`，具体缺项未知。无独立 at90 或合格首例，27262 未派。关停 RPC 确认，独立核三 PID 退出、四口释放、口令和副本清除、原指纹不变。包 `/private/tmp/dda-n106.IsNDvL3Z/n8-loading-20261214-IsNDvL3Z.zip`（SHA-256 `c8e9cce45f475450e7aafdc05193a66768ce55c5799f914dd9b0703e6b807249`），解包只读 `sh verify.sh`、`python3 -I -B inspect_prefix.py | cmp - prefix.json`。不重开，旧判、69 状态、105 排除表及两项原生验收不变。

**第 105 轮长期包。** 评审保全于 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/whole-selection-20261214-TaAkmwuQ.zip`，SHA-256 `f4adbaf0e01a6f4f1992f1c63650a12620fe6b991b7281d6e47eea49761c6201`。

**第 105 轮 · [一代整局选择](guard-learning/duties/harness/whole_selection.py)未改善父版，独立手写挑战通过。** 90001 的 6 号训练 42 比 41 逃，90002 无合格项保留 M。新图 C 逃 212/384，M 217/384。C−M 为 −1.30 个百分点，整图 95% 区间 [−3.65, 0.00]，无新增逃脱，5 次失胜集中在 2 张多环图。相对共享 A（91/192）增 36 失 6，+7.81 个百分点 [+1.04, +16.15]，两线各 +16、+14，不能归功于本代选择。I 仅诊断。主复各 1152 训练、1152 外测，8 份材料一致，夹具另 108 局。实用 1920、预约 32、未用 96，合并 2048 图 `b9733071d3bfeb3dcdbdb683d3b2fa5c401aacbd4f51b3b3a3d0b022075d7488`。库外包 `/private/tmp/dda-r105.TaAkmwuQ/whole-selection-20261214-TaAkmwuQ.zip`，SHA-256 `f4adbaf0e01a6f4f1992f1c63650a12620fe6b991b7281d6e47eea49761c6201`，解包根目录 `sh verify.sh` 禁开局只读复核。

**103–105 复盘。** 103 的首次离线查询缺健康字段。104 已核空大厅，但 27255 请求后约 3.05 秒的更新超时在入局确认前中断，未取得可核决定与 at90。104 长期包 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-readiness-20261214-HFPmfZFc.zip`（`a7c0ca22…`，收据 `c87c2471…`）。105 只证实合成图整局选优可执行，训练增胜未迁移。仍缺跨图稳定的代际收益和真实同局决定至独立结算的证据。69 指针、旧判及五人哨站和 90 秒追猎两项独立原生验收不变。

**第 104 轮 · STOP，已关服，启动就绪通过，整局与个人首例缺测。** [启动判定](guard-learning/duties/patrol/n8_ready.py)只在绑定阶段等待。副本配置两次回读一致，未实测认证行为。预检 12/12，宿主和启动各 1 次。前两次更新超时，第 3 次于 24.459 秒核实同 PID 空大厅，监听与加载清单通过。27255 派发 1 次，随后首查返回离线且更新超时，立即停，27262 未派。无入局、两席或 at90 证据，不推断根因。关停 RPC 未确认，独立核实进程退出、四口释放、临时副本及口令清除、原路径未变。局部关闭，旧判与两项原生验收不变。包 `/private/tmp/dda-n104.HFPmfZFc/n8-readiness-20261214-HFPmfZFc.zip`（SHA-256 `a7c0ca22168f9b7783f1cd4546c35f87c38be2ef9545a037bd1804dc1af81183`），解包只读 `sh verify.sh`、`python3 -I -B verify-stop.py`。103 原包已由评审保全至 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-native-edge-20261214-0l6STKKE.zip`（`bbb60516…`）。

**第 103 轮 · 原生开发采集 STOP，已核回收。** [共用控制器](guard-learning/duties/patrol/n8_controller.py)接入[专属边界](guard-learning/duties/patrol/n8_native_edge.py)，102 离线回归 10 条流程、62 项契约通过。无游戏预检 12/12，专属宿主 1、启动请求 1、开局 0。首次 `game_status` 只列出本轮服务 PID，`online=false`、健康字段缺失，绑定阶段以 KeyError 停止。正式双通道归属、空大厅、加载、两席决定与 at90 均缺测，无首例或胜负分母。随后 `stop_game` RPC 报错，独立核实三进程退出、端口释放、口令与副本清除、原路径指纹不变，含预检 34.1 秒。未重试，具体原因未定。69、99 三表 1984、旧 STOP/BLOCKED 与两项原生验收不变。

[禁启动复核](guard-learning/duties/tests/check_n8_103.py)用 `cd /private/tmp/dda-n103.0l6STKKE/unpacked && sh verify.sh && python3 -I -B verify-stop.py`。库外包 `/private/tmp/dda-n103.0l6STKKE/n8-native-edge-20261214-0l6STKKE.zip`，SHA-256 `bbb6051644d8d5abc7905ac1746d667603eb3ef034e3a302de545388ab308d52`，收据 `f0bd5de6…`。102 长期原包 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-controller-20261214-0eK2KjCO.zip`（`45ccc226…`）已核，仍仅 OFFLINE_ONLY。

**第 102 轮 · [N8 共用控制器](guard-learning/duties/patrol/n8_controller.py)离线验收通过，仅限控制契约。** 正式 10/12 条内存流程、62/64 个小用例。[预检与反例](guard-learning/duties/tests/test_n8_controller.py)走正常构造和隔离子进程，错目标（含状态查询）、未绑定、错局均在运输前拒绝，日志失败保留原因并停止放行。第 93 轮合成事件接入同一入口，首局 600 帧、6 个非空排名、5 个排名实发、4 个旧口径有效，次局 5400 帧无决定仍保留终点。9 个坏流程均未派次局，10 条各模拟关停一次。新原生证据、合格训练样本及所有真实启动、探测、训练、晋级均为 0。

**100–102 复盘。** 100 只确认一次健康回执，实际监听未验收。101 无游戏监听和隔离通过，启动前夹具缺 job，维持 BLOCKED。102 证实异常遮蔽和目标校验可被分别检出，不授予启动许可。下次经评审安排时直接复用 `patrol.n8_controller.run(plan, edge)`，只接入当轮隔离、运输、日志和监护等真实边界，不复制控制流程。最小未知项仍是同一专服身份下的真实空大厅、插件、两席回执与独立 at90 能否贯通。69 可信状态、99 三表 1984、旧 STOP/BLOCKED、五人哨站和 90 秒追猎独立原生验收均保留。

[只读核验](guard-learning/duties/tests/check_n8_controller.py)用 `bash /private/tmp/dda-n102.0eK2KjCO/unpacked/verify.sh`。包 `/private/tmp/dda-n102.0eK2KjCO/n8-controller-20261214-0eK2KjCO.zip`，SHA-256 `45ccc22612f350c30cef5b3fe4d9e962e5eb88d652212f5376101033a5795f21`，设计 `37699743…`，收据 `f3d2f303…`。101 长期包 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/listener-audit-20261214-0EdEWHff.zip`，原摘要已核。

**第 101 轮 · 启动前 BLOCKED，专属宿主、启动请求与开局均 0。** [具名监听检查](guard-learning/duties/patrol/n8_listeners.py)在唯一无游戏预检中核回 PID、FD、端点及进程组，区分 1 个监听和回环连接两端，原隔离 12/12 通过。随后启动前错目标夹具仅设 pid，[新增记录](guard-learning/duties/patrol/n8_audited.py)先取未初始化的 job，触发 AttributeError，未到预期拒收检查，按约定停止。实际服务监听、大厅、个人决定及 at90 缺测。预检进程退出、端口释放、临时副本清除、原路径指纹未变均已核。69、99 三表 1984、旧判及两项独立原生验收不变。

[禁启动复核](guard-learning/duties/tests/check_n8_audited.py)用 `bash /private/tmp/dda-n101.0EdEWHff/unpacked/verify.sh`。库外 `/private/tmp/dda-n101.0EdEWHff/listener-audit-20261214-0EdEWHff.zip`（SHA-256 `892f7ed6356aac61c6279a32abdd60bf21da5e5154f37839f78f11d1b582f7f5`）。100 原包已保全到 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-window-20261214-YPOK5e2P.zip`，原摘要不变。

**第 100 轮 · N8 原生窗口 STOP，已关服。** [一次预检](guard-learning/duties/patrol/n8_channels.py)两通道通过，回环 HTTP 200，UDP 39904 可绑、收发均明确拒绝。[隔离窗口](guard-learning/duties/patrol/n8_window100.py)启动 1/1，收到一次本轮 PID、零客户端、未在局内的健康回执，随后监听身份逐行比对失败。两路都过才存端点，未留下失败行，无法定位具体通道。大厅未验收，插件身份与持续零连接缺证，开局 0/2，个人决定及独立 at90 缺测。监护 32.663 秒，宿主和专服退出、端口释放、口令及副本清除、原路径指纹未变均已核。无重试，零训练、晋级或写回。69、99 三表 1984、旧判和两项独立原生验收保留。

库外 `/private/tmp/dda-n100.YPOK5e2P/n8-window-20261214-YPOK5e2P.zip`（SHA-256 `8bd6614444770f8bedee56b73369ab7878557dd74cc1b9574a3506e777a15209`）。[禁启动复核](guard-learning/duties/tests/check_n8_window100.py)用 `bash /private/tmp/dda-n100.YPOK5e2P/unpacked/verify.sh`。99 长期包已保全到 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/priority-20261214-HHJmCA27.zip`，原摘要不变。

**第 99 轮 · [冻结执行对照](guard-learning/duties/harness/priority_test.py)完成，能赢下部分手写未胜局，未通过整体超越筛查。** 32 新图、192 条件，A 与在位 I 各实跑一次/条件。按两种子共 384 个配对位置，M 保留 avoid/1 最小碰撞选项数，在 8 图 14 个不同条件新增 24 胜（16 截、8 平转逃），另丢 12 胜均转平。M−A 净增 12 胜，+3.125 个百分点，整图 95% 区间 [−2.08, +8.33]，只有区间下界未过。152 个首岔的三项成本全部相同。M−U 通过独立改善筛查，+47 胜（+12.24 个百分点 [+6.51, +18.75]），其中 25 胜补回 A 原胜，22 胜为 A、U 均未赢；仅首次干预的 F 比 U 多赢 17 局。M 比 I 少 6 胜。无重训、晋级或写回，本局部关闭。

主复各 1536 局、7307 拍，[逐拍独立核验](guard-learning/duties/harness/priority_audit.py)及材料比对通过。手写夹具另 96 局。排除三表 1856+32+96=1984，合并 `293d3d7063067437b539a14adaa0948a17621d3073ad8c38e5f4178c6daa6c14`。库外 `/private/tmp/dda-n99.HHJmCA27/priority-20261214-HHJmCA27.zip`（`4144c203b8cd537d0f29b89ae63122c15304829f2384709fd7542c1bf3bfecff`），从 duties 禁开局核验 `bash /private/tmp/dda-n99.HHJmCA27/unpacked/verify.sh`。98 长期原包在 `/Users/sherd/Library/Application Support/Deep-Diving-Armory/ResearchArchives/greedy-growth-20261214-IUStj5mo.zip`。

**97–99 复盘。** 97 的旧配置绑定拒绝，回环往返未完成，候选未测，原生采集仍 BLOCKED。98 两代自主采集、加训和异进程续接跑通，N2 比 N0 只多逃 2 次，较 A 少 39 次，收益未过。99 改善了冻结 N2 的执行表现，仍缺稳定超过手写的证据。第一项计数不代表实际概率，首岔也不能单独解释整局得失。结论限于离线合成图和冻结三席，不能外推持续成长或实服。69 可信状态、旧 STOP/BLOCKED 以及五人哨站和 90 秒追猎各自独立原生验收不变。

**第 98 轮 · [贪心轨迹两代加训](guard-learning/duties/harness/greedy_growth.py)完成，收益未过。** 从 90 的两条 T 末版续训，N1 异进程复载后在第二代 128 局中有 6 局在相同前缀下选出与 N0 不同的动作。终测 N2 逃脱 157/384，比 N0 多 2 次（+0.52 个百分点，整图 95% 区间 [0, +1.56]，两种子 −1、+3），仅在固定席的一张多环图净增。手写 A 实跑 98/192，配对后 N2 少逃 39 次（−10.16 个百分点 [−16.15, −4.69]），多环族净差 −114。主复各 2354 局，夹具另计 90 条，[独立核算](guard-learning/duties/harness/growth_audit.py)通过。三表 1824+32+96=1952 张，合并 `2e8bd28a66fcf944c13fbae6c0af81b1021cfe5b4ddd5d9b509b02ac5787fff2`。库外 `/private/tmp/dda-n98.IUStj5mo/greedy-growth-20261214-IUStj5mo.zip`（`e092ef80439701a40a1cd20b92da4dc458c91384022ff159ff4b0868ff4eccc5`），从 duties 禁训练禁开局复核 `bash /private/tmp/dda-n98.IUStj5mo/unpacked/verify.sh`。仅离线合成图，69 状态、旧判与两项原生验收不变。

第 97 轮 BLOCKED 原包已长期保全在 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/bind-window-20261214-RKAY1uyg.zip`，本轮未测端口或启动服务。

**第 97 轮 · 绑定预检 BLOCKED，未开服。** 旧等价对照 1 套，x64 .NET 8 的游戏 UDP 通配绑定和无关端口均报 `AccessDenied 13`。本次子进程已监听回环 TCP，但宿主 HTTP 往返报 `HttpRequestException 0x80004005`，内层错误未知。按预封条件停在对照，候选未测，无法确定第 96 轮唯一根因或保证通配隔离。启动 0、开局 0，大厅、at90 与真实决定均缺测。两进程已退出，四端口释放，临时副本已清，原路径指纹一致。库外 `/private/tmp/dda-n97.RKAY1uyg/bind-window-20261214-RKAY1uyg.zip`（`b477e8ef286984aa2a6a3d16823cc05dc62e1e89e8089cc89274c555ae4769b3`），只读复核 `python3 -I -B /private/tmp/dda-n97.RKAY1uyg/unpacked/verify.py`。第 96 轮原包长期位置为 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/native-window-20261214-p3T9Rvzg.zip`。本局部关闭，旧判与两项原生验收不变。

**第 96 轮 · 双席 N8 原生开发采集 STOP，已关服。** 专属宿主启动请求 1 次，进入大厅未通过，27255、27262 均未派发，整局裁判缺测，可接收决定 0。健康回报前专服退出，客户端数未证。私有目录实见 MonoMod 辅助文件，与本机程序集资源逐字节一致。Lidgren 在 `Socket.Bind` 报权限拒绝。为阻止外联，研发另将 IP 通信限制到回环控制口，可能阻断专服绑定，未验证因果。无重启、补局或训练。监护 20.284 秒，独立核对进程退出、三端口释放、口令和副本清除、原路径指纹不变。库外 `/private/tmp/dda-n96.p3T9Rvzg/native-window-20261214-p3T9Rvzg.zip`（`b10ed79b48bec74798a3ed3ee77fd976398e10f0b8a0ec2f5b8437169a42235c`），从 duties 只读运行 `bash /private/tmp/dda-n96.p3T9Rvzg/unpacked/verify.sh`。本轮启动额度已用尽。

**94–96 复盘。** 94 在大厅前触发两项运行库故障，原 STOP 和锁不变。95 原包已由评审留存于 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/runtime-precheck-20261214-eb1xrk1a.zip`，仍为 BLOCKED。同目录独立 `runtime-gate-20261214-ukhvkco.zip`（`14492ef6b8e65b32e2d51c78dcd2c5338c397238eab6f25eab7ac81104262f55`）只证实候选文件与自有互斥量检查通过。96 的一次同模板自有名检查也通过，仍缺同一受限上下文中的服务端口绑定与真实就绪证据，更无可对齐的个人输入、执行回执和独立 at90。69 可信状态、91 排除 1856、原 STOP、五人哨站及 90 秒追猎独立验收不变。

**第 95 轮 · [运行库预检](guard-learning/duties/studies/runtime-precheck.md) BLOCKED。** 94 附加写入限制在探针执行前被平台拒绝（sandbox_apply 退出 71），两项旧故障均未动态复现。独立 x64 .NET 8.0.0 本底下，空文件 mkstemp、Global 类自有命名互斥量的创建及重开均成功并清理。未试候选，无原生就绪证据。零启动、无提权。库外临时包 `/private/tmp/dda-n95.eb1xrk1a/runtime-precheck-20261214-eb1xrk1a.zip`（`33448a2e787b1d8e4ee7176e9e5ae84f5dd00f00c36f19febff404a24798695e`），只读核验 `bash /private/tmp/dda-n95.eb1xrk1a/unpacked/verify.sh`。94 启动锁与 STOP、69 可信状态、91 排除 1856 和五人哨站、90 秒追猎独立验收均不变。

**第 94 轮 · [双席 N8 原生采集](guard-learning/duties/studies/n8-native.md) STOP，已关服。** 唯一授权启动已用，未到大厅，27255、27262 均未开局。隔离副本的 MonoMod 临时库创建报权限错误，DDA 与 MCP 未成功加载，Lidgren 在创建全局互斥量时抛错退出。无实局分母、无可用原生决定。监护 120.795 秒，另进程确认专服和宿主均已退出、三端口释放、口令已清、原路径基线未变。未重启或补局。库外 `native-link-20261214-FFEyBRNO.zip`（`6589283060c335a054308287332b7216a4765bf945ecc2bd9411788031ba72f9`），从 duties 运行解包的 `bash verify.sh`（传脚本绝对路径），仅复核停止证据。69 可信状态、91 排除 1856、旧 STOP、五人哨站与 90 秒追猎各自验收均不变。

**第 93 轮 · [N8 运行时采集接入预检](guard-learning/duties/studies/runtime-link.md)两项通过，原生可训练样本仍为 0。** 8 段合成环境仅跑一版 27 次 Choose。[收端](guard-learning/duties/harness/runtime_link.py)逐条索取运行证据，未读调度脚本，先封存再对照。252 条可比记录、130 条个人事件、8 个独立终点标记一致，含 1 个整局截断。24 个前缀隔离、24 项文件拒错通过。库外完整研究副本共用 8 份源码，一次离线编译核到 31 条必要调用关系，未运行。复核包 runtime-link-20261214-u3RQ53yb.zip，SHA-256 `ed9ab6cefac9cc1336d22295d7dd784b0e8f9501b133fbe87fb8feb5ff854af5`。

**91–93 复盘。** 91 采样让 T 比贪心少逃 10 次、P 少逃 76 次，相对差扩大未证明 T 自身增强。92 的 14 个有效决定来自合成脚本。93 从方法内记录调用和实际回调，解除收端对脚本的依赖，仍未验证真实调度、转向、开销和结算。须另行授权原生运行，在同一局显式绑定开局、角色、执行与独立 at90 裁判，才能审查真实个人经验。采集检查不计实力增长。五人哨站与 90 秒追猎仍分别验收，69 可信状态、91 排除 1856 和既有 STOP 不变。

**第 92 轮 · [追猎决策与执行关联](guard-learning/duties/studies/decision-link.md)合成链路通过，原生可训练样本 0。** 8 段双席脚本，隔离 .NET 两版各 27 次 Choose，扣除新增旁表后 318 条共同输出逐字节一致。21 个非空排名、105 个六列候选。3 次空排名未占用执行号，3 次缓存恢复新增执行却没有排名。24 次执行全部闭合，20 次发出。9 次前序回执可证送达，其中 8 次同帧，另 2 次同帧重试在选择后才闭合。8 个整局标记中 7 个终点已知，1 个截断保留未知。[接收器](guard-learning/duties/harness/decision_link.py)分开绑定调用、排名、执行和裁判。环境、回调与末态为合成，仍缺授权实采的同局证据。复核包 decision-link-20261214-jx3pKvuh.zip，SHA-256 `01041f8eb5fb37c487587c7bdc0a87cfb9a481463a9383349750a7e31dc7ef97`。69 可信状态、91 排除 1856、旧 STOP 和两项独立原生验收不变。

**第 91 轮 · [冻结执行对照](guard-learning/duties/harness/frozen_execution.py)检出相对差扩大，未见 T 自身增强。** 只复载 90 的四个末版。32 张新图上，T 相对 P 的逃脱差从贪心 −17 变为采样 +49，交互差 +66/384，即 +17.19 个百分点，分族整图 95% 区间 [+8.85, +25.26]。采样下 T 比 P 多逃 27、22 次，合并差 +12.76 个百分点 [+4.43, +20.31]。切换到采样后 T 少逃 10 次，P 少逃 76 次。两种执行下 T 都落后手写 A，不替换、不晋级，不能唯一解释上轮跨阶段反差。零训练，主复各 1920 局逐字节一致，另有合成夹具 120 局。[只读审计](guard-learning/duties/harness/frozen_audit.py)包 frozen-execution-20261214-dmCZShMJ.zip，SHA-256 `312673e46fbe23e051a4f51ad114c6124ee71743181a03938dad654e4704ad5e`。排除表 1728 实用、32 预约、96 未用，合并 1856，摘要 `de1c48898b85c1c9a8305f4c8e493a1366b6c92d3a0e78b01366e7154c3d0f0c`。本局部关闭，69 可信状态、原 STOP 与两项原生验收不变。

**第 90 轮 · [移动方连续行动与整局反馈](guard-learning/duties/studies/active-policy.md)工程通过，收益筛查未过。** [候选头](guard-learning/duties/harness/escape_head.py)从 avoid/1 等序零修正起步，在 room-duel/1 逐拍行动。两个种子真实反馈 T 相对同对手内打乱反馈 P 分别少逃脱 16、3 次，合并 163 对 182（各 384 个位置），差 −4.95 个百分点，整图 95% 区间 [−9.64, −1.30]。101 对轨迹分歧，23 对净分改变，均在多环图。相对手写起点 T 少逃脱 57 次、净分少 156。主复各 1024 训练加 1152 留出，材料逐字节一致。[只读审计](guard-learning/duties/harness/escape_audit.py)包 active-policy-20261214-vaE7vXbi.zip，SHA-256 `7bc3fe5f4710249a0015480dcc45083db8c012187de96754b3d03d2de61ca3fe`。独立排除表 1696 实用、32 预约、96 未用，合并 1824，摘要 `37e5f4f64c28677bc33ccb96bd920b297bf8485bde1e4963b4f29dde689c5c63`。无晋级写回。

**88–90 复盘。** 88 的追猎实录可重建个人时序，缺新六列。89 的合成调用核实采集不干预，缺真实整局终点，不能和 88 拼样本。90 在独立图任务中打通行动、终局更新和复载，训练采样的逃脱优势未在冻结贪心外测保留。仍缺同任务同局的真实拍前输入、实际执行和整局结果。五人哨站与 90 秒追猎的角色和终点不同，仍须各自原生验收。69 可信状态、旧账本及既有 STOP 不变。

**第 89 轮 · [N8 拍前候选描述](guard-learning/duties/studies/route-input.md)四项接口验收通过，采集局部结束。** [库外插桩](guard-learning/duties/patrol/route_capture.py)用真实 PatrolRoute 和原权重在合成小图对照原版、关闭与开启观察，每列 87 次。选择与有序合法域一致，79 次非空包含 809 个候选，六项描述和原分数逐位核对无差异，8 次空集另记。[个人事件旁表](guard-learning/duties/harness/route_events.py)只交描述与掩码，选择另存。旧 1360 个位置仍无完整六列，不能套用哨站权重。未运行游戏或原生桥，仍缺实测个人时序与执行、送达、整局终点的对齐。两项原生验收不变。库外 route-input-20261214-ONsr0J4F.zip，SHA-256 `e97b0aed0fbe029973e085543478a33493321284e4f416538ae6237178ccf233`。

**第 88 轮 · [个人决策经验与输入适配](guard-learning/duties/studies/personal-events.md)三项接口验收通过。** [流式读写器](guard-learning/duties/harness/experience.py)把观察、选择、实发、闭合、送达与每局唯一终点分开。12 局追猎含 2 局无决定，83 次选择、1360 个合法位置，82 实发、7 截止、63 次有明确前序送达、75 次原定义有效。逐次改选均在分歧帧停止。964 个位置可判断与本人上次选择是否相同，六维完整 0 个。追猎缺哨站的角色、目视、职责与定时换舱语义，83 次都拒绝错接。哨站仅用前 16 开发组 64 局，87 原样导入模型对 128 条个人前缀的记忆和价值与旧实现误差均为 0。仍需按任务补采候选特征及来源，不能从整局终点推断未选动作。未训练或开局，两项独立原生验收仍待完成。[只读复核](guard-learning/duties/harness/experience_audit.py)对应库外 personal-events-20261214-NwQezVjN.zip，SHA-256 `cea9ade9e9ca78e9a6f0f83b001963e4033ed5d2300960dcb37cffbe36004373`。

**第 87 轮 · [模块注册、独立训练与权重兼容](guard-learning/duties/studies/crew-modules.md)三项工程验收通过。** [注册与加载](guard-learning/duties/harness/crew_modules.py)按名区分存在、推理和训练。第 86 轮真实模型按摘要迁入，旧无 Adam，按张量新建。增挂第五输入与二元头、64→96 加宽、异进程复载后，256 条旧输入六步序列的四头原值与记忆最大误差 0。20 项负例均阻断。[独立训练](guard-learning/duties/harness/crew_train.py)只用手写夹具，共 21 次更新。新头 BCE 0.693147→0.678674，旧价值头 0.906494→0.879449，分别单训时其他头输出及未选张量和动量不变。切回新头的下一步连续与异进程恢复字节相同。解冻共享层仍可能改变其他输出。

**85–87 复盘。** 85 审计入口错序，STOP 永久保留，留图增胜未知。86 证实个人记忆能参与预测，历史筛查未过。87 证实如何加模块、保留旧输入行为和续训，合成标签不能证明任务能力。需要原行为时复载原版或 imported，卸载扩展不会撤销已做的训练。未读原生或留组数据，零新局、零晋级。69 可信状态、82 三表 1760、68/70/72/85 STOP 均保留。五人哨站与 90 秒追猎仍各待独立原生验收。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/crew-modules-20261214-epnKD3DY.zip`，SHA-256 `f7f40aeac1f215aa2584ee2bab0c3431f764d45f4b4c3da958597f7f9684add6`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/crew-modules-20261214-epnKD3DY/verify.sh"`，禁训练、禁开局只读收据 `78864f59…`。

**第 86 轮 · [个人短序列价值网络](guard-learning/duties/harness/sequence_study.py)工程通过，历史预测筛查未过。** 84 真实父表只用于职责兼容，训练前后两角色所有输入和缺扩展回落均一致。85 只核 STOP。共享 [24→64→32→GRU(32)→16](guard-learning/duties/harness/crew_gru.py)，角色记忆分开，只有价值头受监督。原开发前 16 组 128 条个人序列，六帧整批反传 16 步，训练 BCE 0.692055→0.640679，主复字节一致。末 8 组 32 局的常数减网络 Brier 为 −0.002764，两图 +0.039210、−0.044737。逐步清零改变 64/64 个预测，Brier 0.226725 低于原 0.237383，仅诊断。只能预测实际分工后的历史结果，未证明策略变强。零新局、零晋级，69 可信联赛、82 三表 1760、68/70/72/85 STOP 不变。五人哨站与 90 秒追猎仍各待独立原生验收。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-memory-20261214-pTdwdL6m.zip`，SHA-256 `e830ce5c5487b27f06d1d0366f018567a10d5c9372613104de5c84e0e4df4ea0`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-memory-20261214-pTdwdL6m/verify.sh"`，禁拟合及开局，收据 `b51e76f4…`。

**第 85 轮 · 哨站双输入扩展 STOP，开局分工局部结束。** 我在[独立审计入口](guard-learning/duties/harness/wing_structure_audit.py#L186)把终局标签与映射的参数顺序写反，第 146 行校验停止。手写夹具直接按形参传值，漏测实际入口解包。只读复核确认原 24 行映射相符，未改封印、未补跑。旧表 10/11 已复制为 1100/1111，独立核分未完成，迁入未验收。两折已冻结，留图 A、B 的联合分工各改 10、6 组，查分 0/24 对，增胜未知。仅用 96 条开发旧记录，逻辑评分 12288 个位置含 384 复用。静态邻接位仅据现存两图还原，采集时地图字节未获证明。未读验收行，零新局、零晋级。69、82 三表及既有 STOP 不动，五人哨站和 90 秒追猎仍各待原生验收。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-structure-20261214-dAtrh0aQ.zip`，SHA-256 `d5f9dd5fe1039c68540eccac76c8f913c3965766625af672c5c60c30bf9f9d09`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-structure-20261214-dAtrh0aQ/verify-stop.sh"`，退出 0 只证明 STOP 可复现。

**第 84 轮 · [哨站增量接入](guard-learning/duties/harness/wing_resume.py)通过，未产生新战绩。** 原冻版直接迁入为第 0 代，已包含全部 24 组。正序及逆序重导各 0 新增、0 重计、0 新代，检查点字节不变。独立历史回放 8→16→24 组选表 00/11→10/11→10/11，按段只计新增 128 项，各前缀 16 表与原函数全算一致，终版与原权重 SHA-256 同为 `ba6403b3…`。末段相对首版改选 4/8，7 胜对 5 胜。全批原版与表空间最佳均 18/24，事后逐组取优上界 21/24，不可部署。

**82–84 复盘。** 82 失视估值得更准却未改善逐局终点，83 同舱代理还会把追猎总体排序判反。可复用的是冻结、身份核验、配对和独立审计，房间模型的角色输入、动作与计分不能直接移用到原生整局。84 只证实旧评分能接续。真实加练还缺未见、用途预登记的完整四臂开发组及各角色目视位与终局回执；衡量收益另需隔离新开局对冻结父版、同档主动手写及正式组做完整任务比较。五人哨站和 90 秒追猎仍各待独立原生验收。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-increment-20261214-dZCTdphf.zip`，SHA-256 `87c362658daa82cba693af59c84456239bbc62d252fd6d78eb753a3fa2159f9d`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/wing-increment-20261214-dZCTdphf/verify.sh"`。未读原生验收行，69 可信联赛与 82 排除 1760 图不动，68/70/72 保持 STOP。

**第 83 轮 · [同舱代理与原生整局判胜](guard-learning/duties/harness/room_proxy.py)不可逐对互换。** 只读 144 条旧沙盒记录。五人哨站 96 局开局即同舱，误报 34 局，掩盖候选与主动手写在 6/32 个开局的任务差异。90 秒追猎错 13/48 局（4 误报、9 漏判），3/16 个开局的比较改变，候选相对手写从同舱多 2 局变为任务少赢 1 局。没有单开局直接反向。原任务哨站 21 比 23、追猎 13 比 14，均未达原门槛。两项分别按完整原生终点验收，同舱只作事后诊断。缺同策略同场景跨端回执及正式战役结算，不能估计迁移率。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/room-proxy-20261214-ElHfw4Pc.zip`，SHA-256 `7ab8025eb6908c69e71d47e3fd3b9a5705176d088c81bf4bfdfe75e0812ed031`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/room-proxy-20261214-ElHfw4Pc/verify.sh"`。新图、开局、训练和写回均为 0，沿用 82 的 1760 张排除表与 69 可信状态。五人哨站、90 秒追猎仍各待独立原生验收。

**第 82 轮 · [移动方失视估值](guard-learning/duties/harness/visibility.py)未带来额外行动收益，规划局部关闭。** 只复用 81 训练 I 的 27 图 106 局 207 个不可见拍，此前见过对手的仅 16 拍。新图 I 首次失视 15 图 48 局，零估值、常数 K、岭回归 L 的均方误差依次 0.2500、0.1993、0.1561。L 对零截断 M、对 K 各有 46、47 对轨迹分歧，三者 192 对终局逐对相同，均为 113 逃、28 截、51 平，两项净差区间均 [0,0]。L−I 通过四门，净分均差 +0.1354 [+0.0208, +0.2813]，多逃 11、少截 15，M−I 完全相同。不能归功于失视估值，无晋级写回。五人哨站与 90 秒追猎仍各待独立原生验收。

新增训练局 0，外测 768 局及唯一复验共 1536 局，禁开局解包核验通过。库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/visibility-20261214-FHZoUWIx.zip`，SHA-256 `bd32e1e9f7797daa2e5be20e15ecbb247990d62f7e910cce408c94abca5a7f59`，收据 `35247b41…`。在 `research/guard-learning/duties` 执行 `bash "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/visibility-20261214-FHZoUWIx/verify.sh"`。后续排除实用 1632、预约 32、未用 96，共 1760 图，合并摘要 `b784cdec3993414bc8549f075bbf9d6d2311874eb8adee033510316ca385b612`。

**第 81 轮 · [移动方连续规划](guard-learning/duties/harness/horizon.py)两项判断均未通过。** 新训练 128 局，31 图提供 494 个可见拍。外测每列 192 局，未来逐拍优化的 M 与未来按在位续走的 R 有 22 对轨迹不同，计分全同，主差及区间均为 0。M 对真实在位 I 多逃脱 6 次、少被截 16 次，净分均差 +0.1146，整图 95% 区间 [−0.0208, +0.2813]，仅下界未过。净增 22 分全部来自双环图。无晋级写回。

**79–81 复盘。** 第 79 轮改道却没有一次非胜转胜。第 80 轮在完整状态和已知未来流下，移动 14/32、搜寻 4/23 从已试首动作仍有赢法，不能当作共同策略胜率。第 81 轮从新局学习，在 I 外测可见拍上预测损失 0.454，均匀估计 1.351。当前缺口是将一步预测优势转成跨图稳定的实际逃脱收益。不可见后继按零截断的 21.24 万条模拟转移未验证真实续值，不能据此归因。五人哨站与 90 秒追猎仍各待原生验收。

[手算夹具](guard-learning/duties/tests/test_horizon.py)及[逆序审计](guard-learning/duties/harness/horizon_audit.py)通过。主复各 704 局、665833 条唯一规划转移，文件一致。后续合用实用 1600、预约 32、未用 96，共 1728 张，摘要 `4066e93672c2e8a08f7ef16e51dcc1376b1eb7254b473fd5d13c2d3ad5294bf8`。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/horizon-20261214-8kP09xgi"`，运行 `bash "$r/verify.sh"` 禁开局、训练与旧搜索复核。同名 ZIP SHA-256 为 `fd6724d459245e265f66dbe671f954365253d161a4f7add38e53df0d00658b86`，分层见包内 `strata.md`。

**第 80 轮 · [折返切点可达性](guard-learning/duties/harness/cutpoints.py)完成，折返局部关闭。** 第 79 轮原训练触发且非胜的条件中，移动 32 条有 14 条仍可逃脱，搜寻 23 条有 4 条仍可拦截，触发拍计数界分别为 [14,14] 和 [4,4]。18 条均可从已试首动作获胜，集中在多环图，移动 7 图、搜寻 2 图。其余各有 6、3 条证实要提前，12、15 条从开局无解。搜寻另 1 条仅在提前阶段触限未知。固定完整状态和未来流逐条件求解，不能当作共同策略胜率、标签或折返因果。

[合成夹具](guard-learning/duties/tests/test_cutpoints.py)与[独立证书核验](guard-learning/duties/harness/cutpoint_audit.py)通过。一次搜索 102810 边，零新局、训练、构图和发布，排除仍为第 79 轮的 1664 张。五人哨站与 90 秒追猎仍待各自原生验收。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/cutpoints-20261214-0W3U3Fvj"`，运行 `bash "$r/verify.sh"` 禁求解、禁开局复核。逐条索引见包内 `cases.md`，同名 ZIP SHA-256 为 `f57032fbe335fea9e1089aab25241dcc2cae5808b7dc14354949b1c4f6a371a6`。

**第 79 轮 · [折返后的策略搜索](guard-learning/duties/harness/return_policy.py)两侧均无提名，正常止于训练。** 新图各 128 个条件，移动 I 为 73 胜、34 负、21 平，其中 36 次触发；搜寻 I 为 83 胜、24 负、21 平，其中 26 次触发。各侧 8 项都改了轨迹，却没有把一次非胜变成胜局。移动各少赢 3–4 局、净少 21–27 分，搜寻各少赢 1–3 局、净少 3–25 分。未生成外测图，不能推断新图迁移或折返因果。联赛不变，五人哨站和 90 秒追猎仍待独立原生验收。

[夹具](guard-learning/duties/tests/test_return_policy.py)和[独立审计](guard-learning/duties/harness/return_audit.py)通过。每批训练逻辑 2304、实跑 752、复用 1552，唯一复验逐文件一致。收据 `592b8e20…`，合用实用 1536、预约 32、未用 96，共 1664 张，摘要 `5147abde57e6060a2853a0bce361bc5df1388d7c2ee226bff1353b3774494bf0`。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/return-policy-20261214-rR22UYd8"`，运行 `bash "$r/verify.sh"` 禁开局核验。逐项证据见包内 `strata.md`，同名 ZIP SHA-256 为 `aee448f396887f7b9189748c4b8895055b045a8b7120b6bf65110e022f1ee72d`。

**第 78 轮 · [双侧独立挑战](guard-learning/duties/harness/dual_challenge.py)在 A 阶段正常结束，两侧均保留真实在位 I。** 同一第 69 轮快照上各测 192 对，移动 C 比 I 少逃脱 3 次、多被截 17 次，净分均差 −0.1042，整图 95% 区间 [−0.2396, +0.0208]。搜寻 C 将 14 负和 38 胜都变成平局，净分均差 −0.1250 [−0.2240, −0.0208]。两侧各自四门全未过，B 未生成，额外对手表现未知。P 仅诊断。零训练、零联赛写回。

**76–78 复盘。** 第 76 轮加入平负偏好后少负 44 局，也少胜 28 局。第 77 轮统一续局后比 D 多赢的 40 局全来自移动。第 78 轮换成真实在位作参照，两侧均未达到替代条件。当前首要缺口是面对较强对手时把保平转成任务成功。搜寻 C 对在位和前任各仅拦截 2/64，I 各 21/64。五人哨站与 90 秒追猎仍需各自原生验收。

[禁开局夹具](guard-learning/duties/tests/test_dual_challenge.py)与[独立审计](guard-learning/duties/harness/challenge_audit.py)通过。主复各 1152 局，逐文件一致，收据 `b13925f6…` 只读重入零开局、零提交。后续排重合用实用 1504、预约 32、未用 96，合并摘要 `b2f2c588762666382b0fa804c9322cfeb5d9d34d023cf287b5546ed0c51b5beb`。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/challenge-20261214-lcdqLuK7"`，运行 `bash "$r/verify.sh"` 只读核验。分层与转移见包内 `strata.md`，同名 ZIP SHA-256 为 `daf52aae724ad1756bfe3cb0ef0ed0e3bf9421c8ea9cfc65ffeecdeaf203e1fe`。

**第 77 轮 · [统一续局重标偏好](guard-learning/duties/harness/unified_suffix.py)通过本批六项判据。** 384 个配对位置中 C 赢 159 局，原 D 赢 119 局，胜率差 +10.42 个百分点，整图 95% 区间 [+5.99, +15.10]。40 场增胜全部来自移动方，搜寻虽有 48 对轨迹分歧，终局全同。相对 V，移动多赢 19、少负 46，搜寻胜场持平、少负 55。结论限于给定 P、流与对手，不推断双方同步增强或超过在位。无晋级写回，偏好学习局部关闭。

第 74 轮原开发 2048 局只读复核。保留第 76 轮 2125 对，改为分歧后按冻结 P 续局，872 保向、1185 同分、68 反向，原 18 类互逆偏好有 16 类两支同分。[禁开局夹具](guard-learning/duties/tests/test_suffix.py)及[独立审计](guard-learning/duties/harness/suffix_audit.py)通过。主批 981 条训练分支加 1152 局外测，含唯一复验共 4266 局，两批各 12 份材料逐字节一致。五人哨站、90 秒追猎仍各待独立原生验收。

在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/continuation-20261214-DXM97tdn"`，运行 `bash "$r/verify.sh"` 只读核验。同名 ZIP SHA-256 为 `3ebbec40aa5b4506be71b57a765015705b5d324b527aad3582cc0964d88c65a9`。接续 `experiment/main` 实用 1472、预约 32、未用 96，合并排除 1600，摘要 `4e5f54b93e9ad74e47b1abdce15e612135144963dbfa3a77613479eee40621d2`。

**第 76 轮 · [成对偏好学习](guard-learning/duties/harness/preference.py)减少了失败，但没有守住胜率。** 在第 74 轮开发记录上，D 保留 V 的胜对非胜比较，并加入移动 54、搜寻 29 个无胜条件的 994 对平负偏好。独立外测 384 对，D 比 V 少负 44 局，负率降低 11.46 个百分点，整图配对 95% 区间 [3.39, 19.79]。移动少逃脱 25 次、搜寻少拦截 3 次，两侧胜率均未过门槛。历史席净分分别 +11、+7。平局多 72 场，净分合计 +16。首次分歧标签只反映整局关联，不能归因于单步动作，未晋级写回。

[禁开局夹具](guard-learning/duties/tests/test_preference.py)和[独立审计](guard-learning/duties/harness/preference_audit.py)通过。原开发 2048 局只读复核，新采训练 0 局，外测 1152 局，含唯一复验共 2304 局，主复各 14 份材料逐字节一致。五人哨站、90 秒追猎仍各待独立原生验收。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/preference-20261214-yxsPvmDn"`，运行 `bash "$r/verify.sh"` 只读核验。同名 ZIP SHA-256 为 `504940285560f7517d6fad90467d06c42748d8cb87da79583d3c80203832530d`。接续 `experiment/main` 实用 1440、预约 32、未用 96，合并排除 1568，摘要 `5577a1790faea5d138e3ca672a5f9bad8439573f307445cd2c3d972e99c88c24`。

**第 75 轮 · [第一代引导探索](guard-learning/duties/harness/guided.py)两项判据均未过。** 等预算自采后，引导 T 与随机 C 分别入选 256、82 场新胜局。独立外测 T 赢 176/384，C 赢 177/384，胜率差 −0.26 个百分点，整图 95% 区间 [−0.78, 0]。移动持平，搜寻少拦 1 次、净分低 2，唯一胜负变化在少环图 37 对移动在位。相对第 74 轮实验父版 P，T 有 4 对轨迹不同，384 个终局全同，胜率差区间 [0, 0]。两侧胜率都未严格提高，未见双侧代际进步，不判等效。没有联赛写回。

**73–75 复盘。** 73 的 G 相对 B 移动净增 14、搜寻净减 14，且 G 移动无逃脱。74 的胜局模仿 W 比同批全部回合模仿 U 多赢 86 局，仍比在位少赢 28 局。75 的引导增加了可用胜局，却没有带来外测胜率增益。主要缺口在于新数据能否让新图上的决策和终局稳定改善。结论限于本批自采和冻结对手，不推断持续成长。68、70、72 保持 STOP，可信联赛仍取 69。五人哨站和 90 秒追猎仍各待独立原生验收。

[禁开局夹具](guard-learning/duties/tests/test_guided.py)和[独立审计](guard-learning/duties/harness/guided_audit.py)通过。旧开发 2048 局只读复核，主批新开 2048+1152 局，含唯一复验共 6400 局，主复各 15 份材料逐字节一致。在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/guided-20261214-QiZPPEeJ"`，运行 `bash "$r/verify.sh"` 只读核验。同名 ZIP SHA-256 为 `dfed6c61b87844e0ad0ed7f56bee11df172656e3a14ca724bccb391cff863b0e`。接续 `experiment/main` 实用 1408、预约 32、未用 96，联合排除 1536，摘要 `4d1f752147fba6506fb1a157dc311ab6d2ae9c620c6048f072b2658bc17e95ae`。

**第 74 轮 · [胜局模仿对照](guard-learning/duties/harness/imitation.py)达到本批预设条件。** 在相同的移动 52、搜寻 55 个混合条件上，W 仅学胜局，U 学全部八局。独立新图 W 赢 164/384，U 赢 78/384，胜率差 +22.40 个百分点，95% 整图区间 [+16.15, +28.65]。移动多逃脱 61 次、净增 118 分，搜寻多拦截 25 次、净增 42 分，仅参评历史席分别多胜 13、4 次。W 比在位少胜 28 次、净分低 103。W/U 标签为 755/4678 拍，只支持本批筛选法，不推断单个动作或长期成长，不晋级。

[禁开局夹具](guard-learning/duties/tests/test_imitation.py)在封存前修正模式传递，核胜率与净分反向、样本权重及错误绑定。[独立审计](guard-learning/duties/harness/imitation_audit.py)通过，主批开发 2048、外测 1152，含唯一复验共 6400 局，两批逐文件一致。68、70、72 继续 STOP，可信联赛仍取 69。五人哨站和 90 秒追猎仍各待独立原生验收。

在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/imitation-20261214-bdnry0Ak"`，运行 `bash "$r/verify.sh"` 只读核验。同名 ZIP SHA-256 为 `a855c852debb7450598d814978311812ac3715ff94e2ffd21158782fd9e789fa`。接续 `experiment/main` 三表，实用 1344、预约 32、未用 96，合并 1472，摘要 `44992c86976c5810ea05c6c2be8576cdf4ea0c4ad1a0cdfe6034ca31f3058e80`。

**第 73 轮 · [冻结版本独立外测](guard-learning/duties/harness/frozen_transfer.py)未检出 G 相对 B 的额外迁移收益。** 1024 个配对位置合并净差 0，95% 整图区间 [−0.0625, 0.0625]，仅 1/4 种子为正。移动 G 少被截 58 次但逃脱从 44 降至 0，净增 14 分。搜寻 G 少拦 8 次，净减 14 分。642 对轨迹不同、237 对终局不同，不能判等效。G−Z 和 B−Z 均 +412/1024。结论只对本批冻结版本成立。

[禁开局夹具](guard-learning/duties/tests/test_frozen_transfer.py)覆盖旧签名冲突、首局错分和错索引。[独立核验](guard-learning/duties/harness/transfer_audit.py)从 2304 条旧训练记录重建全部 24 个身份后，以四份真实名册在外测前预检。零新训练，主批逻辑 3072、实跑 2304，含复验 6144 / 4608，主复逐文件一致。68、70、72 保留 STOP，可信联赛仍取 69，未验证训练复现或长期增长。五人哨站和 90 秒追猎仍各待原生验收。

在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/frozen-test-20261214-Ba4EGSpg"`，运行 `bash "$r/verify.sh"` 只读核验。同名 ZIP SHA-256 为 `95317d93c3820ebe170dfdca9112b8cc9d8f2d58079373f0125ed1c49c199457`。接续 `experiment/main` 排除三表，实用 1280、预约 32、未用 96，合计 1408，摘要 `dd666a5f459f2dc69fdd214b974cf08755b7115abd153f93d437dedea4d1abc9`。

**第 72 轮 · [共享反馈的单步更新](guard-learning/duties/harness/paired_update.py)在外测前 STOP。** 我在[审计模块](guard-learning/duties/harness/paired_audit.py)第 24、225 行重复定义 `verify`，二参数入口覆盖七参数逐局核验，第 68 行首次调用即中断。主批训练逻辑及实跑各 2304，外测、复验均 0。未进入真实名册预检或发布，未修补重跑。事后只读核 30062 个动作及八组更新，G 均不同于 B，也均未经训练对局直接评分。三组外测分差和区间均缺测，无法判断迁移收益。

**70–72 复盘。** 70 未验收，D、F 终版同内容掩盖辅助列错误。71 的非对称预检能拦截已知错列和距离反向。72 通过训练前样例并产生参数，但合成测试漏掉了独立进程读取首条训练记录的调用冲突。当前缺口是开局前对实际审计入口的端到端覆盖。68、70 仍为 STOP，可信状态仍取 69 收据 `84380f2a…`、current `73ae8634…`。五人哨站与 90 秒追猎仍待各自原生验收。

在 `research/guard-learning/duties` 设 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/paired-update-20261214-I9c9eOXP"`，仅用 `bash "$r/verify-stop.sh"` 核对停止现场。ZIP SHA-256 `5cc17b12d90bcdf39d8d10cf7849fd9142c917e30eb67704f69fc3add1e5b292`。32 张新图均未开局，`accounting` 三表实用 1248、预约 32、未用 96，合并 1376，摘要 `04aca4e31c830641a15615d5870984a9bf72c77ba0aef5b775dbca0d2a5aba4c`。

**第 71 轮 · [开局前检查](guard-learning/duties/harness/report_preflight.py)与[具名汇总](guard-learning/duties/harness/named_report.py)通过。** 训练、开局、构图、晋级均为零。用独立名册绑定本方、来源与执行内容，在业务回调前检查实际报告对象，回调内沿用同一对象核对原始记录。[非对称样例](guard-learning/duties/tests/test_named_report.py)中 8 个正例各放行一次，含六种正确列序与共享记录。13 个负例均零回调，调用两处原函数准确拦下四个远近字段和两项错列。有限样例不能替代真实材料审计。

**事后核算，68、70 永久保留 STOP。** 两轮主复分别一致。68 的 Q2、QV 近 / 远应为 28 / 123、64 / 20，六组分差与区间未变。70 的 D−F 共用全部 256 对仍为 0，D−Z 和 F−Z 均为 +175/256，原报告方向相反。可信联赛仍取 69 收据 `84380f2a…`、current `73ae8634…`，仅沿用 70 的排除三表，实用 1248（含新增 160）、预约 32、未用 64，合计 1344，摘要 `9a788238d5c594529ad1eaf7019a24f1419acabc6a2f61e49b90d9a71dd92a0c`。五人哨站、90 秒追猎仍各待独立原生验收。

在 `research/guard-learning/duties` 执行 `r="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/preflight-20261214-F6q7dqEw"` 后用 `bash "$r/verify.sh"` 只读核验，`PYTHONPATH=. python3 -B "$r/example.py"` 查看最小接入。同名 ZIP 的 SHA-256 为 `30dbb39fb9dfe2b98cf29d79473595e63513677d049317e9f4dd0dd76ace5345`。

**第 70 轮 · [跟随晋级对手与固定零版对照](guard-learning/duties/harness/following.py)在[独立审计](guard-learning/duties/harness/follow_audit.py)时 STOP。** 我在汇总中错配了 D−Z、F−Z 的列，原始终测顺序为 Z、D、F，辅助比较应取 (0,1)、(0,2) 后列减前列。主复材料逐字节一致，整轮未验收，不接收实验指针。只读核查发现第 2–4 步全部 27 个训练总分随对手变化，但两臂都选 7、1、6、3，最后权重相同。终测 256 对逐局同记录，D−F 均差 0，区间 [0,0]，未观察到额外收益，不判等效。第 69 轮可信状态不变，五人哨站和 90 秒追猎仍须独立原生验收。

主批逻辑 6144、实跑 3632，含唯一复验逻辑 12288、实跑 7264，未重试。[7 项隔离测试](guard-learning/duties/tests/test_following.py)通过。库外 `r70="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/following-20261214-nBIRRU9U"`，同名 ZIP 的 SHA-256 为 `0015719dfae928dbc9af478e48e5936b122471bccf9d17882a5e8550e958392d`。从 duties 执行 `bash "$r70/verify-stop.sh"` 只读复现停止，差异清单见 `stop.json`。保留 `experiment/main/retired.json` 实用增量 160、累计 1248 张，摘要 `7bf33c06b785e3d1a4703f8e0ffc3c673b72c18b9c91988c0295cd7afaa4d869`。预约 32 和未用 64 另列，联合排除 1344 张，摘要 `9a788238d5c594529ad1eaf7019a24f1419acabc6a2f61e49b90d9a71dd92a0c`。

**第 69 轮 · [隔离续接](guard-learning/duties/harness/verified_step.py)和[发布前审计](guard-learning/duties/harness/step_audit.py)通过，移动候选被拒。** 复现第 68 轮原断言失败和四处互换，保留消耗、隔离结果。第 65 轮步骤 2 与第 66 轮停止后的 current 一致。新隔离线从该状态自动训练，主复各 576 训练、384 留出，合计 1920 局。两批独立核验后材料逐字节一致，原子提交步骤 3 一次，异进程重入零训练、零开局、零重复提交。[8 项测试](guard-learning/duties/tests/test_verified_step.py)通过，晋级仅合成覆盖。第 7 项候选留出比在位多逃 8 次、少被截 2 次，净增 10 分集中于 3 张多环图。均差 +0.05208，95% 区间 [0, 0.11458]，仅下界未严格为正，双方指针不变。

**67–69 复盘。** 第 67 轮多看一拍比单拍多 88 分，对在位仍少 74 分。第 68 轮价值模型相对 Q2 多 37 分、对在位多 21 分，但审计停止，未正式验收。第 69 轮验证了停止后能保留地图消耗并从可信状态接续，没有验证持续实力增长。五人哨站、90 秒追猎仍须独立原生验收。

库外 `r69="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/verified-step-20261214-EAhZnJdE"`，同名 ZIP 的 SHA-256 为 `6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c`。从 duties 执行 `bash "$r69/verify.sh"` 禁用开局复核。`experiment/commit/receipt.json` 摘要 `84380f2aea9749961396a0679a45d2609910cf4e71a1cd836071f3bbbc5f4882`。`experiment/commit/main/retired.json` 实用新增 32、累计 1088，摘要 `e545a01c51d2fce2a04b2bcd8fc04eabe5fbd5482b08be9eb47b35476232afe1`。预约 32 和未用 64 另列，合计排除 1184 张。

**第 68 轮 · [两拍规划的后续价值](guard-learning/duties/harness/leaf_value.py)在独立核验时停止，规划局部结束。** 首次分歧距离诊断把 Q2、QV 相对 A 的更远和更近标反，原 `audit.py` 第 210 行报错。封印和原报告保留，不采纳正式通过结论。只读核算确认 256 局 Q2 训练中 244 局有 1040 个样本。外测 384 条件下 QV−Q2、QV−QK 均为 +0.09635 [0.03906, 0.15885]，QV−A 为 +0.05469 [0.00260, 0.10938]。相对 Q2 少逃脱 36 次、只多拦截 1 次。数值达到预设门槛，未晋级、未写回。五人哨站和 90 秒追猎仍须独立原生验收。

主批实跑 1792，含唯一复验 3584，确定性产物逐字节一致。库外 `r68="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/leaf-value-20261214-5aKPQ5iW"`，同名 ZIP 的 SHA-256 为 `e93fcdb18e4b4424570c073ebcd9073f8a705ce5e5d6811362b7fbd54725ca41`。从 duties 执行 `bash "$r68/verify-stop.sh"` 复现停止并核对其余算术，距离以 `stop.json` 为准。`experiment/main/retired.json` 实用新增 64、累计 1056，摘要 `1483a2a5073f726e245de031e35ffdbaba859ef7617eaa5b5133b33c268bb24a`。预约 32 和未用 64 另列，后续合计排除 1152 张。

**第 67 轮 · [预测移动与两拍规划](guard-learning/duties/harness/lookahead.py)在同一模型下多看一拍有收益，未达到挑战在位门槛。** 仅用第 66 轮 256 条 P 开发局的 991 个可见拍拟合。32 张新图共 384 个配对条件，搜寻方 A / Q1 / Q2 净分为 +34 / −128 / −40。Q2−A 均差 −0.1927，整图配对 95% 区间 [−0.2995, −0.0938]，少拦 15 次，四项门槛全未过。Q2−Q1 为 +0.2292 [0.1380, 0.3203]，18 次逃脱转拦截、52 次转平，对 P、固定、前任分别多 31、22、35 分。未晋级，未改在位或默认值。五人哨站和 90 秒追猎仍须独立原生验收。

主批复用 256、新开 1152，含唯一复验新开 2304，确定性文件逐字节一致。[7 项合成测试](guard-learning/duties/tests/test_lookahead.py)通过。库外 `r67="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/lookahead-20261214-v8BLgwFK"`，同名 ZIP 的 SHA-256 为 `6620bf6817a2941cf05aff3da8f1f0e7cefbcd85d576d3f44d23eab7a893d258`。从 duties 执行 `bash "$r67/verify.sh"` 只读核验。`experiment/main/retired.json` 新增 32、累计 992 张实用图，摘要 `6c7928e93d92bc54ef3dcc1d7edc3c85a29e1ac026fa63e236b51f49e72a9631`。旧预约 32 张、未用 64 张仍单列，后续合计排除 1088 张。

**第 66 轮 · [首次行动分歧选版](guard-learning/duties/harness/crossover.py)完成跨轮复载，未产生合格提名，按协议停止。** 256 对新开发局中，在位 P 逃脱/被截/平为 172/52/32，净分 120。被拒版 R 为 165/75/16，净分 90。76 对分歧，R 得分更高 9 对、更低 33 对、持平 34 对。事后逐局选优上界 131。24 个二分规则无一满足全部约束，未约束最高也仅 118。未开组合执行、晋级和外测，未评定组合实力。隔离指针和原被拒身份不变，本局部结束。

**64–66 复盘。** 第 64 轮学得的风险预测在同系数下优于均匀估计，净差 +0.33887。第 65 轮零起点挑战真实在位被拒，独立四席净差 −0.16797。第 66 轮能复用被拒者完整模型和原裁决链。首要缺口是从可见信息识别何时切换能改善终局。9 个有利样本仅覆盖 5 张图，出现的 3 种特征组合也都有不利样本。不能推断所有组合无效或长期成长。五人哨站、90 秒追猎仍待分别原生验收。

主批 512 局，含唯一复验 1024 局，确定性文件逐字节一致。[6 项合成测试](guard-learning/duties/tests/test_crossover.py)通过。库外 `r66="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/fork-20261214-qT4ncWOk"`，同名 ZIP 的 SHA-256 为 `3c9c3a0ee4240dcaf3d08c0d0ef3e349b855105db597e6397d27d6c74a87f03c`。从 duties 执行 `bash "$r66/verify.sh"` 只读核验。`experiment/main/retired.json` 新增实用 32 张、累计 960 张，摘要 `47ba8a664acec82f3f47ad61b1f1f2a50e1864bdd6486280f2c464125f2bb46c`。另有旧预约 32 张，合计排除 992 张。两批未开局的 64 张在 `unused.json` 单列。

**第 65 轮 · [隔离联赛接续](guard-learning/duties/harness/relay.py)流程通过，两步均拒绝，未超越原移动在位。** 单种子 65001 从零完成 G/W，544 条轨迹提供 688 个可见拍，开发自动选系数 2。移动挑战者 `b864fd1b…` 对 `de4238d0…` 多逃脱 9、也多被截 22，净分差 −0.06771，95% 区间 [−0.20833, +0.07292]，区间、两族和历史席未过。独立进程从第一步提交复载保留的在位，搜寻训练在位席 288 局全部相符。搜寻候选净差 +0.02083，区间 [0, +0.05208]，仅下界未过，提交后硬停。另用独立四席 256 对，移动净差 −0.16797，区间 [−0.33203, −0.01563]，逃脱 131→118、被截 65→95。晋级接棒仅有合成测试。主线和默认值未改，五人哨站与 90 秒追猎仍待独立原生验收。

主批逻辑 2688、实跑 2656，含唯一复验逻辑 5376、实跑 5312，决策与轨迹逐字节一致。[5 项隔离测试](guard-learning/duties/tests/test_relay.py)通过。库外 `r65="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/handoff-20261214-C2ZXnKOx"`，同名 ZIP 的 SHA-256 为 `c5ad9bfe6c1067dad05a20e1aee9a98ba9a1d409fa8aaa8d7c494e13c377e21e`。从 duties 执行 `bash "$r65/verify.sh"` 只读核验。接续用含终测的 `experiment/main/retired.json`，新增 96、实用累计 928 张，摘要 `35080f359d556aabe745b002ae3f2dd06242ab3c159de00cce2f57fce4f7418b`，另有旧预约 32 张，合计排除 960 张。

**第 64 轮 · [同系数跨对手检验](guard-learning/duties/harness/coefficient.py)通过四项预定门槛，本局部结束。** 冻结第 63 轮 W 和预测器，在四名未参与该轮训练、开发和外测的已知历史对手上，L−U 移动净分均差 +0.33887，按族整图配对 95% 区间 [+0.20850, +0.49316]。系数 2、4 各 +0.38672、+0.29102，少环、多环各 +0.14453、+0.53320。合并逃脱 601→876，被截 1434→1015，平 13→157，各 2048 局。18 张图有增益、14 张持平，多环贡献 546/694。效应差 d4−d2 区间跨零，L 合计仍净负 139 分。不能拆解上轮收益来源或推断普遍强度、长期成长和可靠晋级。主线、默认值和两项独立原生验收不变。

零训练、零开发，主批 4096 局，含唯一复验 8192 局，逐字节一致。[6 项合成测试](guard-learning/duties/tests/test_coefficient.py)通过。库外 `r64="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/coefficient-20261214-OV0qUng5"`，同名 ZIP 的 SHA-256 为 `5694cfd06aa9ab2530de81ab7330b6c40e14cda75b2a73414e24bc97f0108219`。从 duties 执行 `bash "$r64/verify.sh"` 只读核验。新增 32 图，`experiment/main/retired.json` 实用累计 832 张，摘要 `580fc28f624d8dd5a1a1ca6264ecb88d37234f62b3641da724ffbadfafe2d76a`，旧预约 `reserved.json` 另 32 张，构图排除 864 张。

**第 63 轮 · [学习对手下一步](guard-learning/duties/harness/motion.py)通过本批四项行动收益判据。** 仅用原 G/W 训练日志去重后的 2176 条来源、2951 个可见拍，按种子各拟合一次。四颗种子开发均选学习组 L 的 λ=2、均匀组 U 的 λ=4。新图每组 768 局，L−U 移动净分均差 +0.30469，按族整图配对 95% 区间 [+0.17318, +0.45052]，少环、多环各 +0.08594、+0.52344。逃脱/被截/平为 W 287/481/0、U 323/441/4、L 419/303/46。出口同拍被截分别 128、116、40 次。W 的 845 个可见拍上，L/U 对数损失 0.178/1.439。L 对 U 改道 332 对，138 对计分改变。未晋级，主线与默认值不变。

**61–63 复盘。** 第 61 轮新第三席净增区分 43/768，第 62 轮分差预测误差未见改善，模拟晋级变化 0/12。第 63 轮按各组开发选系数后，局部预测转化为本批行动收益。首要缺口是面对不同对手和图结构的稳定性。多环贡献 201/234 净增分，在位与历史对 W 的 256 对轨迹完全相同，L 对这两席仍分别净负 61、21 分。不能推断排名可靠、长期成长或实服强度。五人哨站、90 秒追猎仍待各自独立原生验收。

主批开发逻辑 2048、实跑 1792，外测 2304，含唯一复验共新开 8192 局，两批逐字节一致。[7 项合成测试](guard-learning/duties/tests/test_motion.py)通过。库外 `r63="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/motion-20261214-a3TUCvDO"`，同名 ZIP 的 SHA-256 为 `fa7a5c1b333e3068b4e24409b06d8071f3eb8dcb6976e8fff1207955a873ce7e`。从 duties 执行 `bash "$r63/verify.sh"` 只读核验。新增 32 图，`experiment/main/retired.json` 实用累计 800 张，摘要 `50bd00ec2f95f0971b4f04b62267f6a30502e3c2ab1bb6332da04e11681c260e`，旧预约 `reserved.json` 另 32 张，构图排除 832 张。

**第 62 轮 · [跨对手分差预测](guard-learning/duties/harness/margin.py)未通过改善判据，保留原评估配置，选席局部结束。** 第 61 轮新增区分成立。ABH、ABC 预测其余四席的均方误差分别为 0.004405、0.004472，Δ = −0.00006669，两批独立按族整图抽样 95% 区间 [−0.02239, +0.02374]。两族 Δ 分别为 −0.02948、−0.01582，两套预测各有 11/12 组分族偏差相互抵消。两套符号全同，对实测均为 10 组相符、1 组相反、1 组实测平。旧日志模拟晋级变化 0/12，均仅 59003 的 W−F 通过。不能判等效、推断排名正确、晋级可靠或实际成长。原选席、主线、默认值与两项原生验收不变。

零训练。主批复用历史 3072 条，新开 3072 局，含唯一复验新开 6144 局，两批逐字节一致。[5 项合成测试](guard-learning/duties/tests/test_margin.py)通过。库外 `r62="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/margin-20261214-48GnDbW8"`，同名 ZIP 的 SHA-256 为 `a7f52efc3928c53028c84a0601fd1c99ffb4816c699334ff7626fd30a212e610`。从 duties 执行 `bash "$r62/verify.sh"` 只读核验。新增 32 图，`experiment/main/retired.json` 实际累计 768 张，摘要 `773d23a7a99fdf8d30a7c25e6802a2adae5c869ce5e9ecf474e6304ed1d63be9`。旧预约 32 张另存 `reserved.json`，构图排除 800 张。

**第 61 轮 · [开发局自动选第三席](guard-learning/duties/harness/discrimination.py)通过本批增量区分判据。** 开发 192 对中 A、B 均未分开 122 对。历史被拒版 `b3537c9b` 在两个开局分开 3 对，超过原 H 的 0 对，自动选为 C。新图与独立移动阵容共 768 对，其中 302 对两基准均未分开。C 独有 44、H 独有 1、共有 1，净增 43/768 = 5.60 个百分点，按族整图配对 95% 区间 [+0.91, +11.72] 个百分点，两族各增 19、24 对。C 搜寻均分 +0.349 低于 H 的 +0.486，通过底线 −0.040。C 独有覆盖 9 张图，其中 32 对来自两张图。仅支持本批增加结果区分，不能推断正确排名、训练收益或实服强度。原被拒身份、主线、默认值及两项原生验收不变。

零训练。主批开发 1024、外测 3072，含唯一复验 8192 局，两批逐字节一致。[7 项合成测试](guard-learning/duties/tests/test_discrimination.py)通过。库外 `r61="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/discrimination-20261214-wXjuXlnf"`，同名 ZIP 的 SHA-256 为 `cd4cdfe9018ec9863d6affd8160acd671a4cd21beb13d076665787932f6baae0`。从 duties 执行 `bash "$r61/verify.sh"` 只读核验。新增 32 图，`experiment/main/retired.json` 实际累计 736 张，摘要 `d2133e8bd808b1690355ef44a75b4d1882902c614f6b14faa98d4acbab190c8a`。另有 `reserved.json` 旧预约 32 张，构图合计排除 768 张。

**第 60 轮 · [训练奖励消融](guard-learning/duties/harness/reward.py)通过本批三项条件。** 仅取消训练中的被截扣分，W 相对原 G 的贪心终测多逃脱 281/768，四颗种子均提高，逃脱率差 +36.59 个百分点，分族整图配对 95% 区间 [+25.00, +49.48] 个百分点。W 也多被截 161 次，原净分均差 +0.15625 [−0.08333, +0.43099]，仅点估计达标。G 未出现出口相邻决策，W 有 380 次且全部选出口，其中 99 次同拍被截。不能单独归因于距离系数。

**第 58 至 60 轮复盘。** 升级对手在三次固定选优中只改变一次选择，未检出迁移收益。原净分梯度训练 G 对九项搜索 F 未显示优势。此次改训练奖励恢复了逃脱，原 G 仅改用随机执行多逃脱 5 次，净分反少 124。W 对 scan/1 净分多 241，对在位和历史对手分别少 62、59。当前首要缺口是面对强对手时兼顾任务完成和被截风险。结果限于本配置，REINFORCE 局部到此结束。主线和默认值不变，五人哨站与 90 秒追猎仍待独立原生验收。

主批逻辑 5376，实跑 W 训练 1024、终测 3072，含唯一复验逻辑 10752、新开 8192，两批逐字节一致。[5 项合成测试](guard-learning/duties/tests/test_reward.py)通过。库外 `r60="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/reward-20261214-wZO1zDTl"`，同名 ZIP 的 SHA-256 为 `aac582cdab451537c54798ffc4b72d47aa9618de4761b8d236c7e6b8dc9a98bb`。从 duties 执行 `bash "$r60/verify.sh"` 只读核验。新用 32 图，`experiment/main/retired.json` 累计实际 704 张，摘要 `aaa6ce6b4e44ad9d6bbe2a0d92012e5706d3599b783e63e0d19baa878714bfde`。另计 `reserved.json` 的 32 张旧预约，构图排除 736 张。

**第 59 轮 · [移动方 REINFORCE 与九项一次选优](guard-learning/duties/harness/reinforce.py)未检出直接更新的额外迁移收益。** 同七维特征、零起点和等逻辑预算，G 每批按终局更新，九次后只取终版。F 各项用不同批次流与 G 配对，区别于第 56 轮同流筛选。新图贪心终测，四颗种子 G−F 净分总差 −25、−50、−22、−48，合并 −145/768，按族整图配对 95% 区间 [−0.40625, +0.00521]。G 逃脱/被截/平 0/427/341，F 为 214/496/58。G 少被截 69 次，零逃脱，五项门槛只通过净分高于零版。零版逃脱 9/192，归档在位 102/192。结论限于本配置和四颗种子，不能判等效、外推到所有搜索方法或将随机训练分数视为终版成绩。主线、默认值及两项原生验收不变。

主批逻辑 4224，首批同流复用 128 局，实跑训练 2176、测试 1920。含唯一复验逻辑 8448、实跑 8192，两批逐字节一致。[7 项合成测试](guard-learning/duties/tests/test_reinforce.py)通过。库外 `r59="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/reinforce-20261214-8G6RiWID"`，同名 ZIP 的 SHA-256 为 `e128211991868e0fd90ebbf033963fa7bbee805a405aca5f1ab9ac4e6c798545`。从 duties 执行 `bash "$r59/verify.sh"` 只读核验。新用 32 图，接续 `experiment/main/retired.json` 累计 672 张，摘要 `b4211d392415dd53b2edbb1c8656b1f496bbf6a191b4c17f10fa1ab7dbe49904`。旧预约 32 张另存 `reserved.json`，构图合计排除 704 张。

**第 58 轮 · [训练对手替换](guard-learning/duties/harness/seat_swap.py)只改变了三次选优中的一次，未检出额外迁移收益。** 独立比较第 57 轮原训练 A 与仅把对方在位换成真实零权重父版的 B。27 项中 26 项训练总分改变。第 2 步均选 1，第 3 步均保留，第 4 步 A 选原被拒提名 7、B 保留。该步外测 128 对中 60 对轨迹分叉，4 张图上 11 对终局改变，A 比 B 少拦 7 次、少放走 4 次。两侧等权净分差 −3/512，按族整图配对 95% 区间 [−0.02734, +0.01172]。移动同版，搜寻净分和胜率均下降。只反映三组固定候选和已知外部对手，不能判等效或外推到另一条联赛路径、相互促进及长期增长。本局部结束，原裁决、主线、默认值和两项原生验收不变。

主批逻辑 2496 局，新开训练 432、外测 384，含唯一复验逻辑 4992、新开 1632，两批逐字节一致。[6 项合成测试](guard-learning/duties/tests/test_seat_swap.py)通过。库外 `r58="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/seat-swap-20261214-Z35wlCz2"`，同名 ZIP 的 SHA-256 为 `a17ec573e1ba54189694239b292ffa47f5d79ac206d49ead53aba42ef965375c`。从 duties 执行 `bash "$r58/verify.sh"` 只读核验。新用 32 图，接续 `experiment/main/retired.json` 累计 640 张，摘要 `5f1859e676eaa24badc1a41f303bf878009ffca2b845acbeb915864587c23539`。第 57 轮未用的 32 张另列，构图已排除。

**第 57 轮 · [双侧零权重交替实验](guard-learning/duties/harness/bilateral.py)完成四步自动接续，双方各晋级一次，未通过双侧进步判据。** 隔离线依次晋级移动版 `3dccfca4`、晋级搜寻版 `f9e87982`、训练同分保留、留出拒绝。两名接任者都实际参加后续训练。独立终测每侧 128 对，移动比零版多逃脱 26 次，净分均差 +0.2500，分族整图配对 95% 区间 [0, 0.52344]，下界恰为零。搜寻多拦截 48 次，均差 +0.63281，区间 [0.40625, 0.83594]，仅这侧通过。

**第 55 至 57 轮复盘。** 在既有人工特征和固定种子下，真实反馈优于乱序反馈。等预算下未检出围绕首批赢家提案的额外收益，不能判等效。本轮验证自动交棒与实际换代，尚不能归因于相互促进或推断长期增长。移动在两族的净分总差为 +2、+30，搜寻为 +82、−1，终版对外部对手的总净分均仍为负。首要缺口是跨图族面对独立强对手时的稳定任务表现。主线与默认值不变，五人哨站、90 秒追猎仍待各自原生验收。

主批 1152 训练、1152 晋级留出、512 终测，实跑 2816 局，含唯一复验 5632 局，两批 53 个文件逐字节一致。[6 项合成测试](guard-learning/duties/tests/test_bilateral.py)通过。库外 `r57="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/bilateral-20261214-HvO0dgWV"`，同名 ZIP 的 SHA-256 为 `6f698dc0161d7fe80c7fb55b410f269d465f327a56d4509819a64658efe43a85`。从 duties 执行 `bash "$r57/verify.sh"` 只读核验。第 3 批 32 图未用，新增 128 图。接续须用含终测的 `experiment/main/final/retired.json`，累计 608 张，摘要 `2d9172d3565c6854f45c3d605cd0bf54fd559fb12002f7f285ccbb166243b529`。

**第 56 轮 · [第二批提案中心对照](guard-learning/duties/harness/recenter.py)不支持据此改变训练方式，本局部到此结束。** 同等真实评分和九项预算下，围绕首批赢家 W 的 T 相对围绕零点的 F，新图净分差 −10/768，均差 −0.01302。固定四颗种子，分族整图配对 95% 区间 [−0.11589, +0.08594]，分种子总差 0、+66、−47、−29。T 少被截 42 次，也少逃脱 52 次，逃脱率 13.28% 对 20.05%。三项门槛均未过。相对 W，T 改选 4 颗、F 改选 2 颗，训练净分总差分别 +21、+25，新图 +86、+96。不能判等效或推断长期成长。主线、默认值与两项原生验收不变。

T 仅复载。主批逻辑 4608 局，新增训练 512、测试 1920，含唯一复验新增 4864 局，两批逐字节相同。[4 项合成测试](guard-learning/duties/tests/test_recenter.py)通过。库外 `r56="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/recenter-20261214-rG48YPD4"`，同名 ZIP 的 SHA-256 为 `18416a96e697cec330c1dae3d307157b01ae84c267c6b79796a584fa8f579940`。从 duties 执行 `bash "$r56/verify.sh"` 只读核验。按包内 README 核对 `experiment/main/retired.json` 后接续，新增 32 图，累计 480 张，摘要 `1b58270cce46ab98e6b3a4d81e16a76ba6b2d85d3d6110f1c73073da483f3775`。

**第 55 轮 · [零权重真实与乱序反馈对照](guard-learning/duties/harness/feedback.py)通过本批迁移判据。** 相同七维人工特征下，四颗固定种子真实组 T 相对乱序组 P 的新图净分总差依次 +48、+61、+64、+16。合并均差 +0.24609，分族整图配对 95% 区间 [0.15234, 0.34766]，条件于这四颗种子。T 比零权重高 0.34635 净分。逃脱率 T 11.98%、P 1.30%、零权重 1.56%、在位 55.21%。T 的 92 次逃脱中 62 次来自同一颗种子，另一颗仅靠少被截得分。证据限于本批预算和特征，未证明白板学习、长期成长或达到在位水平。主线、默认值及两项原生验收不变。

主批逻辑训练/测试 2304/1920，精确复用后实跑 1536/1920，含唯一复验实跑 6912 局，两批逐字节一致。[5 项测试](guard-learning/duties/tests/test_feedback.py)通过。库外 `r55="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/feedback-20261214-bvbwffv4"`，同名 ZIP 的 SHA-256 为 `c8727e9686c647827228d5921ac8b1055dcdaa327ccf704f88f8b8daef62ce58`。从 duties 执行 `bash "$r55/verify.sh"` 只读核验。后续按包内 README 核对 `experiment/main/retired.json` 后接续，新增 32 图，累计 448 张，摘要 `8dcdcbb715bfbff8723fe35b877d01f00c9c02671b27b4a1b2b2e6f6e4ad33b5`。

**第 54 轮 · 逐图留一回顾诊断会要求保留原策略，单步改道方向到此结束。** 每折排除一整张 B 训练图。原采样 487 条中 20 条超过折内阈值，覆盖 15 图，预测均差 +0.294、实得 −0.050。实际首次触发 25/64，14 条复用旧分支、11 条补跑，39 条未触发。逃脱/被截/平仍为 39/13/12，总净分差 0，两族分别 +2、−2。两项对照仅重合 14 条，不能归因于时机。原两组高分特征中，一组去掉图 21 后跌破阈值，另一组 32 折均过。

**第 52 至 54 轮复盘。** 第 52 轮换训练图只改变移动方选择，双方等权新图净分差 +0.00260、区间跨零，不支持改默认分布，无法分离图数与拓扑效应。第 53 轮单步学习版在新图少逃脱 9 次，净分差 −0.09375，未证实迁移。第 54 轮训练侧能看出收益高估，诊断为事后提出，重叠折不能当作独立泛化或事前预警证据。主线、在位和 416 张排除清单不变。五人哨站和 90 秒追猎仍须独立原生验收。

本轮主批新增 11 局，含唯一复验共 22 局，两批逐字节一致。一次性脚本、5 项测试与证据均在库外 `r54="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/crossfit-20261214-dd0ifXLn"`，同名 ZIP 的 SHA-256 为 `05266ea98c84884d1bff3bfa020f26e174d169d8ba04e21e08e15f980d80a9c7`。从 duties 执行 `bash "$r54/verify.sh"` 只读核验，不拟合、不开局。

**第 53 轮 · [单步改道的配对终局反馈](guard-learning/duties/harness/deviation.py)未通过新图迁移判据。** 复用第 52 轮 B 的 64 条基线，487 个分支中正/负/零为 20/159/308，正反馈只覆盖 10 个条件、9 张图。五维分组均值表有两组超过阈值，测试分别少 11 和 7 净分。学习版触发 70/192，11 对改善、20 对变差、39 对终局相同，未触发 122 对逐拍一致。逃脱/被截/平为在位 127/41/24、#7 130/42/20、学习版 118/50/24。相对在位净分均差 −0.09375，分族整图配对 95% 区间 [−0.26563, +0.05729]。两族均差、历史对手及逃脱率也未过。无优于 #7 或总体退化的充分证据。主联赛、在位、默认值与两项原生验收不变。

主批计费 1127 局（含复用 64，新增 1063），含唯一复验计费 2254，新增 2126。两批逐字节相同，[6 项测试](guard-learning/duties/tests/test_deviation.py)通过。库外 `r53="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/deviation-20261214-MtF7mfmy"`，同名 ZIP 的 SHA-256 为 `b9a32dad24aef82ff38bfff8d1ae38ac514ef03e86f976064a426088d30fc031`。从 duties 执行 `bash "$r53/verify.sh"` 只读核验。仅新增测试 32 张，后续按包内 README 核对 `experiment/main/retired.json` 后接续，累计 416 张，摘要 `1aeb12f285fcea1434bb728aebf6edf1be0da11bb5acb82967d823abf1ba9f72`。

**第 52 轮 · [训练地图分布配对实验](guard-learning/duties/harness/distribution.py)未达到更改默认分布的推荐门槛。** 原两图 A 两侧均保留在位，合成图 B 仅移动侧选 #7（`e978c9f9…`）。它在 B 训练净分多 10/64，在 A 同分。新图上移动胜/负/平由 123/46/23 变为 125/47/20，净分提高的图 2 张、下降 5 张，对在位/固定/历史搜寻方净分总差 +2/−4/+3。搜寻两臂均为 79/76/37。两侧等权 B−A 净分均差 +0.00260，分族整图配对 95% 区间 [−0.03646, +0.05729]，仅下界未过。不能据此推断分布等效或分离图数与拓扑影响。主联赛、默认值及两项原生验收不变。

主批训练 2304 局，测试 1152 个逻辑位置复用为 512 局，含唯一复验共 5632 局，两批逐字节相同。[5 项测试](guard-learning/duties/tests/test_distribution.py)通过。库外 `r52="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/distribution-20261214-r63GcHym"`，同名 ZIP 的 SHA-256 为 `d7091cefaef8bd4983b18e4b7a3b54974b96fc87981b0eed81e50e235cbd5b83`。从 duties 执行 `bash "$r52/verify.sh"` 只读核验。后续按包内 README 用 `distribution.reserve(plan, prior, True)` 核对 `experiment/main/retired.json` 后接续，含新增训练和测试各 32 张，累计 384 张，摘要 `6ba4a78cb79814a473a59723441b1794b5ffdefa15a72c1b69beb7e71096f41f`。

**第 51 轮 · [固定条件可达性诊断](guard-learning/duties/harness/reachability.py)完成，补拦方向到此结束。** 旧记录 37 次拦截均检出。91 个漏拦条件在 17 版记录的 13,032 拍中均无当拍补拦。按真实分支历史和原移动方私有流各搜索一次，共 159,437 条合法边，19 可达、72 完整穷尽不可达、0 未知。原逃脱 6/40 可达，原平局 13/51 可达。含原拦截，逐条件存在解 56/128，不能当作局部视野下共同策略的胜率。无新增训练、策略对局或留出，联赛和 320 张退役清单未动。

**第 49 至 51 轮复盘。** 三代同场，移动现任相对初代多逃脱 10 次、少被截 23 次，对直接前任只多逃脱 3 次，未复现晋级时的改善。仅换在位与历史搜寻方，192 对中 36 对轨迹分叉、2 对终局分数改变，历史方补 1 丢 1。第 50 轮 16 个尝试均无补拦。第 51 轮发现对初代尚有 18/42 条潜在增量，对现任仅 1/49 条，逐条件上限分别为 40/64 和 16/64。若要增加对现任有效的训练反馈，证据支持优先改变环境或任务分布。已有学习方法未找到的解主要集中于初代。未验证长期增长，两项原生验收独立保留。

库外 `r51="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/reachability-20261214-fZTuPzfG"`，同名 ZIP 的 SHA-256 为 `c215fb4a474c19864cd0057b24069174e92a6a88fc9bf6032727dc8f1026486f`。从 duties 执行 `bash "$r51/verify.sh"` 禁用求解器只读核证。包内 README 列出分层、条件 114 的完整改道路径和条件 074 的 10 边穷尽证明。[5 项小图测试](guard-learning/duties/tests/test_reachability.py)通过。

**第 50 轮 · [搜寻方补拦陪练](guard-learning/duties/harness/sparring.py)无合格提名，未开留出。** 现任在 128 个训练条件中拦截/逃脱/平为 37/40/51。16 个尝试中 8 个守住净分底线，全部补拦 0 次。原 91 个未拦条件中 86 个曾改变轨迹，43 个曾从平局变成逃脱，40 个原逃脱始终逃脱。第 16 次与现任净分同为 −3，只有 1 局轨迹不同，终局全同。无冻结候选，无法比较与原历史对手的留出补拦差。联赛在位和第四步提交不变。

主批训练 2,176 局，含一次完全相同复验共 4,352 局。[5 项测试](guard-learning/duties/tests/test_sparring.py)通过。预定 32 张新图未开局，退役增量为空，沿用第 49 轮累计 320 张排除集。库外 `r50="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/sparring-20261214-xx9UAceO"`，同名 ZIP 的 SHA-256 为 `12c019a6940f00107ccb497ffd09cf65d2240dbfbd33af6f0758741b47d53127`。从 duties 执行 `bash "$r50/verify.sh"` 只读核验。

**第 49 轮 · [三代同场交叉评估](guard-learning/duties/harness/cross_generation.py)未复现现任对直接前任的逃脱率改善。** 主组三对手 192 对，前任 → 现任逃脱/被截/平 128/12/52 → 131/11/50。逃脱率差 +1.5625 个百分点，95% 区间 [−4.1667, +7.2917]。总净分 +4，但两族逃脱分别 −3、+6 次。新增 8 次逃脱全部由平局转来，集中在 3 张图，另 2 张图失去 5 次。第四步被拒搜寻方只作对照，现任多逃脱 5 次，方向未反转。

对初代的诊断显示现任多逃脱 10 次、少被截 23 次，净分均差 +0.171875，95% 区间 [+0.067708, +0.281250]。不据此推断长期成长。零训练，主批 768 局，含一次相同复验 1,536 局。[4 项测试](guard-learning/duties/tests/test_cross_generation.py)通过。第 48 轮第四步仍为联赛接续点，未开第五步、改判或回退。

库外 `r49="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/cross-20261214-s3Ep2cFd"`，同名 ZIP 的 SHA-256 为 `cd7deda2aee2eb03bd49de9187fb477f04fed16c9ff21d7b0d238a181b539fe1`。从 duties 执行 `bash "$r49/verify.sh"` 只读复核。**下一批构图前须并入本轮 32 张退役增量。** 按包内 README 用 `cross_generation.exclusions` 核验原 288 张与 `delta.json`、`retired.json`，以累计 320 张为排除集，开局前用 `league.extend` 校验新批次。旧联赛内清单仅含 288 张。

**第 48 轮 · [可恢复联赛](guard-learning/duties/harness/league.py)完成两周期，第三步移动方实际晋级。** [首次导入与运行](guard-learning/duties/harness/league_run.py)从第 47 轮双指针开始。四步依次保留、保留、晋级、保留。第三步训练净分 +19 → +22，留出逃脱/被截/平 100/53/39 → 117/52/23，逃脱率 52.08% → 60.94%，净分均差 +0.09375，95% 区间 [+0.03125, +0.166667]。第四步自动对新在位 `de4238d0…` 训练 288 局，原在位 `26528c14…` 仅参评。搜寻方保留 `intercept/1`。

主线每步训练 576、留出 384，共 3,840 局。唯一复验在第二步完整提交后退出，新进程只跑第三、四步，含复验共 7,680 局。两线各 44 个文件逐字节一致，累计退役 288 图。[6 项隔离测试](guard-learning/duties/tests/test_league.py)通过。库外 `r48="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/league-20261214-vPTH6q9N"`，同名 ZIP 的 SHA-256 为 `2b6dea2a8258c4027de62edc5badc3fa9007762a44672584bf5a0fb29e08a36f`。从 duties 执行 `bash "$r48/verify.sh"` 只读复核。接续用完整的 `$r48/experiment/continuous`，执行 `python3 -B -m harness.league "$r48/experiment/continuous"` 可独立读回最终状态，不开第五步。

**第 46 至 48 轮复盘。** 第 46 轮实际验证拒绝后自动接续。第 47 轮真实监测保留现任，回退仅在隔离演练触发。第 48 轮验证了两周期运行、完整提交处恢复与晋级后自动接棒。第一步总体证据不足且一族回落，第二步训练终局无变化、留出略退，第四步提名时已落后。尚未验证无限期运行、写入中强杀恢复、真实退化回退或长期实力增长。五人哨站和 90 秒追猎仍需各自原生验收。

**第 47 轮 · [晋级后监测](guard-learning/duties/harness/rollback.py)保留移动方在位，搜寻方未动。** 从第 46 轮双指针和晋级链复载。父版 → 现任的逃脱/被截/平为 249/99/36 → 249/67/68，净分均差 +0.083333，95% 区间 [−0.039063, +0.205729]。逃脱率均为 64.84%，差值区间 [−7.2917, +6.7708] 个百分点。两项上界均未低于 0，无回退证据。零训练，32 张新图主批 768 局，含一次相同复验 1,536 局，累计退役 160 图。

**回退仅在隔离演练触发。** 只读第 46 轮第二步旧配对，模拟被拒搜寻方接任。净分和拦截率两项均触发，新进程取得正确父版，移动方不变，重复事件无写入。演练零新局，[5 项测试](guard-learning/duties/tests/test_rollback.py)通过。未验证真实退化引发的在位切换或长期成长，两项原生验收仍独立保留。

库外 `r47="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/rollback-20261214-P5iMR33e"`，同名 ZIP 的 SHA-256 为 `96d45bdab75ef17ad673492f669a3ce0067c556d82ff589b96982e2913d7ca82`。从 duties 执行 `bash "$r47/verify.sh"` 只读核验。后继指针与累计清单为 `state/current.json`、`state/retired.json`，`state/league` 保留原联赛。分层、转移和复载命令见包内 README。

**第 46 轮 · [无人值守交替](guard-learning/duties/harness/alternating.py)按上限完成两步并停止，两位挑战者均被拒绝。** 从第 45 轮归档导入。移动方第 1 个扰动改变 5/128 局，训练净分 +50 → +51。留出胜/负/平 230/90/64 → 251/77/56，逃脱率 59.90% → 65.36%，净分均差 +0.088542，95% 区间 [0, 0.192708]。仅下界未严格大于 0，保留 `26528c14…`。

第二步独立进程从第一步落盘裁决 `b08f0720…` 复载该在位，实际对阵训练 576 局。被拒的 `af33ca89…` 未接任，真实父版 `avoid/1` 只参评。搜寻方第 2 个扰动改变 26/128 局，训练净分 +38 → +38。留出 167/155/62 → 149/173/62，拦截率 43.49% → 38.80%，净分均差 −0.093750，区间 [−0.151042, −0.046875]。四项均未通过，保留 `intercept/1`。新增胜率条件未单独改变任一步裁决。验证了拒绝后自动接续，晋级后接续仅有[隔离测试](guard-learning/duties/tests/test_alternating.py)。本轮未换代，未验证自动回退、长期成长或实服表现。

每步训练 1,152 局、留出 768 局，主批 3,840 局，含一次相同复验 7,680 局。构图 64 次，累计退役 128 图。库外 `r46="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/alternating-20261214-1xEoL0WJ"`，同名 ZIP 的 SHA-256 为 `277d49f968ef5b8a3d606e82a76209597afa97855d1dc08f1b3231287ab2abc7`。从 duties 执行 `bash "$r46/verify.sh"` 只读核对动作、重判与裁决。接续用 `league/current.json` 和 `league/2/retired.json`，完整谱系、命令及分层结果见包内 README。

**第 45 轮 · [跨轮接续](guard-learning/duties/harness/seeker_generation.py)通过，搜寻挑战者被自动拒绝，在位仍为 `intercept/1`。** 从第 44 轮指针和父摘要复载 `runner-linear/1` 及 `avoid/1`。5,376 局训练中，移动方现任与 direct/1 各 2,688 局，父版本仅参评。第 8 个扰动为最早有差异的最高分者，与现任各 +84，4 局轨迹分叉，终局均未变。

新图留出 768 局，按拦截、逃脱、平排列为 184/115/85 → 178/119/87。净分均差 −0.026042，95% 区间 [−0.057292, 0]，两族均差 −0.041667、−0.010417。拦截率 47.92% → 46.35%。对移动方现任 4 平转逃脱，拦截率不变。对父版本 6 拦截转平，拦截率下降 4.6875 个百分点。对 direct/1 无变化。只换父子移动方时，现任与挑战者各 90/128 局轨迹分叉，分别改变 49、39 局终局。主批加一次相同复验共 12,288 局，15 个文件摘要一致后揭盲一次。[6 项测试](guard-learning/duties/tests/test_seeker_generation.py)通过。

**第 43 至 45 轮复盘。** 第 43 轮因无严格改善停在提名前，第 44 轮移动方实际晋级，逃脱仅多 2 次。第 45 轮该产物实际参与了下一轮训练，直接父版本参与独立评估，留出裁决实际拒绝了挑战者。第 43 轮已用过两种固定策略。只验证了一次跨轮接续，未验证无人值守多代循环、晋级后自动回退、原图泛化或实服胜率。五人哨站和 90 秒追猎仍须独立验收。

**两批合计 64 张合成图均已退役。** 库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/seeker-generation-20261214-BBZ084LN.zip` 的 SHA-256 为 `c894892e829c222336355aa89193a64d1ca1011e29bffab7af429a2e1929353a`。同名解压目录为 `r45`，从 duties 执行 `bash "$r45/verify.sh"` 只读复核。双方指针为 `league/seekers/current`、`league/runners/current`，复载命令见包内 README。

**第 44 轮 · [合成图移动方](guard-learning/duties/harness/runner_generation.py)首次自动晋级，现任 `runner-linear/1`，原图和搜寻方在位记录不变。** 原两图各 64 个 dev 对 scan/1、intercept/1，5,376 局。20 个扰动均分叉，第 16、18 项同为 +93，按最早规则只提名第 16 项。相对 avoid/1 的 +82 提高 11 分，112/256 局轨迹不同。第 43 轮第 7 个扰动为仅参评的历史试验对手，未曾晋级。

唯一留出 768 局。按逃脱、被截、平排列，现任 230/143/11，挑战者 232/88/64。每局净分差 +0.148438，按族整图配对 95% 区间 [0.026042, 0.289063]。两族分别 +0.218750、+0.078125，对 scan/1、intercept/1、历史对手分别 +0.054688、+0.148438、+0.242188。收益主要来自少被截 55 次。历史对手相对 intercept/1，面对两移动方各有 55/128、65/128 局轨迹不同。主批 6,144 局及一次相同复验共执行 12,288 局，13 个文件摘要一致后揭盲一次。[5 项测试](guard-learning/duties/tests/test_runner_generation.py)通过，已从磁盘复载新旧版本。未证明自动回退、多代持续进化或实战胜率，保留两项原生验收。

**第 43 轮原清单的 32 张图已全部退役，不得再作新留出。** 库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/runner-generation-20261214-Wtyu7ju6.zip` 的 SHA-256 为 `d9eb195072f65c539f346d6b6757c677f274cdba8de2aa28bb4559736ed67850`。同名解压目录为 `r44`，从 duties 执行 `bash "$r44/verify.sh"` 只读复核。实验指针为 `league/current`，版本摘要以 `26528c143111` 开头。退役清单为 `league/retired.json`。

**第 43 轮 · [合成图实验](guard-learning/duties/harness/synthetic_generation.py)完成训练，严格择优后选中现任，按约停止。** 第 42 轮训练方案和实现保持原样。原图各 64 个 dev 对三种冻结风格，现任及 20 个扰动共 8,064 局。现任 239 胜、64 负、81 平，净分 +175。19 个扰动改变了轨迹，18 个低于现任，2 个同分，0 个严格提高。第 7 个改变 53 局轨迹、8 局净分，冰库 +4、造船厂 −4。第 11 个轨迹全同。最终选择与现任分叉 0 局，未冻结新候选。实验指针复载为 `intercept/1`，原图现任与第 42 轮停止结论不变。

训练前锁定两族各 16 张不同拓扑的合成图及开局。留出对局 0、揭盲 0，未进入候选复载、整代复跑、配对评估或晋级裁决。原图剩余开局未用。逐局重判及落盘核验覆盖 102,014 个席位动作，[新增 4 项测试](guard-learning/duties/tests/test_synthetic_generation.py)与原 6 项均通过。不据训练分推断实力，五人哨站和 90 秒追猎验收独立保留。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/synthetic-generation-20261214-uJYXDuTj.zip` 保存事前协议、图与开局清单、训练轨迹、分层明细和实验版本库。SHA-256 为 `670be2b6f7a68fa4e075cd1e0902518acaaa8fae40ae34d6ff8616e5e9f502e4`。解压后从 duties 执行 `bash "$r43/verify.sh"`，`r43` 指解压目录，只读复核，不重跑。

**第 42 轮 · [整代入口](guard-learning/duties/harness/duel_generation.py)因冰库新开局不足，在训练前停止。** 沿用 room-duel/1，按图和无序出生舱对去重。冰库 198 组，依次扣除第 41 轮开发及留出 128 组、旧双席轨迹新增 47 组、旧视野对手开局新增 8 组，最多剩 15 组，低于每图 16 组。造船厂同口径最多剩 605 组。额外保守排除第 34 轮静态标记组合及旧双席可能的分叉舱对后，两图剩 12、110 组。两图均未抽取晋级留出。优化 0 局、评估 0 局、揭盲 0 次，现任仍为 `intercept/1`，无真实候选、版本指针或晋级裁决。

**第 40 至 42 轮复盘。** 第 40 轮仅生成离线建议，真实示范为零。第 41 轮双向自主对抗、三种固定风格、独立重判和复跑通过。第 42 轮验证了开局隔离和停止，[6 项合成测试](guard-learning/duties/tests/test_duel_generation.py)覆盖分层配对门槛、晋级与拒绝、损坏保护、临时版本复载和手动恢复旧指针。自动训练、真实模型复载、独立晋级评估和自动回退均未获整代运行证据，多代对手和持续进化仍未验证。没有实力提升或实战胜率结论。五人哨站、90 秒追猎两项原生验收保留。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/duel-generation-20261214-nrK1Suzh.zip` 含事前协议、逐组来源、排除清单和独立穷举证明。SHA-256 为 `0bd36cef720102908bfa6676ea19fc86148b2544063f5c1274f68323cefe30a9`。解压后从 duties 执行 `bash "$r42/verify.sh"`，`r42` 指解压目录。预检退出码 2 表示开局不足，复验脚本核对该状态及逐字节一致性。

**第 41 轮 · [离线双向对抗与评分](guard-learning/duties/harness/patrol_duel.py)通过工程核验。** 可试验首代离线训练及晋级或拒绝流程，尚未训练或执行晋级。两种搜寻策略对游走、直达、避险三种固定陪练。双方同拍走一条边，距离两跳内可见，同舱或交叉拦截优先于逃脱，12 拍超时平。第 34 轮用过的冰库、造船厂各 64 个开发及 64 个留出起舱对，每组 4 次复跑。6,144 局中拦截 2,845、逃脱 2,166、平 1,133。单换搜寻方在两图留出各 48/64、44/64 个布局出现胜负互换，单换移动方为 52/64、48/64。

**按风格保留，难度排序未通过。** 造船厂留出对主动拦截，直达比游走多逃脱 54 次也多被截 67 次，移动方净分差 −0.051，配对描述区间 [−0.254, 0.164]。后续晋级须另留开局，分列平局，对固定及历史对手检验。无实服或原任务收益证据。

在 duties 执行 `python3 -B -m harness.patrol_duel` 一键出表。首批 0.48 秒，[5 项测试](guard-learning/duties/tests/test_patrol_duel.py)通过，整批复跑和独立重判一致。库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-duel-20261214-wKe5tyBV.zip` 含协议、逐拍轨迹、矩阵、逐布局分数及反例。解压后从 duties 用 `sh "$r41/verify.sh"` 复核，`r41` 指解压目录。SHA-256 为 `a748ebd1e16e12a908768c0d3944b9e7919a3143e9520b61495232cee3364590`。

**第 40 轮 · 保留[离线候选生成器](guard-learning/duties/harness/action_expert.py)，真实示范 0 条，继续暂停实采和训练。** 仅在本人看见上项已实发且原生到期的回执、再次自然排序时，比较能缩短到旧目标静态图距离的合法相邻中间舱。只建议唯一解，并列弃权。原选仅供事后对照，不续接改选后的旧轨迹。

第 24 轮 N8 双席 `station` 两图 6 个开发几何、12 局，含 2 局 4 席无决定。83 次排序都有备选（去掉原选共 1,277 个候选次）。20 次无可见回执，39 次回执不符，24 次触发中 3 次已相邻、0 次并列。21 条建议均合法，17 条与原选不同，实际未改选。27255 首跑贡献 2 条、27914 复跑贡献 19 条，各自另一次均为零。4 次恰与原选相同，仅 1 次入舱，另 3 次均为 27914 复跑 h1 第 10、13、16 项，从 155 向 157 实发后到期，未换舱。83 次当拍移动许可均未知，同档主动手写 0 局，未满足下方重启条件。

[生成器测试](guard-learning/duties/tests/test_action_expert.py)及回放、回执回归共 25 项通过，含独立穷举 192 个图与掩码组合。双跑及核验 0.36 秒。用第 24 轮解压目录在 duties 执行 `python3 -B -m harness.action_expert "$out"`。完整复算命令如下，库外包 SHA-256 为 `9527bbc1a5106ee656cf9f215645e011c020ab8900829f3317e533fa017fcfe5`。

```sh
cd research/guard-learning/duties
r40=$(mktemp -d)
unzip -q "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-expert-20261213-1Xap4AaJ.zip" -d "$r40"
sh "$r40/verify.sh"
```

**第 39 轮阶段决策 · 暂停新增实局，保留 600 秒预算。** 现有证据没有指出一项区别于已停路线、能在多个失局中实际改变执行且可检验终局收益的局中决定。不重开接报、换岗、首选或找标记试验。

| 判断 | 可依赖的证据与边界 |
| --- | --- |
| 行动回执 | [执行器](guard-learning/duties/studies/action-feedback.md)可分辨决定、实发、完成、中断、到期和截断。第 24 轮 24 次到期中 22 次集中在一局。可解释这次行动如何结束，不能据此判定全队为何输。 |
| 学习 | 第 34 轮双席模拟找标记，正常档无回执策略 50.83%，高于初始化 42.51%，低于同信息手写 53.88%。未证实回执或联合价值基线的独立增量。 |
| 泛化 | 第 35–36 轮另两图预分工增量正常、加重延迟分别为 +1.47、+1.08 个百分点，各自搜索也能解释。第 37 轮仅 1/4 几何有新增信息，未训练。第 38 轮换图后保留与抹去交互均为 17/24，只检验一次选岗。时序协作的价值仍未知。 |
| 真实任务 | [旧开发档](ARCHIVE.md)中，五人哨站 N8 时序组 1/4，主动手写及复跑各 0/4，只看当前状态的策略 2/4，正式组 1/4。90 秒追猎 N8、N9 各一单一双，时序与主手写逐局相同，均为 3/4，仅 N8 单人负。双人两处手写复跑均翻转。两项均无达标的独立胜率证据。 |

**为什么不采。** 以旧档 `receiver.md` 的 N8 指挥接报为成本参照。六个精选布局的主动手写 12 局中，9 负均有合法机会，四处双败、一处翻转、一处双胜。五处确实改变实发，两臂各胜 1/10，各翻转一处，首个响应请求内未记到达，五处均已有前置位置或路径差异。第六处 28336 完全未触发却手写双胜、响应组双败。可介入不等于能救回。

四服并行每批 24 局含启停清理 210.55 秒。600 秒按两整批计 421.10 秒，若有 12 个不同开发布局，可做 12 组每臂各两次的完整对照。套用精选样本 5/6 约 10 组改变请求，但旧批没有一组同时满足实发改变、此前未见偏差。新机制的有效组数无法估计。重跑旧六处仍只有六处，不能作验收。

**重启条件。** 仅当同档主动手写的至少两处不同双败布局能举出同一项新的局中选择，证明本人当时能区分合法备选、有执行权和剩余时间，且能在预算内核对首差前状态、实发与闭合、同臂复跑及未触发保护组，才重审采集。原裁判下可重复的净增胜须超过复跑波动并保住稳定胜局，才考虑独立复核，否则停。下方验收条件不变。

库外只读复算 `python3 -B "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-budget-20261213-mB923n3p.py"`。来源为旧包 `receiver`、`team-td`、`hunt-natural` 开发档。本轮零新游戏、模拟和训练。

<details>
<summary>历史证据、冻结协议与复算入口（截至第 38 轮，往期建议仅供追溯）</summary>

## 第 38 轮整局分工交互项

**第 38 轮 · 保留分工交互项没有增加换图胜局，关闭这项整局选岗学习。** 仅复核 [原五人训练档](guard-learning/duties/studies/crew-opposition.md) 的 N9 两图 24 个开局、96 个实局。沿用旧研究的本人同舱目视与起舱宽度表，只比较实测联合回报 J 和保留行列均值、去掉交互的评分 A。整图互留，J、A 在两图分别同为 8/12、9/12，合计各 17/24，彼此独赢、独输均为零。训练折选出的最佳固定分工分别为 00 和 11，留出 4/12、7/12。J 对固定分工独赢 7、独输 1，这一优势 A 也有。11 仍保留普通队员的原分工，不是验收手写组。

J、A 仅两处改选。16837 同胜，16841 同败，后者贡献全部交互差 +0.5 胜，正好抵消边际差 −0.5 胜。逐删一个开局重训，20/24 次仍平。16833 的 11 组首领已改岗但后续职责决定为零，照计原终点。每格仅一局，不能据此判定个人信用或时序协作。未动独立验收，零新实局、零模拟。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-joint-20261213-q1AKSDco.zip`，SHA-256 为 `fbe48ecd28daf51014e10ff9633f6854950700648d444113c7e0b2c263dfdbb2`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh`。

## 第 37 轮实收所在舱的机会核验

**第 37 轮 · 实收队友所在舱，跨布局机会不足，训练前停线。** 事前限定仅把队友已报的所在舱并入本人已覆盖集合。旧空场两图 64 段中，同频有效换舱 157/157 实收，异频且可排除同舱目视的 137 次换舱均未收。异频仍有 140 条目视通报。追猎九局的首次广播 18 次通过通道，仅 9 次接纳，先发给尚无地图的收件人会丢失。实收与选舱同刻的记录有 9 对先选、2 对先收，须按事件顺序处理。

四个开发几何里，三处有收件后决定。逐席复核 179 次排序、1,976 个候选的队友位置记忆，163 次排序前已有实收，但只有 27914 出现能改变本轮候选特征的新增舱（102 次，前 600 帧内 18 次）。27255、27258 已自行访问所报舱，27262 无排序。27258 A2 缺终场计数，仅核前缀。有效几何 1/4，未达至少两处。没有训练或模拟，消息相对屏蔽与同信息手写的收益未知。维持暂停实服和五人扩展，验收条件不变。

库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-inbox-20261213-JxHwn0dA.zip`，SHA-256 为 `61773b62cce96a84d93016fd4a541e3bc8f34f16bc4cad6d7149a0ab573518a4`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 核对两路复算。

## 第 36 轮阶段复盘

**第 36 轮 · 暂停实服验证和五人扩展。** 保留双席离线训练闭环。以下差值均为模拟团队成功率的百分点，区间沿用各轮配对重抽的 95% 描述区间，固定图集之间不作趋势比较。

- **学习。** 第 34 轮六个演员共 864 次参数更新，末批权重与第 35 轮一致。正常档两张留出图上，无回执组比初始化高 8.32 [5.74, 10.89]，比同信息手写低 3.05。有回执组比初始化高 8.18，比无回执组低 0.14 [−2.02, 1.90]。加重延迟后两组相对初始化分别为 +2.92 [−0.14, 5.63]、+3.14 [0.68, 5.96]，直接相减仍跨零。两组都用联合价值基线，缺只换成本人价值输入的等预算训练对照，不能归功于集中训练。
- **泛化。** 第 35 轮另两张开发图上，无回执原抽样组的互补分配相对独立赋向，正常档 +1.47 [0.77, 2.26]，延迟档 +1.08，两图三种子方向一致。正常档互补仍比手写低 6.24，延迟档差值跨零。次要最高分执行缩小了正常档差距，却让延迟档互补成绩比原抽样低 1.62。836 个配对场景的 23,408 组四方向记录中，按 −+、+−、−−、++ 记成功位 a,b,c,d，全部满足 `(1−a)(1−b)=(1−c)(1−d)`，首次命中时刻也都可表示成两席各自时刻的较小值。预分方向后各自搜索即可解释，不能证明独立性、自主协调或个人贡献。原抽样无回执正常档仍有 75/2,508 组互补更差。
- **实服价值。** 模拟在静态图上任一人 600 帧内入标记舱即胜，没有实收通报和席间执行影响。实局还受当时合法候选、本人线索、实收消息及原生抢占约束。第 32 轮 28526 两次入舱均在 5,400 帧判负，两次首项因接触中断均在 360 帧获胜。入舱不能代替终局，中断也不能解释胜因。第 33 轮同分控制仅固定一个排序输入，9 对复跑中 5 对先有闭合差异。

**唯一建议，未执行。** 固定预分工后，利用队友实际送达的所在舱更新，能否在未见图稳定超过屏蔽该内容的等预算学习组和同信息主动手写？先要求能复现原生投递边界，否则暂停。只改变接收者能否使用该内容，保留投递、本人历史及其他输入。三种子、两张按图留出、两档延迟，共限 6 万模拟轨迹、600 秒。两档对两个对照的配对 95% 区间下界都须大于零且各图、各种子均正，任一未过即停。通过才考虑 N8 双席追猎开发局的 90 秒原裁判配对验证。五人哨站和追猎仍须各超同档主动手写至少 10 个百分点，双侧精确配对 p 分别 < 1/60、< 1/80，保留正式参照、原地图门槛和训练、选模、验收开局隔离。

零新轨迹、训练和实服。仅复算原档，解压 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-review-20261213-gAkC9j6J.zip` 后运行 `bash verify.sh`，详见包内 README 和 evidence.json。SHA-256 为 `1d6ed0d6810666558d194319e2e940a0e4c5a70fc56b2ad620eec039b09f8a75`。

## 第 35 轮冻结演员的互补分工

**第 35 轮 · 冻结演员能利用预先分配的互补方向，未超过手写协作。** 两张第 34 轮未用的开发图，106 个起舱、418 个起舱与标记组合、836 个配对场景。四种方向分配全部重跑，互补取两种相反方向的均值，独立赋向取四种均值。正常时延下，原抽样无回执组的团队成功率从独立赋向 50.09% 升至互补 51.56%，配对增量 +1.47 个百分点，95% 描述区间 [0.77, 2.26]，三种子与两图均正。加重延迟仍有 +1.08 [0.53, 1.69]。有回执组同向。手写正常档互补 57.80%，增量 +5.42。

同权重改为选最高分是次要对照。无回执组正常档的分工增量升至 +5.24，互补成绩仍低于手写 1.51 个百分点。加重延迟后分工增量也变大，但互补成绩比原抽样低 1.62 个百分点。不能以增量代替整体成绩，也不能从方向系数翻号推出分工失败。**第 36 轮必须复盘学习、泛化与真实任务验证价值**，不续开方向或选取方式的局部诊断。

含预检 93,909 条模拟轨迹，正式评价与汇总 126.78 秒，零实服、零训练。库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-roles-20261213-3D96bNaQ.md` 及同名 ZIP，SHA-256 为 `bf4b4aa342a174e43a130579196ee3ea78235463754e041183dc7def670f1b77`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 可只读复算。

## 第 34 轮双智能体强化学习闭环

**第 34 轮 · [双席离线强化学习](guard-learning/duties/harness/patrol_ctde.py)完成参数更新、纯演员重载及未见图评估。** 仅用新生成的找标记任务，一次团队奖励。四图训练、两图验证、两张开发图留出。正常档按起舱与地图等权，初始化 42.51%、手写协作 53.88%、屏蔽回执 50.83%、提供本人回执 50.69%。两学习组相对初始化均在三种子、两图上改善，仍分别低于手写 3.05、3.19 个百分点。回执增量 −0.14 个百分点，配对 95% 区间 [−2.02, +1.90]。加重延迟档有回执相对初始化仍过线，直接对无回执及手写的区间均跨零。

6 份最终权重，864 次更新，447 项回归通过。含预检与重载 58,758 条模拟轨迹、39.97 秒，零开服。未校准真实任务，暂不接专服或扩至五人。执行器、调度、配对输入和实服探针保留为工具。今后同一局部问题最多连续两轮，每三轮复盘策略学习、未见条件泛化及是否值得实服验证。

报告在 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-ctde-20261213-zonZtUmd.md`，同名 ZIP 含原始轨迹、权重、训练入口及配对分析，SHA-256 为 `7e85a5200c226cb23ea9bc764aae33b1c4723ca966ab791c1a1e8a0a08af14db`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 离线复算，无需重训。

## 第 33 轮配对选路输入

**第 33 轮 · 仅研究夹具的配对选路输入通过固定输入离线核验，关闭同分专项。** [构建入口](guard-learning/duties/patrol/paired_rank.py)默认使用原角色 ID。显式传独立实验种子才按逻辑席位固定 [PatrolRoute 的微量加分输入](guard-learning/duties/training/PatrolSalt.cs)。保留真实编号和有序房间表。该项也能改变微小非零分差的排序，不进正式参照或验收。

第 32 轮 19 局 308 项原建议与实选均核对一致。9 对完整同臂复跑中，3 对同帧选中并实发不同目标，按存档下标固定候选分数后交换编号可互换建议。5 对在实选分开前已有不同闭合，1 对实选、调用与闭合一致。27258 O 的 h1 第 277 帧选 155 / 450，27914 L 的 h0 首项建议差异被改选 486 覆盖，两对均有胜负翻转。第 31 轮 28526 OO 的 h1 同选 486 仍有未发与实发之别。旧档缺逐局有序表，38 个首项仅 16 个独立复现全部分数，22 个候选或数值不齐，另 270 项缺完整打分前历史。不能由此确定原生 AI 责任、推演替代终局或推断收益。

零开服，冻结分析 0.437 秒，442 项回归通过。库外 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-tie-20261213-TBCS6Zzq.md` 及同名 ZIP，SHA-256 为 `377356e4967f5464d8eb766d45c71f8c5fb3b87e1089900afc9a968f56ded7b2`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 复算。

## 第 32 轮首项改选与团队终局

**第 32 轮 · N8 双席 h0 首项改选最左合法邻舱，未通过整局筛查，关闭此类首选干预。** 原建议 O 为 5 胜 5 负，改选分组 L 为 2 胜 7 负 1 未知。五处开发几何收齐四处，三处四局分配可比。稳定增胜 0 处，稳定丢胜 1 处，同臂翻转 2 处。未达到五处完整、至少两处稳定分离且多于翻转布局的要求。

28526 的 O 两胜、L 两负，L 两次首项均入舱却整局超时。27255 全败，27258 的 O 翻转。27914 的 L 翻转且原建议不齐。27251 已收三胜，其中两局原建议就是最左，最后一局 L 在发局截止前未能启动。保留未触发与缺局，未补抽。没有新增独立验收、个人归因或训练可行性证据。

单批 19/20 局，含清理 423.76/450 秒，39 项相关回归通过。报告见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-first-team-20261213-GoJwxAGK.md`，同名 ZIP 的 SHA-256 为 `670be2ade3f162574050a02db1cfb5a40113cdfa250799b9974812232b8c614c`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 可离线复算。

## 第 31 轮队友改选与本人实发

**第 31 轮 · 队友改选只在一个开发几何稳定改变了本人首项实发，未通过跨几何门槛。** N8 同图两几何，每处双原选 486、只改 h0 去 179、只改 h1 去 179 各两段。两个方向共用原原对照。12/12 段均可比，24 个首项均有确证。按本人决定后 360 帧内原号的原生调用计，27258 观察 h1 和观察 h0 均从 2/2 变为 0/2。28526 观察 h1 从 1/2 变为 0/2，观察 h0 均为 0/2。

28526 的原原复跑中，h1 一次第 209 帧未发即中断，另一次同帧开始实发 3 次、212 帧中断，三个状态采样点却相同。全批 5 次未发中断后以新号再发同目标，均不补计。仅保留局部差异，不据此主张优先建模席间作用或认定两席独立。无整局标签，不推断收益，结束此题。

含清理 148.05/240 秒。首次检查 PID 仍在，约 0.62 秒后消失，两次均无监听且端口可绑定，副本已移除。39 项相关回归通过。报告见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-peer-20261213-BuimrMow.md`，同名 ZIP 的 SHA-256 为 `3e1ba14a436cf0bd1c5b42187d94d4ba3a05864c535e2d114dba2ce7d62246d5`。从 `research/guard-learning/duties` 运行 `bash <解压目录>/verify.sh` 离线复核。

## 第 30 轮同阶段首项实发覆盖

**第 30 轮 · N8 双席 h0 首项实发的双向覆盖通过。** 旧档 11 段只有原选。新批在同图、己方起舱 158 的两个开发几何各按 AABB 无放回分组。只改 h0 首次排序，A 保留现场原建议 486，B 取合法左邻 179。两处各目标均 2/2 有实测调用和唯一非截断闭合，逐一留出后另一处仍有两种首项实发。

27258 的 A 两次第 274 帧入舱，B 第 64、40 帧策略切换中断。28526 的 A 两次第 212 帧接触中断，B 第 158、138 帧入舱。A 全部等待 207 帧才实发，B 全部当帧发出。目标与等待同时变化，完成方向随几何反转。**8 段均为短窗，无整局胜负，不能据此认定改选有益、环境已校准或足以训练。**

含清理复查约 118.27/180 秒。外层首次进程与路径联合检查失败，随后确认进程和监听已退出、端口可绑定并清理隔离副本。440 项回归通过。见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-support-20261213-4bzViq6g.md` 和同名 ZIP，SHA-256 为 `7305183b6533513f7551e3c1fa898ddba70d0d87aef29685e8cf367d1d49ae3e`。从 `research/guard-learning/duties` 运行解压目录下的 `bash verify.sh` 即可离线复核。

## 第 29 轮双席巡查离线环境

**第 29 轮 · [双席巡查离线环境](guard-learning/duties/harness/patrol_env.py)通过工程验证，仅保留工程用途。** 两张开发图同种子只改 h0 首项，分别从 158 进入 115 或 486、从 71 进入 40 或 125，后续继续独立重选。复跑、同帧逆序和删改实录后缀一致，h1 轨迹不变。模拟截止无胜负。原 `Replay` 改选仍停止。

第 24、26–28 轮 N8 双席共 22 局、171 项，按地图和双方出生舱合并为 6 个几何。留一预测的平均 Brier 误差从 0.716040 降到 0.685042，仅 2/5 个可评几何改善，360 帧退化，未通过半数门槛。只有 28526 的 10 个首项在其他几何同时有原选和备选的实发非截尾记录，备选全在后续任务。31 项静态图多给了实机候选表以外的目标。停止本次估计，不据此评估改选收益或训练。

0 新局，525 条模拟轨迹，评估 3.63 秒，热运行每秒 151.86 条，440 项回归通过。详见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-branch-20261213-Aik5PS3M.md` 和同名 ZIP，SHA-256 为 `2266afbc1cfb6fe273a9e34e7b60f05041abee40451361f661fd36cd57088c3a`。

## 第 28 轮主动暂停

**第 28 轮 · 已发巡查主动暂停一次，现场核验递归报错停线，实接未通过。** [调度器](guard-learning/duties/training/ActionExecutor.cs)的 `pauseOnce` 默认关闭。[隔离入口](guard-learning/duties/patrol/movement_trace.py)保留原生清理及朝向，只在 h0 首项实发后的首次明确许可做影子标记（N-A）或少发一次（N-B）。第 27 轮 2,160 次许可离线对齐，B 在两处首差各少发一次即截断。合成回调验证同号继续及失效后不复活。

按 27258 AB、27255 BA 预选，完成 1/4 局、0/2 组配对。27258 A 的 h0 第 209 帧首发，210 帧影子点照常实发。首局终点落盘后，临时核验器导入了替换后的检查函数，递归调用自身。停止发局，未补跑。离线复现故障并验证先绑定原检查函数可避免递归。首局 33 项闭合、414 次自然占用、5,807 次实发，其中 1,823 次帧末输入为零，25 次仍有位移。**B 未开局，真实暂停后原号继续未知，结束交回专项。** 无团队收益或训练结论。

435 项回归通过，含清理 74.95/180 秒。报告与复算入口见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-pause-20261213-pKCtdjts.md`，同名 ZIP 的 SHA-256 为 `f339056d8565dab8e660bd4fed1002a7cd514b07d5fe2056c2d2765cc9013080`。

## 第 27 轮调度接口

**第 27 轮 · [巡查调度接口](guard-learning/duties/training/ActionExecutor.cs)已接入，整局逐帧检查 2/3 通过，第三局按协议停线。** [临时接入](guard-learning/duties/patrol/movement_trace.py)选 `scheduled`，切回 `instrument` 即撤回。根据当前任务和本帧占用或许可同步派发，保持原号与原生期限。旧档 42 项实发及闭合已核对，5,407 次历史请求缺正向许可记录，不反推放行。

3 局均有终点。27255 的 h0 最后任务在 378 帧闭合，角色从 2496 帧起移除，余下 2,905 帧位置与输入缺测。保留原检查失败。单列核对 13 个任务、2,160 次调度，876 次暂让、1,284 次实发（419 次帧末输入为零），未见调用数或期限偏差。3 次等待后按原号首发、1 次未发中断。两次实发后暂让均切换任务，该情形下的原号交回仅通过 C# 合成测试。没有到达或胜率收益结论。

含清理约 111.07 秒，434 项回归通过。详见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-gate-20261213-bfg6QfXN.md`，同名 ZIP 的 SHA-256 为 `b787944b0b325cbbdaa9afc2b6120d7e7b0b3f516bbe5a8d3381b3e094ef5b9b`。

## 第 26 轮控制边界

**2026-12-13 · 第 26 轮定位到 DDA 巡查调度分支。** 仅在隔离副本接入[移动旁路](guard-learning/duties/patrol/movement_trace.py)和[只读观察器](guard-learning/duties/training/MovementBridge.cs.in)。N8 同配置 3 处双跑，42 次决定中 34 次即发，8 次等待后实发。27258、28526 共用同图同起舱，目标方出生舱不同。两处双席首项均在第 2 帧选定，第 2–208 帧共 1,656 个席位帧均核实 DDA 的 `Route` 分支重置转向后提前返回，原生目标方法未执行，最终移动输入为零。第 209 帧原巡查实际发出，随后 4 次入舱、4 次接触中断。

27255 四个首项第 2 帧均已实发，但首次非零输入在第 19–56 帧，之后均进入同一分支并于第 362 帧到期，团队一胜一负。只建议在 DDA 内验证移动暂让和交回边界，保留原生抢占、时限与物理。旧档九段仍缺直接证据，未补 27914。未接管或训练，不能推断改动收益。6 局含清理 117.81 秒，433 项回归通过。复算命令见 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/movement-owner-20261213-hFK23Sj1.md`，同名 ZIP 的 SHA-256 为 `c74d4019df04fbb0bb27d6449518256559c334e1fa8b08ee95d100dfbbe365f0`。

## 第 25 轮回放

**2026-12-13 · 第 25 轮保留[双席异步回放](guard-learning/duties/harness/action_replay.py)，关闭本次回执预测估计。** 仅用第 24 轮 N8 开发档。逐帧复核 12 局、83 次决定、82 次实发（8 次延迟）、83 次闭合（7 次截止）与 63 次可见前序回执。40 次同帧闭合再选只按 `previousSeq` 交付。每局裁判仅在结尾出现一次。83 次另选均在首差停止，无反事实终点。

按几何留一，按局、几何、时距逐级等权。只用本人目标与上次选择的关系，对照再加可见回执结果，五类各加 0.5。60、120、360 帧分别可评 78、77、76 次。平均 Brier（越低越好）从 0.653859 变为 0.654295，仅 2/5 个可评几何改善。27262 双跑零行动。27258 两席第二项均中断，反馈组却降低了中断概率。去掉 27914 第二局后为 0.630934 → 0.663346（0/5 改善），去掉整个几何为 0.691970 → 0.710982（0/4）。未达到整体、过半及两项剔除均改善的停线。无训练、无新增实局或独立验收证据。

正式计算含剔除 0.145 秒，429 项回归通过。用下方第 24 轮的解压目录执行 `python3 -B -m harness.action_replay "$out"`。逐项概率与支持数、冻结协议、独立复算及分时点表在 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-replay-20261213-ixCdMoSB.zip` 和同名 Markdown，ZIP 的 SHA-256 为 `c3d379cbf9d9d0be02fd440de85732d24051d62bf60a12bdd2912c4532bb13f8`。

## 第 24 轮数据

**2026-12-13 · 第 24 轮 N8 双人追猎通过离线执行数据门槛。** 两图 6 个旧开发几何，每处原策略复跑两次。12 局均完整且与冻结配置一致，2 处双败、4 处双胜、无翻转、无重复计入或技术中止。4 场败局的 8 个席位各至少两次有效决定，后次能读到本人紧邻回执。仅支持研究有中断的执行轨迹，不能推断个人责任、胜率改善或多智能体强化学习可行性。未训练，未进入独立验收。

|几何|两次终局帧|首跑 h0 / h1 有效决定|复跑 h0 / h1 有效决定|证据边界|
|---|---|---:|---:|---|
|27255|负 5400、负 5400|3 / 5|3 / 2|两局双席均有目视后仍超时。首跑第二席在第 4376 帧再选，随后两次原生到期|
|27914|负 5400、负 5400|4 / 4|20 / 17|首跑两席已目视，复跑两席均未记录目视，发生 22 次原生到期|
|27258|胜 630、胜 630|2 / 3|2 / 3|历史败例，本批两局均可作双席胜例|
|27262|胜 600、胜 540|0 / 0|0 / 0|均在第 2 帧双席目视，没有巡查入口|
|28526|胜 360、胜 360|1 / 1|0 / 1|首跑可作参照。复跑第一席选中但未发出即因接触中断|
|27251|胜 210、胜 210|1 / 1|1 / 1|同舱出生。每局两席的第二次行动均在局末截止|

10 个旧包共 65 条 N8 双人记录，缺决定前可见回执。按冻结清单补采辨别出 83 次真实排序、82 次实发、75 次有效决定，63 次后续决定均有前序回执。无缓存续行或未知候选，1 次未发、7 次截止。4 场败局的 58 次有效决定中，3 场双席可证目视，18 次在本人首次目视前决定且实发，16 次也在此前闭合，另 3 次在目视后决定。其余 37 次来自无可证目视的一局。24 次原生到期全在败局，集中于两场。部分角色接触后控制器观测中断，空段原因未知，不补推停步或终局责任。

单批 `dda-n8.0jaao89_` 含清理 222.00 秒。420 项回归通过，第 21–23 轮旧档仍可复核。逐席时间线与同名 ZIP 位于 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-timeline-20261213-0jaao89.md`，ZIP 的 SHA-256 为 `69963737203418f4af2d4bc3660ba34b6fd982e439e8f958b73affe77d35e031`。在 duties 下用[复核入口](guard-learning/duties/patrol/failure_timeline.py)离线重算，`--history` 另需[本机旧档](ARCHIVE.md)。

```sh
cd research/guard-learning/duties
out=$(mktemp -d)
unzip -q "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/n8-timeline-20261213-0jaao89.zip" -d "$out"
python3 -B -m patrol.failure_timeline "$out" | cmp - "$out/timeline.json"
python3 -B -m patrol.failure_timeline --markdown "$out" | cmp - "$out/timeline.md"
```

## 第 24 轮预登记

第 24 轮 · N8 双人追猎失败时间线。仅观察，不干预。以归档同构建 97017ffc、准备 180 帧的 ready-profiles、hunt-split 和 hunt-natural 正式 station 组为清单。图和双方出生舱去重，纳入全部六处，含同舱和历史零巡查。先按 27255、27262、27258、28526、27914、27251 顺序各一局，再按相同顺序各一局，兼顾两图、旧败与胜例。保持原生 N8、同一配置和 90 秒裁判，提前终局按原规则。每席须有本人当拍至少两个合法候选、真实排序、实发和非截断闭合才计一次有效决定。首次可证目视以本人决策输入为准，同帧选择不算目视前，未见目视只报全局和未知。剩余时间只用于事后分析。缓存、未发、截断、零行动与未齐均保留。至少两个不同几何各有两场完整同策略终点，且各有一败两席均至少两次有效决定，后一次能见本人紧邻回执，另一局两席也均有有效决定。另需不同几何的完整双跑中有一胜两席均有有效决定。只判离线执行数据是否够用。旧档、真实候选、难度、提前终点、空回执和漏记检查通过才开服。同一私有免认证隔离空服最多 12 局，启动前起 350 秒停发、385 秒停步、420 秒含清理。异常即停，不重启或补抽，不改判或训练。

## 上轮结论

**2026-12-13 · 第 23 轮[监听后恢复一次](guard-learning/duties/studies/patrol-resume-once.md)未通过，停止此机制。** 两处 N9 双人开发几何共 8 局，另有 4 局假干预。三次真实恢复均在原预算内到达，但中断机会不均，0/2 个几何满足预登记要求。没有等待补跑的批次或进入独立验收的候选。

### 既有证据

- **五人哨站**　只改指挥接报的五个可比布局中，两组各胜 1/10。第 30 帧团队状态校正增加了留出误差，停用该校正。
- **N9 双人追猎**　第 23 轮按首次实发后六秒的共同物理指标，17162 的 A、B 都到达 2/2，17163 分别为 0/2 和 2/2，后者有一次直接完成。假组不恢复也分别到达 1/2 和 2/2。12 局全胜，无法估计胜率增益。[第 22 轮](guard-learning/duties/studies/patrol-choice.md)仍按原行动闭合判定，0/3 通过。
- **训练边界**　保留[行动回执](guard-learning/duties/studies/action-feedback.md)、原生优先级和已发布权重。自然续行、另选后再到达与受控恢复须分开。暂不据此校准模拟环境或启动训练。旧变体及反例见[实验归档](ARCHIVE.md)。

</details>

## 验收与数据隔离

五人哨站和 90 秒追猎分别与同档主动手写策略配对，均须提高至少 10 个百分点。双侧精确配对检验的 p 值分别须小于 1/60 和 1/80。保留正式 AI 对照及原地图门槛。角色只使用自身感知、实际收到的消息和个人记录。全局裁判信息仅用于复核与计分。

训练、选模和独立验收按开局隔离。同一布局的复跑不能增加独立样本数。已移出仓库的试验仍通过[历史开局清单](guard-learning/duties/archives/archived-openings.jsonl)参加去重。清理时连同保留记录和预留项共排除 1,749 个编号、769 个哨站布局、430 个追猎配置。详见[配对设计](guard-learning/duties/studies/paired-design.md#两项任务按既定门槛复算)。

## 无需开服的检查

从仓库根目录运行。前两条检查已保留的基线和开局余量，第三条运行当前测试。

```sh
cd research/guard-learning/duties
python3 -B -m harness.research_check
python3 -B -m harness.mission_budget --inventory
python3 -B -m unittest discover
```

[正式项目](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedItems.props)直接嵌入 [arrival-v5.b64](guard-learning/duties/models/arrival-v5.b64)、[route-v6.json](guard-learning/duties/route-v6.json) 和 [traversal-v7.json](guard-learning/duties/models/traversal-v7.json)。这些路径以及[基线实验](guard-learning/duties/README.md)引用的记录仍保留在仓库中。
