# 第四阶段 · 隔离多策略联赛

## 可复核范围

从第一阶段通过的学习 2 秒模型起步，战斗模型原始文件 SHA-256 为 `42642a63d2be96bd9ac1a0bdb00ef06c9cd229f5a4c9e7eef214b0a986827224`。模拟器、地图、校准、战斗头六个输出、G1、G2、指挥和战术均冻结。挑战者只更改意图门权重。战斗提议和中断均按原 N7 推理，训练和验收用同一执行路径。视野、危险、动作合法性、特殊动作优先和 8 拍上限保留。任何对局都不把比分、对手标签、未来结局或全局真值输入执行模型。

联赛目录在 `runs/guard-league-3a2hEC22`。原始实验按训练、选择、验收和临时专服分段写入，一次性标记不清除。前三阶段、旧采样日志、原联赛和原生引用库是本地依赖。原联赛和部署 DLL 从未作为写入目的地。

| 名称 | 指挥 / G2 / 战斗代数 | 意图 | 用途 |
| --- | --- | --- | --- |
| base | 75 / 76 / 78 | 第一阶段学习 2 秒 | 初始模型、单侧基线 |
| g78 | 75 / 76 / 78 | 原版无门 | 核心对手、验收 |
| archive42 | 48 / 42 / 42 | 原版无门 | 历史模块组合、核心对手、验收 |
| pressure | 75 / 76 / 第二阶段失败候选 | 学习 2 秒 | 前压压力测试，仅训练与开发 |
| reserve | 62 / 64 / 64，守位偏置加 0.25 | 固定 1 秒 | 本阶段训练、开发、针对性选型未交手的完整组合，仅验收 |
| snap1…4 | 75 / 76 / 78 | 本轮胜出变体 | 冻结快照，前三轮的快照参与后续实战 |

历史组合没有对应整队冠军的含义，留出只指本阶段的组合。所有阵容共享冻结的守方 75 代、攻方 70 代 G1 和 78 代战术。仅防守方有指挥。双方各自恢复 G2、战斗头、循环记忆、意图状态并独立推进。原始对局的 teams 按守、攻顺序，side 表示被替换侧。route 中模块摘要以规范 JSON 计算。baseline 字段为第一阶段原始文件摘要，两者的空白格式可能不同。trace 对实际接收的战斗动作、有效点位和新命令目标作顺序摘要，用于比较行为差异。回合一旦分叉，后续输入也可能不同。

## 冻结协议

- 历史检查沿用前三阶段 1,536 组种子和开局指纹，另查旧训练日志与历史采样。缺少指纹的旧日志只按保留的配置、代号和轮次复算种子。训练图等价探针为 `deep_raate_fight#0`、种子 1001340341，攻守各 24 局，排除在所有正式开局之外。
- 训练 4 轮。每轮 6 个独立开局组，每组父代和正负两个变体各打攻守两侧，每侧 24 局，共 864 局。首轮每个核心对手两组。之后各核心对手一组、上轮冻结快照一组、上轮保留策略成绩最差的两个对手与地图组合各一组新开局。每个目标组计双倍权重。按 3×胜数减负数升序排弱点，同分依次取胜数少、顺序早的组。若同一组合占多个配额，继续按不同开局组分别记录。
- 每轮围绕当前保留策略对意图参数作正反方向搜索。四个方向分别侧重守位与推进、受火时的掩护、跨房间距离、装填与恢复。上轮最弱两组的超时比例减 0.5 后，分别乘 0.75、0.6 和 −0.6，叠加到偏置、新推进和旧推进方向。首轮取中性。逐项裁剪在初始模型 ±1.5。各轮计划保留原始坐标、对手、权重摘要和弱点得分。目标组同时改变搜索权重和下一次实际采样。
- 训练变体按加权 3×胜数减负数、加权胜数和正方向优先选出。固定开发集覆盖所有 9 张训练图，每图 1 组，两侧共 432 局，每个核心对手三图。开发图对手相对常规训练错开一位。基线和每轮最优变体在同组回测。训练分必须胜过父代，开发总胜数必须增加、负数不增加，且各核心对手相对初始与当前保留者均不能少赢超过 3 局。失败时保留父代，失败快照仍可作陪练。开发结果重复用于晋级，不能估计最终效果。
- 锁定最后一次晋级者。如果全程没有晋级，按开发胜数最多、负数最少和较早轮次选一个诊断挑战者。整个选择过程在打开主图前由原始对局重算。验收时不能换人、补局、改阈值。
- 两批 × 3 主图 × 4 新开局 × 24 局 × 攻守 × 3 个固定对手，每臂 3,456 局。双方各 5 人、N7、120 秒。每组开局在两臂、三个对手和两个角色之间共享。每批、各对手、各图共 8 项边际胜率差都必须严格为正。报告 144 个边际和交叉分组。按批次和地图分层，每层 4 个开局组整组有放回抽样 20,000 次，保留组内 24 局、角色和对手间相关性。百分位区间只描述不确定性，未作多重比较校正，单层样本少。专服胜负不影响选择或判定。
- 超时依次按从未目视、接敌后任一侧剩余不超过 2 人、其他接敌僵持分类。点位按真实命令派发后掩码记有效选择和提交，追踪到达要求跨房间且到达原槽位。改派、重选、接敌等都能中止追踪，未记到到达不代表没有移动。未修改 G2 或延长任务。

