# G1、G2 与 G3 离线管线

从仓库根目录运行：

```sh
dotnet build research/ai-trainer/csharp
python3 research/ai-trainer/python/verify.py
```

- `models/` 保存 G1 图网络和 G2 四个决策头的原始权重与架构，以及 G3 行为契约。
- `csharp/` 是独立的 net8.0 BCL 推理项目。CLI 接受模型目录参数，从标准输入逐行读取 JSON。图输入包含 `x, links, scene, extra, local, reset`，同一进程内连续传递 GRU 状态。传入 `{"sampling": ...}` 可运行 G3 契约采样样例。
- `csharp/bridge/` 保存原投影的游戏源码和宿主侧 GateHost、Resident 快照。它们依赖游戏或采集宿主，独立推理项目编译时排除此目录。
- `python/` 包含标准库参考前向、G3 回放与梯度计算。自测使用合成轨迹、16 组行为样例和 65 维中心差分。另有 PyTorch 实现 `graph_torch.py` 和 `module_model.py`，使用这两个模块需要安装 torch。

完整历史可在干净工作区运行 `git checkout archive/guard-learning-20261216` 查看，或用 `git show archive/guard-learning-20261216:research/guard-learning/README.md` 直接阅读旧入口。

## 第 1 步　真船地图与百局校准

从仓库根目录进入训练目录，以下命令共用同一个工作目录。离线训练需要 NumPy 和 PyTorch，本次使用 CPython 3.11、NumPy 2.4.6、PyTorch 2.15.0。跨语言校验还需要 .NET SDK 和可运行 net8.0 程序的运行时，允许向较高主版本滚动。

```sh
cd research/ai-trainer
PY=.venv/bin/python
"$PY" python/maps.py
"$PY" python/calibrate.py
"$PY" python/verify_sim.py --archive
```

