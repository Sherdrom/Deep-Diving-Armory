# 第三阶段 · 指挥、空间选点和战斗联合训练

## 模型和边界

沿用第 78 代联赛组合，单侧接入第一阶段学习 2 秒战斗模型。启动时核对第一阶段权重、联赛及冻结输入摘要。第二阶段只复用采样、分析工具和历史开局集合，没有加载其失败候选参数。对手始终保留原指挥、原 G2 和无延续门的六动作模型。选择进攻方时防守方指挥不变。双方训练共用一个空间评分层和一个战斗输出层，单局内仅被替换一侧使用候选，各网络独立装载。例外是专服安全检查，双方均使用候选 G2 和战斗头。

只训练指挥最后一层、G2 空间评分的 16 个权重和战斗六动作最后一层。导出 `command.json`、`space.json`、`combat.json`。后者使用第一阶段扩展接口，原版通用恢复函数不能直接读取带移动意图的 JSON。没有更改模型结构、推理阈值、游戏优先级、模拟器实现或部署文件。C# 仅增加分队遥测。没有触碰正式留出集和矿场。

## 采样与执行

1. 防守指挥先按环境时序计算本拍会释放的旧命令和 0.75 秒空档。排除即时见敌强制集结、队长失能、未到巡逻或指挥时机、没有不同指派结果的时刻。对四个指令事先分别调用原接收者与目的地规则，包含探路者标记。抽到合法等待仍计入样本。派发后核对新接令者、目标房间、监视目标和探路标记。训练按温度 0.12 在四指令上探索，开发、验收按原生首个最大值决定。
2. 在研究子类的 `_store_g2` 接口中按本拍指派后的 `patrol_due` 取样。排除新接令者、目标无效或处于重试期、同室停留、沿用原任务、少于两个合法点位的情况。仅在训练时从合法最高两项按温度 0.095 探索，保存当时的两个隐藏向量之差和抽样概率。开发、验收按完整合法集合取首个最大值。其余 G2 头保持原权重与阈值。逐项核对下发槽位和实际提交的房间。提交只表明写入任务及选点，尚不能说明角色已经抵达。
3. 只有后续跨房间且位置槽位与原任务同时匹配才算追踪到达。相同房间换点、下一次选房、失去目标、遇敌、被命令接管等都可能结束原追踪。沿用同一个目标和点位不会重置追踪。若同一目的房间后来又选了新点，之后到达新点不归给旧选择。原生另有可达性、内部点位和数量检查，只有新任务会重新选点。模拟器沿用已有的巡逻时钟和位置逻辑。追踪结果不能外推为实机到点率。
4. 复用第二阶段战斗采样的修正版。只记录采样前窗口为空或已到期、本局进行中且有至少两个合法动作的自由选择。训练时用 N7 温度 0.35 和相对分数下限 −20 抽样，核对意图处理后与模拟器实际接收的动作。其余时刻及整局验收使用原生抽样。保持第一阶段 2 秒门、强制中断和武器优先级。每步投影约束在当批状态上相对第一阶段的平均总变差距离不超过 0.04，平均守位概率不低于原来的 80%。它是样本分布上的限制，未对每个状态作保证。

## 信用分配和选型

训练图为 9 张，每步 3 图、每图双方各 32 局。共 9 步，依次于第 1、2、3 步启用指挥、空间与战斗，随后同时更新。高层和低层的探索随机数独立。以第 78 代为对手，分别对攻守采样。空间与战斗损失各按攻守等权，指挥只用防守方。没有模仿学习。

独立 Team Critic 为 18 → 48 → 24 → 1 的训练专用网络，观察时钟、侧别及双方当前可战人数、血量、历史最低血量、目视、接触、弹药、指令与连接状态。只为价值估计提供中心化观察，执行策略沿用当时合法输入。回报为胜 +1 并加最多 0.2 的快速获胜奖励、超时 0、负 −1，再加双方历史最低血量差的势函数变化。该项绝对值最多 0.4，不会逆转胜负顺序。

按实际决策时刻取样，指挥、空间、战斗分别看 9、4、2 秒窗口。优势由 45% 整局剩余回报与 55% 窗口进展加窗口末价值组成，再减决策时价值。到终局不再自举。先使用此前批次的价值估计更新策略，再用每秒仍在场的团队状态拟合真实剩余回报。第一步初始价值为零。每步固定原优化器、样本和自举目标，另算只去掉决策时价值基线的参数差。这一对照仅诊断更新，未做独立多轮消融训练。Critic 不导出。

训练图开发集每种策略 432 局，按胜局最多、超时最少、较早步优先，从第 3、6、9 步中锁一个候选。训练图消融只在锁定后进行。主图两批独立开局，每批 3 图、每图 8 组 × 24 局，每种策略攻守各半，共 2,304 局。对同一开局的两个角色和 24 局一并重采样，按批次和地图分层，配对区间取 20,000 次自助抽样的百分位数。稳定提升按两批各自胜局严格增加判定。合并 95% 区间下界大于零单独报告。

## 只读核验

从仓库根目录开始，使用相同虚拟环境、冻结输入和先前的三个实验目录。以下命令不生成任何对局。

```sh
cd research/ai-trainer/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=../.venv/bin/python
D=../runs/guard-team-843tyqWF
(cd "$D" && shasum -a 256 -c evidence.sha)
"$PY" team_audit.py "$D"
```

## 完整复现

沿用上面的工作目录与环境。以下命令会训练和运行比赛，只使用新目录。需要本机已缓存的引用包、.NET 和原生游戏。专服使用独立沙箱，若宿主禁止嵌套，需要在宿主允许的环境运行专服命令并保留其内部隔离。

```sh
set -e
D=$(mktemp -d "$PWD/../runs/guard-team-XXXXXXXX")
"$PY" -m unittest discover
"$PY" team_plan.py "$D"
"$PY" -u team_data.py "$D"
"$PY" -u team_train.py "$D"
"$PY" -u team_report.py evaluate "$D"
"$PY" -u team_probe.py "$D"
export NUGET_PACKAGES="$HOME/.nuget/packages" DOTNET_CLI_HOME="$D/dotnet" DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_ROLL_FORWARD=Major
printf '%s\n' '<configuration><packageSources><clear/></packageSources></configuration>' > "$D/NuGet.Config"
dotnet build ../../../.UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj -c Release --artifacts-path "$D/unit" \
  -p:RestoreConfigFile="$D/NuGet.Config" -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/unit-build.log" 2>&1
dotnet "$D/unit/bin/GuardPolicy.Tests/release/GuardPolicy.Tests.dll" > "$D/csharp-tests.log" 2>&1
tail -4 "$D/csharp-tests.log"
dotnet build ../../../.AssemblyCSharpSource/DDACsSource/ServerProject/MacServer.csproj -c Release -m:1 \
  --artifacts-path "$D/obj-tmp" -p:ModDeployDir="$D/scratch" -p:RestoreConfigFile="$D/NuGet.Config" \
  -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/scratch-build.log" 2>&1
tail -4 "$D/scratch-build.log"
"$PY" -u team_report.py native "$D" --server-dll "$D/scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
"$PY" team_audit.py "$D" --save
```

`step-*.json` 和 `step-*.npz` 分别记录每步的对局以及团队状态、决策时刻、抽样概率与动作。报告和训练记录可以独立复算。原生门检使用现有三图安全配置，近战为四号图，战场相逢上限 180 秒。以权重摘要、模块挂载状态、实际推理、意图打断和安全计数为准，专服胜负不参与选型。
