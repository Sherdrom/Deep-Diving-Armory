# N7 移动意图与提前中断

使用旧联赛第 78 代的六动作战斗头。原冠军没有 `movementIntent` 字段，仍按原路径决策。实验模型在原 JSON 顶层附加可选的 `movement-intent/1` 配置，包含模式和系数。通用 `CombatHead.restore` 严格校验规范格式，会拒绝这两份扩展 JSON。请用此处的实验入口和包含对应实现的临时 DLL。没有替换嵌入资源、注册联赛模型或启用默认开关。

## 规则和训练

- 每个角色独立记录当前可见目标和已采用的移动动作。窗口包含首拍。无 `window` 字段或值为 4 时最多 1 秒，值为 8 时最多 2 秒。年龄特征为已执行拍数除以 3 或 7。连续重复同一建议不会续期。无视野、换目标、旧动作不可用、投掷、压制、无有效建议和避险会打断。模拟器使用本舱火灾、破损、水位、受震、逃离状态和角色可行动条件。实机使用原生紧急目标、环境、手雷和感知避险检查。原生武器、投掷安全、掩体和移动执行保持优先。
- 在窗口内且同目标可见时，仅当新旧都是合法移动动作且不同，才有二元选择。学习模式按 sigmoid 概率采纳新建议并重新计时，否则沿用旧动作。使用自身状态、受火、可见目标距离及是否跨舱、烟雾、窗口年龄和新旧动作。两端通过同一角色与战斗时刻生成独立门控抽样。初始偏置为 −3，其余系数为零，初始提前中断概率约 4.74%。固定模式始终保留，学习模式从接近固定策略的可探索状态开始。
- 用 9 张训练图做 6 次 Adam 更新，每次 3 张图、攻守各 24 局。只更新 15 个门控参数。沿用 CombatCredit、胜负有序的回报修正和时间折扣，使用按当步实际采样概率计算的 Bernoulli 策略梯度。结局只用于训练回报。原六动作仍按 N7 推理采样。主图、矿场和正式留出集均不参与训练。
- 先写种子与预算，再锁定最后一步候选、训练记录与代码摘要。每轮验收用两批新开局，每批三图，每图 8 组各 24 局。每组旧冠军镜像只跑一次，其余模式各只换一侧、分别攻守。首轮测固定和学习 1 秒，共 5,760 局。第二轮保持训练算法、初始参数、训练种子和预算，测固定和学习 2 秒，并加上首轮固定 1 秒的同开局对照，共 8,064 局。两轮使用不同的验收开局。延长窗口的直接效果只比较第二轮内两种固定窗口。没有对比两种学习门在同一批开局的效果。
- 分别判断每轮固定和学习策略相对旧冠军的攻守等权胜率是否提升至少 3 个百分点。学习与固定的直接差值另列，不据此重新选型。通过门槛与区间是否跨零分别报告。第二轮中 `fixed1s` 是 1 秒对照，`fixed` 和 `learned` 都是 2 秒。
- 报告按地图和批次分层，以种子为单位对 24 局及攻守一起配对重采样 20,000 次。区间为描述性 95% 百分位区间。旧冠军总表采用两个角色视角，实际只跑 1,152 局。每个候选跑 2,304 局。`sameTarget` 统计与上一拍面对同一可见目标且有多选的决策，`switches` 为其中改选的次数。它不等同于真实位移变化。`choices` 仅统计门可选的时刻，等于 `heldChanges + early`。`kept` 还包括新旧建议相同的保持拍。`forced` 为提前强制打断，各原因计数可重叠。`changedVsInit` 在同一访问状态与抽样数下比较训练后与初始化门。
- 游戏只在 N7 且加载扩展模型时启用。6 局隔离专服仅检查学习模式双方推理、真实保持、提前中断、强制打断与安全，不使用胜负选型。专服使用已有的三图门检配置，近战图为四号，战场相逢上限 180 秒，与离线验收的近战二号和统一 120 秒不同。

## 复现

以下命令从仓库根目录复现第二轮，依赖相同的冻结输入、训练虚拟环境、已缓存的构建依赖和本地游戏。每次用空目录。训练启动前检查源目录中的冻结摘要。临时构建输出到指定目录，避免写入游戏部署目录。

```sh
cd research/ai-trainer/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=../.venv/bin/python
SRC=../runs/guard-overnight-RJ0FlhCd/through80
D=$(mktemp -d "$PWD/../runs/guard-intent-XXXXXXXX")
"$PY" -m unittest discover
"$PY" -u intent_experiment.py train "$D" --source "$SRC"
"$PY" -u intent_experiment.py evaluate "$D" --source "$SRC"
"$PY" intent_report.py "$D"
printf '%s\n' '<configuration><packageSources><clear/></packageSources></configuration>' > "$D/NuGet.Config"
dotnet build ../../../.UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj -c Release --artifacts-path "$D/unit" \
  -p:RestoreConfigFile="$D/NuGet.Config" -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false
DOTNET_ROLL_FORWARD=Major dotnet "$D/unit/bin/GuardPolicy.Tests/release/GuardPolicy.Tests.dll"
dotnet build ../../../.AssemblyCSharpSource/DDACsSource/ServerProject/MacServer.csproj -c Release -m:1 \
  --artifacts-path "$D/obj-tmp" -p:ModDeployDir="$D/scratch" -p:RestoreConfigFile="$D/NuGet.Config" \
  -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false
"$PY" -u intent_experiment.py native "$D" --source "$SRC" \
  --server-dll "$D/scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
```

`plan.json`、`locked.json` 和 `training.json` 保存计划、锁定摘要和每步梯度。每个开局组原始记录在 `results.jsonl`，`report.json` 保存各模式及相互差值，`native.json`、`safety.json` 保存专服明细与检查。完整训练脚本和冻结源数据参与校验，改动后应使用新的实验目录。

## 只读复核本地记录

首轮和第二轮各自保留了当时的 Python 入口、门控、报告计算、C# 修改文件、测试和临时 DLL。以下命令从上述 `python` 工作目录执行，按原始分组记录复算报告和优化器步骤，不会开新对局。若需复现实验的首轮训练，用首轮 `source/` 下同名 Python 脚本替换以上实验入口，仍传入新的空目录。完整对照的专服环节使用相应轮次的临时 DLL。

```sh
for run in ../runs/guard-intent-rIqtaGLX ../runs/guard-intent8-ySoBGtAr; do
  (cd "$run" && shasum -a 256 -c evidence.sha)
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 ../.venv/bin/python "$run/source/check.py"
done
```