- `maps.py` 只读解析仓库的 `sub/*.sub`。以原生 16×16 WayPoint 矩形的中心判定所属 Hull，按有效 Path 链接建立无向图。默认目标先选非梯子且非 Gap 的点，再取离舱中心最近的点。无跨舱 Path 边时才回退到恰与两舱相交的 Gap。边长取舱中心欧氏距离，梯子或以纵向为主的连接另作标记。
- 最大连通分量少于 6 舱时丢弃该船。每个起点在 1–6 跳内的合法目标均不超过 64 个时，保留完整的 Path 图，包括孤立舱。出生点对限定为互相可达。超限时在最大连通分量中按图距和 ID 选取 48 舱的重叠战区。每舱最多评估 64 个候选点，超限时回退到默认点。门窗和开关依据船文件中的门、按钮和接线估算。
- `data/maps.json` 按船分组。`train` 11 艘 11 图，`validation` 2 艘 6 图，`holdout` 3 艘 3 图。同船的多个战区共享分组。独立的 Hunt/Sector PPO 和自博弈联赛都在验证集选优。历史联赛曾用留出图晋级，历史权重和报告仍有这一限制。
- `calibrate.py` 默认只读扫描 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-ig390c14dab3f56.zip` 内全部 graph 日志，可用 `--archive 路径` 指定其他同格式归档。对同一局、席位、角色、任务、目标及绑定点的连续有效观测，按前后 gap 差除以正时间差统计有符号速度，另给出正向速度。方差为总体方差。阻塞与未知分别给出全部观测及可续任务口径。claim 和 peer 按还原后的时间戳前移识别刷新，同一观测多舱更新按一次计频率，另统计更新舱数、年龄和间隔。长观测间隙内的多次广播无法逐次恢复。
- 离线模拟读取本地地图和校准数据，不依赖归档。`verify_sim.py` 不加 `--archive` 即可做离线自测。加此选项会对照百局首条观测的原生拓扑。当前匹配 39/39 个默认目标及 44/46 条无向边，120–124 和 124–372 仅在归档中出现。程序不将归档中的边补入 XML 图。

## 第 2 步　离线模拟、循环 PPO 与留出评测

```sh
"$PY" python/sim_env.py
"$PY" python/sim_env.py --mode sector
"$PY" python/test_guard_runtime.py
"$PY" python/ppo_train.py
"$PY" python/ppo_train.py --mode sector --rounds 18 --eval-every 6
"$PY" python/eval_sim.py --batch 192
"$PY" python/eval_sim.py --mode sector --batch 96
python3 python/verify.py
```

`sim_env.py` 每次决策推进 0.25 秒，每局最多 90 秒。角色沿房间图移动，转向、爬梯和过门会暂停，抵达目标舱后可短暂停留。队友位置和意图变更时立即广播，平时追猎者每秒广播一次，普通守军间隔 1.25 秒。访问和预留分别按 24 秒和 5 秒归一化。

- `hunt` 的两名追猎者共享权重，各自保留 64 维记忆，始终保持警戒。
- `sector` 包含 1–3 名精英和 2 名普通守军。和平时按角色巡逻或留守。同舱接敌优先战斗，线索有效期 4 秒，失联后警戒持续 15 秒，亲自接敌的守军继续搜索 45 秒。基础防区在少于 14 舱的地图上为 2 跳，其余为 3 跳。战后搜索可扩大 2 跳。
- `selfplay_env.py` 的 `Arena5v5` 默认保持陪练警戒。自博弈训练每四轮安排一轮 `sparring=False`，覆盖和平、警戒和脱战搜索。N6–7 的模拟步长为 0.25 秒，N8–9 为 0.05 秒。各角色按 0.55 或 0.20 秒的巡逻基准加 ID 偏移调度，允许事件抢占。战斗头一般每 0.25 秒重评。到期时间按模拟步取整。评测时 N6–7 按温度 0.35 采样，N8–9 取最高分。
- 视听线索按角色生成。电台接收和派令分别检查单向通信、双向通信或同舱互见。射击按射手、目标和视线结算，弹药、投掷物和药品有限。受伤、失能、声学、穿透、门和室内移动仍是近似。G2 微调与战术参数评分会加载当前战斗头，神经对手也使用该战斗头。G2 的动作损失只统计实际决策。
- 角色实际尝试过锁门后才能发现它。有绕路时改道，新的寻路确认不可达时禁选目标 30 秒。神经任务连续 2.5 秒移动不足 30 像素、战术任务超过 3.5 秒移动不足 35 像素时取消任务，并禁选 20 秒。开门尝试不会重置计时。检查掩码时同时排除旧目标和战术指令解析后的目的舱，无可选任务时等待。
- `native/eval_arena.py --mode mirror --tier 7` 使用联盟与分离主义者的阵容，传入 `8` 或 `9` 分别使用幽灵或灰熊镜像。运行时用 `--out` 和 `--traj-out` 指定新文件。专服的 `spawn5` 通过 `HumanPrefab.GiveItems` 抽取装备，包含 `DeepBlindBox` 主武器和护甲。探针在放开控制前确认每名队员都有可射击的枪，记录位置、照明、Path 图、真实弹种、枪械配件、弹量、兼容备弹、开局天赋、生命上限、头盔和躯干护具的槽位及耐久。虚拟弹匣读取 `TopIdentifier`。旧开局只在已有的武器和物品列表内匹配 XML。
- `python/verify_sim.py --arena 路径.jsonl` 使用部署权重，按镜像任务的开局和时限复跑，输出逐局结局、时长误差、首次受伤和首次减员误差、耗弹、决策次数和舱室覆盖。受伤和减员按双方相同的 0.5 秒采样点比较，未观察到的事件单独计数。弹匣余量的正向消耗差会漏掉两帧间完成的换弹，是开局枪械耗弹量的下界。新轨迹读取开局快照，旧轨迹缺少几何时使用船文件缓存。高难度阵容需要原生开局。结局和后续帧只在模拟完成后用于核对，开局图与兵种匹配只说明输入还原正确。
- 校准使用训练图的原生轨迹。先用 `python/calibrate_arena.py --traj 路径.jsonl --ema 0.5` 估算每秒伤害、命中、换舱和恢复频率。再用 `verify_sim.py --arena` 生成相同开局的报告，给校准脚本加 `--paired 报告.json`，以接敌时间和归一化生命损失修正武器倍率。两次校准应从同一份旧参数开始，避免重复累计。验证用的轨迹不参与拟合。当前版本为 `arena-ballistics/3`。旧版 `weaponScale` 不兼容，缺少匹配版本时残余倍率为 1。
- `python/ballistics.py` 从启用的物品、NPC、天赋和伤势 XML 读取参数。冻结开局若只记录了 100 点基础生命，按开局天赋计算解除冻结后的生命上限。旧记录缺失天赋时只推断所有候选装备组共有的固定授予项。明确记录的空天赋列表和已调整的生命上限优先。
- 无玩家的神经镜像默认使用简化碰撞，按躯干、无弹丸穿深结算。玩家回放使用完整肢体近似，可在构造 `Arena5v5` 时用 `simple_physics` 指定模式。每发扣弹，散弹逐颗判定，先检查插板再处理护具。单独模拟钝伤、割伤、出血、失血、治疗和暂时倒地，重复倒地不重复奖励。简化碰撞下的每颗弹丸命中率取近战四号 29141–29149 的敌方命中记录与耗弹差分，剔除 GL40 并按散弹弹丸数折算。
- 交战中优先重装主武器。距离很近时重新判断是否用刀，主武器耗尽后按副武器和刀的优先级选择。持枪后退和队友散开受舱壁约束。投掷蓄力期间重新检查队友和目标，成功释放后按弹种处理定时、触发、震撼或烟雾。GL40 的开局已装填弹分别结算直击和破片，计入 `roundsFired`，并单列 `launcherShots`。刀击只计入 `knifeHits`。
- 校准与复查使用同一开局巡逻图。图外存活采样按无舱室、其他潜艇、本船非巡逻舱和未知归属分类，保留原始总数。跨越图外采样不计为巡逻换舱。探针的逐帧生命、命中部位、穿深和舱室归属只供复查。旧轨迹没有归属证据时保留未知。
- 连射、散布、体积碰撞、爆炸落点与遮挡、单池出血和救治仍有近似。未逐帧切换物理模式，未还原武器拾取或 GL40 重新装填。开局相同不保证每次命中和落点相同，验收时需分开报告首伤、首次倒地、整局误差、超时和胜负。无人专服结论不能代替真人联机验收。
- `ppo_train.py` 从 `models/g1_model.json` 热启动，可用 `--init` 更换。默认 CPU 双线程，float32，64 局一批，54 批。每批 GAE、3 个 epoch、每轮 2 个小批，只打乱完整角色序列，按时间递推并移除终止行。Actor 更新整个策略主干，Critic 在融合特征处分离梯度，两组独立学习率和裁剪。分布先列 keep 再列合法新目标，重复目标掩码。训练报告含各层权重变化、吞吐、选优曲线和逐批指标。
- `eval_sim.py` 默认读取对应模式的 `runs/{mode}_best_g1.json`，可传 `--model 路径 --out 报告路径`。冠军、原父版、手写策略和每步清空 GRU 的冠军使用同一战区、队伍大小及种子，固定每步随机抽样量。模型按 binary64 贪心选取。结果给出胜率、仅成功局平均秒数、同舱率、同目标率、平均间隔跳数、交叉覆盖率及逐图计数。防区外比例仅对 sector 有意义。
- 训练与评测均自动校验导出模型。用 `runs/` 内临时目录存放权重和更新了 graphModel 摘要的契约副本，运行原 C# CLI，与独立 Python 参考逐步比对全部节点分数、隐状态、价值、融合层和节点嵌入，要求最大绝对误差小于 `1e-11`。原模型、原契约不改。输出为 `runs/{mode}_{sim,train,eval}.json` 和冠军 JSON，重跑会替换相应结果。

### 自博弈联赛与原生验收

以下命令在训练目录运行，只做检查。留出对照读取当前发布权重，结果输出到终端，种子由调用者指定。

```sh
"$PY" python/test_league.py
"$PY" python/verify_sim.py --frozen-arena 990011 --batch 2
```

- 训练使用 train。候选选择、历史对手评分、Elo 和晋级使用 validation，旧联赛混入留出图的对阵记录单独保存在 legacyMatchups，重新累计选型分数。各代更换评估种子，同一轮的候选和基准共享开局。holdout 只在显式对照时使用。训练、晋级和默认原生校准不再访问留出集。
- 共享 G2 和 CombatHead 微调时，奇数轮从防方学习，偶数轮从攻方学习。对手使用固定旧头。脚本只能作为防方训练对手。两侧都要产生有效更新样本。G2、战斗头和战术评分分别替换攻防一侧。G1 晋级要求各验证图的融合及节点余弦至少 0.90。按有效决策汇总各头翻转率，选点只统计多候选场景，交互头的关门和破障分别检查。任一分支缺样本或超过默认 5% 翻转上限均不通过，可用 --max-g2-flip 配置。
- python/evolve.py --skip-server 只预演。正式运行 python/evolve.py 或 python/selfplay_train.py --promote 时，候选保存在 runs/evolve-代号-随机后缀/ 下。模拟报告中的 promoted 字段是提案，最终结果以同目录 decision.json 为准。只有显式 --deploy 才会更换发布权重、运行 GuardPolicy 测试并构建六个 DLL。
- 专服默认每代取 3 张训练船和 2 个轮换种子。每个开局各测旧组合、新组合、只换守方、只换攻方，以及新旧守方各对同一规则攻方。逐局核对开局参数、权重归属、推理和安全计数。要求没有同帧安全撤销，候选对规则攻方胜场不低于败场。单侧替换、组合双方和守方对规则的胜率下降不得超过 --max-regression，默认 5 个百分点。候选各组超时率不得超过 --max-timeout-rate，默认 50%。全超时、缺组及重复开局都不能通过。
- 通过后使用另一组训练种子采集校准数据。在临时目录拟合，最后写入联赛清单。拒绝、采集异常和拟合失败都保留原清单和校准。普通写入异常恢复原校准并移除本次新增的联赛文件。部署构建失败恢复发布文件。

### 战斗头与原生武器执行

- `combat-head/1` 保留 18 个战斗输入和 6 个动作。训练时只扩展学习方，旧模型仍可作为对手或回退版本。升级保留原来的 GRU 输入、隐藏层和前 6 个输出，新输入列从零开始学习。
- `combat-head/2` 加入当前枪与另一把枪的装填比例、两把枪是否有兼容备用弹药、是否正在用副武器和是否有近战武器。9 个动作包含持枪原地射击、推进、退掩体、投攻击手雷、投烟雾、压制、换枪、空仓换弹和近战。换枪选另一把有弹的枪。两把都空且只有另一把有备用弹药时，换弹动作会选那把枪。
- 已启用神经网络并加载 v2 的 N6 及以上守军在可见交战时接管选武器和换弹。原生 AI 负责装备、装填、瞄准、挥刀和投射。投掷保留友军、障碍、距离、目标可见性和房间冷却检查，v2 不进行无视野的规则开门投雷。丢失目标后保留原有线索与压制限制。玩家回放继续使用记录的开火事件。
- `ddaai neural team0 status` 和 `team1` 对应命令分别提供选择计数 `switchDec/reloadDec/meleeDec/combatFrag/combatSmoke`。执行计数 `switchDone/reloadDone/meleeDone/throwDone` 分别依据装备到手、空仓恢复可发射、挥刀开始、投射物发射或投掷物离手。挥刀和投掷不代表命中。配对报告的 `candidateActions` 只统计候选控制的一方，旧版缺少计数时返回空值。
- 可给 `python/evolve.py` 或 `native/eval_arena.py` 传入 `--server-dll` 指向临时构建。热加载 v2 需要支持该格式的服务端。配对验收和通过后的独立校准核对同一 DLL 的摘要。仅测试可在仓库根目录运行以下命令，`CANDIDATE` 指向训练导出的 JSON 文件。

```sh
trial=$(mktemp -d "$PWD/research/ai-trainer/runs/weapon-test-XXXXXXXX")
bash .Tools/build-csharp.sh "$trial"
python3 research/ai-trainer/native/eval_arena.py --mode mirror \
  --server-dll "$trial/bin/Mac/Server/Deep-Diving-ArmoryServer.dll" \
  --team0-combat "$CANDIDATE" --team1-combat "$CANDIDATE" \
  --out "$trial/mirror.json" --traj-out "$trial/mirror.jsonl"