## 只读复核

在仓库根目录开始。以下命令不启动比赛、优化器和专服。

```sh
cd research/ai-trainer/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=../.venv/bin/python
D="$PWD/../runs/guard-league-3a2hEC22"
(cd "$D" && shasum -a 256 -c evidence.sha)
"$PY" league_run.py verify "$D"
"$PY" league_report.py "$D" --check
```

`history.json` 和 `plan.json` 对应登记。每轮 `round-N-plan.json` 保留赛前配额与搜索参数，`train-snapN.jsonl` 和 `dev-*.jsonl` 保留逐局记录，`round-N.json` 给出决策。晋级以 `selection.json` 为准，`locked.json` 绑定全部训练文件。`opened.json` 绑定验收开局和锁，`results.jsonl` 为原始验收记录，`report.json` 包含全分组。`native.json` 和 `safety.json` 只用于原生功能与安全。

## 从头复现

沿用上述工作目录和虚拟环境。只在新目录复现。需要本机原生游戏、缓存的 .NET 引用和相同的历史输入。完整复现会产生新对局。等价探针单独使用训练图，不参与选型。若宿主禁止嵌套沙箱，在允许的宿主环境执行最后的专服步骤并保留专服内部隔离。

```sh
set -e
D=$(mktemp -d "$PWD/../runs/guard-league-XXXXXXXX")
"$PY" -m unittest discover
"$PY" league_probe.py > "$D/equivalence.log"
"$PY" league_plan.py "$D"
"$PY" -u league_run.py train "$D"
"$PY" league_run.py selection "$D"
"$PY" -u league_run.py evaluate "$D"
export NUGET_PACKAGES="$HOME/.nuget/packages" DOTNET_CLI_HOME="$D/dotnet" DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_ROLL_FORWARD=Major
printf '%s\n' '<configuration><packageSources><clear/></packageSources></configuration>' > "$D/NuGet.Config"
dotnet build ../../../.UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj -c Release --artifacts-path "$D/unit" \
  -p:RestoreConfigFile="$D/NuGet.Config" -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/unit-build.log" 2>&1
dotnet "$D/unit/bin/GuardPolicy.Tests/release/GuardPolicy.Tests.dll" > "$D/csharp-tests.log" 2>&1
tail -4 "$D/csharp-tests.log"
dotnet build ../../../.AssemblyCSharpSource/DDACsSource/ServerProject/MacServer.csproj -c Release -m:1 \
  --artifacts-path "$D/obj-tmp" -p:ModDeployDir="$D/scratch" -p:RestoreConfigFile="$D/NuGet.Config" \
  -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/scratch-build.log" 2>&1
tail -5 "$D/scratch-build.log"
shasum -a 256 "$D/scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
"$PY" -u league_run.py native "$D" --workers 6 --server-dll "$D/scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
"$PY" league_run.py verify "$D"
"$PY" league_report.py "$D"
```