```

### 玩家回放与真人对局

- 录制保持自愿开启。在游戏中使用 ddaai replay on，使用 ddaai replay save 保存或 ddaai replay off 停止。记录只含本轮临时角色序号。旧记录没有序号的事件归到同一角色。超过 32,768 条事件会标记截断，截断或损坏的记录不能用于评分。
- 训练回放放在 data/player_replays/ 直接下属的 JSONL 文件中。独立验证回放放在其 validation/ 子目录。两组事件序列重复时报错。按时间消费移动、开关门、烟雾和枪声。同一模拟步内的多次射击分别耗弹，命中按步、视线和安全射线结算。跨图只映射可达进度，未记录的同伴按模拟规则行动。因缺少原始弹道和逐帧位置，这类对照只能检验对回放行为的响应。
- vsScripts 只含八种脚本。独立回放逐条和原冠军配对，防方退步超限时拒绝。没有验证记录时 replayEvaluation 为 null，可用 --require-replays 强制要求这一项。训练回放不会自动充作验证记录。
- 可通过 --human-results 指定独立真人实测 JSON。weights 应为该批配对专服报告的完整权重摘要表，pairs 为配对数组，每项包含唯一 id、AI 所在的 aiSide（team0 或 team1），以及 parent 和 candidate 的赢家（team0、team1 或 timeout）。按 AI 所在侧分别检查胜率和超时。数据由实测者提供，程序验证结构和权重匹配，无法验证记录来源。未提供时 liveHumanEvaluation 为 null。

## 第 3 步　隔离专服与原生追猎

在本机 macOS 的训练目录运行。使用已安装的游戏、五个依赖包、.NET SDK、本地 NuGet 缓存、clang、Rosetta 和 sandbox-exec。普通评测不读取历史归档。正式批次和独立安全回归分别运行，第二条命令将回归结果附在同一个 JSON 中。

```sh
python3 -B native/evaluate.py --arm all --workers 3 --g2 on
python3 -B native/verify_safety.py
python3 -B native/evaluate.py --arm ppo --g2 off --map deep_close_combat_3 --seeds 27255 27256 --workers 2 --out runs/native_smoke.json
```

- 默认写入 `runs/native_eval.json`。三组各跑相同的 12 个开局，3 张真船各 4 个种子。默认并发 3，支持 1–4。每个进程独占一套 APFS 写时复制的临时游戏树，在同一宿主里重复加载和卸载世界。冷启动上限 150 秒，单局含加载、布置与卸载默认上限 90 墙钟秒，可用 `--timeout` 调整。进程异常、超时、中断或校验失败会清场，完整批次才替换报告。
- 临时目录只编译 DDA 服务端中间程序集。使用桥接快照的游戏逻辑，`NativeBridge.cs` 取代旧的日志和外部选择器。宿主直接载入 `DedicatedServer.dll`，调用沙盒回合与每帧世界更新。禁用 Steam、网络、UPnP、公开、认证和重启，端口为 0，随机口令只在副本中使用。每帧核对无网络 peer、未启动监听、无真人，退出后核对临时路径、配置、正式服务端 DLL、模型文件及存档元数据。
- `ppo` 和 `parent` 分别读取 `runs/hunt_best_g1.json`、`models/g1_model.json`，均使用独立逐角色 GRU 状态和与离线评测一致的贪心规则，平分优先续行。默认同时启用冻结 G2 的四个头。`handwritten` 使用游戏桥接的原始 route-v6 巡查评分、缓存和原生移动，关闭 G1、G2。三组都不使用旧 G3 抽样、旧意图模型或外部裁判信息。
- 队伍固定为两名 N8 追猎者对一名原生主动 AI。地图、布局、种子、出生舱、偏移、角色模板和布置步骤配对。测试专服在 StartGame 内用指定种子替代系统毫秒值，加载后回读验证，并在布置前重置本地和同步随机源。实例 ID、调度和物理演进仍可不同。历史场景为 `deep_meet_on_the_battleground` 的 27255，出生舱 71 和 40。留出船是 `deep_close_combat_3`。另可显式选择 `deep_contract_room`，本机原船加载时会缺少一个 `ammoreload_machine`，只对这张船加载期这一条精确报错计入 `missingItem`，不纳入默认对照。
- 从解除布置锁后的首帧开始计时。每一世界帧核查一次，猎物死亡或失能且最后攻击者为两名追猎者之一计胜，其他死亡、两名追猎者均死亡或 5400 帧超时计负。每秒 60 帧。报告保留逐局终点、出生坐标和角色 ID。`coLocated` 为首次与存活追猎者同舱帧，仅供对照，不参与判胜。平均抓获时间仅计算成功局。
- `newTasks` 是有合法候选的全新巡查任务，`issuedTasks` 是其中至少一次原生移动调用成功返回的任务。`moveCommands` 统计巡查移动的实际调用次数，含续行和到舱后的收尾。已发任务进入目标 Hull 计一次到舱，实际进入目标舱且与绑定 WayPoint 相距不超过 70 游戏单位计一次到点。`sameGoalRate` 以两人均有有效目标的帧为分母，`sameRoomRate` 以两人均存活并处于舱内的帧为分母。分母为零时记 null。各图和合计都按原始计数汇总。
- `preUrgentSkipped` 按角色每次已知紧急而跳过的职责决策计数。`sameFrameSafetyYield` 按提交帧即因 safety 结束的新任务计数。两者分母不同。独立回归只从 Git 读取修复前的 GuardController，其他桥接代码相同。普通评测不编译 SafetyFixture。独立回归在前 180 帧将两个角色已有的 AIObjectiveFindSafety 优先级设为最高，并在进入控制器前验证原生管理器已选中该目标，随后正常运行 180 帧。该回归不计入胜率和吞吐。也可用 `--before` 运行普通旧版对照。

### 首批结果（DedicatedServer 1.15.38.1）

2026-12-16 用默认参数完成 36 局。三组 12 对出生坐标一致（精确到 0.1 单位），实体 ID 存在差异。总墙钟 338.05 秒，含编译、复制、启动和清场，折合每小时 383.4 局。PPO 7/12、冻结父版 8/12、手写巡查 6/12。PPO 和父版只在 `deep_close_combat_4` 的 27258 一组出现胜负差异，样本不足以确定排名。

PPO 在留出船 `deep_close_combat_3` 胜 4/4，平均抓获 32.88 秒。离线同船胜 192/192，平均 5.54 秒。原生 `deep_close_combat_4` 上 PPO 发出 89 个新任务，80 个到期，0 个到舱，30,410 次已发任务采样中有 30,283 次路径标记不可达。首批记录只有路径执行状态。下一节用原生寻路跟踪定位具体门和航点。三组共 5 场胜局未出现同舱，另有 3 场同舱未胜。图上接触和引擎终点不同，且原生只包含一艘离线留出船，不用全体留出胜率直接估算原生损失。

普通 36 局共拦下 127 次已知紧急状态，865 个新任务中 858 个实际发出，0 个同帧安全撤销。独立 360 帧回归使用历史 27255 开局和冻结父版加 G2。旧控制器提交 361 个任务，358 个被同帧安全撤销，3 个实发。修复后门禁跳过 358 次，提交 3 个并全部实发，同帧安全撤销为 0。该回归只检验已知紧急状态，不估计自然触发频率。

## 第 4 步　锁门、换路与原生复测

在训练目录运行。下列命令使用 `runs/pre_lock/hunt_best_g1.json` 中备份的第 3 步冠军（SHA-256 前缀 `90e0d361`）。`runs/` 由 Git 忽略，复现实验前须保留上轮权重、训练报告和 `native_eval.json`。本轮输出单独的 `native_reroute.json`。重复训练会替换当前的 `hunt_best_g1.json` 和 `hunt_train.json`。

```sh
PY=.venv/bin/python
OLD=runs/pre_lock/hunt_best_g1.json
"$PY" python/ppo_train.py --mode hunt --init "$OLD" --rounds 54 --eval-every 9 --eval-batch 128 --actor-lr .0004
"$PY" python/eval_sim.py --batch 192 --previous "$OLD"
"$PY" python/eval_sim.py --batch 192 --previous "$OLD" --lock-rate 0 --out runs/hunt_unlocked_eval.json
"$PY" python/verify_sim.py

trace_old() {
    python3 -B native/evaluate.py --arm ppo --map deep_close_combat_4 --seeds 27256 27258 \
        --workers 1 --paths --ppo-model "$OLD" "$@"
}
trace_old --no-replan --out runs/native_paths_before.json
trace_old --no-replan --g2 off --out runs/native_paths_no_g2.json
trace_old --out runs/native_paths_old_fixed.json
python3 -B native/survey.py deep_close_combat_4 deep_close_combat_3 deep_meet_on_the_battleground deep_contract_room
python3 -B native/survey.py deep_frozen_armory deep_103_shipyard deep_farport_shipyard-fl
python3 -B native/evaluate.py --arm all --workers 3 --per-process 6 --g2 on \
    --maps deep_close_combat_4 deep_close_combat_3 deep_meet_on_the_battleground \
    --seeds 27255 27256 27257 27258 27259 27260 --out runs/native_reroute.json
python3 -B native/verify_safety.py --report native_reroute.json
python3 -B native/verify_reroute.py
```

### 诊断范围与门禁证据

`--paths` 才会编译 `PathDiagnostics.cs`。在追猎者实际发出巡查移动时，按角色、起始舱、任务舱、绑定点和原生起终航点统计 A* 调用。首次失败按角色、起始舱和起点记录搜索结束时已展开的航点、边界节点状态和原生代价判定。`requests` 计巡查调用，`searches` 只计进入航点版 FindPath 的真实搜索，`unreachableSamples/pathSamples` 计已发任务反复观察到的路径状态。引擎可在两次搜索间保留上个目标的路径，三种分母不能混用。诊断中的阵营、房间、门状态和搜索边界均不进入策略。

- 旧冠军在 27256 从舱 158 选择 114@49 和 142@272。原生从航点 55 搜向 48 和 272，已展开舱 115、158、179、381。边 58→333 被拒。27258 从舱 114 选 158@57、115@7、381@40，原生从 50 搜向 57、7、40。已展开舱 114、142、154、155、157、450、486，边 44→333 被拒。
- 333 连接 Gap 242 和门 122（地图 rect 为 `-302,198,24,208`）。门关闭、可交互，无内置按钮、无 toggle 或 set_state 接线，无可用控制器。HasAccess 和 CanAccessDoor 均为假。航点可通行、连线没有障碍，但单点代价为 null，搜索状态为 -1。27258 还拒绝了 448→449（梯 132，Gap 576，舱盖 559），449 只有一个邻居。121 有右侧按钮 589，两个出发方向的过滤结果不同。436 的 432、433 两按钮可用。
- 原选择器两局 323 次搜索全部失败，1,407 次有 blocked 反馈的决策全部保留任务。关闭 G2 更换落点，326 次搜索仍全部失败。同一旧权重启用换路后，两局成功搜索 79 和 51 次，到舱 52 和 6 次，均超时。27256 后段出现 158→486 的成功路径。证据限于各次搜索时的通行状态，不能据此断言 122 整局永久关闭。
- `survey.py` 在每张船的一个开局中取一名追猎者的首次原生图快照，最多推进 120 帧，不计胜负。`native_reroute_checks.json` 汇集拒绝门的 ID、位置、间隙、航点、输入连线及按钮。CanAccessDoor 为假和有按钮但当前方位过滤失败分别记录。Contract 缺 1 个物件，Farport 缺 8 个，后者仅在独立门禁抽查加载阶段允许四种已知缺件报错。两图均未进入 54 局正式样本。

### 换路和训练

- PPO 和冻结父版共用执行侧处理。仅当一次实际 Seek 使 CurrentPath 换成新的 Unreachable 实例，才在该角色的本局记忆中冷却该目标 30 秒。选择时保留原合法序列、网络输入和打分。优先排除冷却目标及其 keep，全部受阻时先重试最早到期者，找到可达路径即解除对应冷却。到舱收尾、原生安全和手写巡查不走这道筛选。`failedSearches` 统计 G1 调用中实际换入的失败路径，`blockedReplans` 统计因冷却放弃续行的次数。`blockedDecisions` 和 `blockedKeeps` 按决策时可见的原生缓存状态计数，可能包含上个目标的缓存。
- hunt 用独立随机流以 50% 概率整局封闭一条双向边。猎物也不能穿越该边。每个追猎者实际尝试时才收到 blocked，下一步可沿绕行路径继续。断开时继续尝试不前进，重复受阻有额外惩罚。优先排除 30 秒内失败过的新目标，保留 keep 供策略学习。锁边位置、替代路线表和对手位置不进入 G1，原始图、64 维 GRU 及地图切分不变。此处是随机整局封边的压力测试，原生门还可能随方向和时间改变。
- 从旧冠军热启动，验证集选第 36 轮。4 艘留出船的 6 个区域共 1,152 局，混合锁门场景新版胜 915、旧版 931、冻结父版 830、手写 888。关闭永久锁边后依次为 983、998、892、950。C# 最大绝对误差 `6.44e-15`。新版在两套留出评测中均低于旧冠军。

### 54 局原生对照（DedicatedServer 1.15.38.1）

三张船各 6 个种子，开局配置逐组相同。17 组落稳坐标按 0.1 单位记录完全一致。Close 4 的 27255 中，猎物纵坐标在 PPO、手写为 94897.2，父版为 94897.3。引擎并非完全确定，重复种子仍可能出现不同终点。下表按每组 18 局统计，耗时只算胜局。三进程并行，每个进程完成 6 局后退出，包含编译和清场的总墙钟为 497.96 秒，每小时 390.4 局。9 个进程退出码均为 0。

| 方案 | Close 4 | Close 3 | Meet | 胜局 | 抓获秒 | 同目标 | 同舱 | 实发/新任务 | 到舱/到点 | 不可达采样 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 重训 PPO | 3/6 | 4/6 | 3/6 | 10/18 | 36.84 | 7.22% | 44.99% | 987/995 | 429/222 | 16.14% |
| 冻结父版 | 4/6 | 4/6 | 6/6 | 14/18 | 42.67 | 7.86% | 37.68% | 643/648 | 279/210 | 11.09% |
| 手写 | 3/6 | 4/6 | 5/6 | 12/18 | 26.98 | 9.05% | 32.46% | 272/274 | 60/5 | 48.89% |

仅比较首轮相同的 4 个种子，Close 4 的 PPO 不可达采样从 30,283/30,410（99.58%）降至 7,153/17,441（41.01%），到舱/到点从 0/0 增至 87/54，胜局从 1 增至 2。冻结父版从 93.01% 降至 17.84%，手写从 73.22% 升至 80.92%。三图相同的 12 个开局合计，PPO 仍为 7 胜，父版从 8 增至 10 胜，手写从 6 增至 8 胜。整批同帧安全撤销和前置紧急跳过均为 0。另做 360 帧独立紧急回归，旧控制器同帧撤销 358 次，当前控制器前置跳过 358 次，同帧撤销 0 次，3 个新任务全部实发。

PPO 在 Meet 的 27255、27258、27260 各到舱 50、21、23 次，均未与对手同舱且超时。任务到舱数包含重复到访，不能视作独立舱室覆盖或抓获。此轮 PPO 总计换目标 361 次（reassigned），父版 177 次。两者都用了相同冷却规则，旧权重单独对照只有 2 局，无法把胜负变化归给重训或门禁中的一项。
