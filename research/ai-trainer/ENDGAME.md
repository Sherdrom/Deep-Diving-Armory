# 第二阶段 · 战斗价值估计和残局训练

实验入口独立于旧联赛与第一阶段。训练、开发只用 9 张训练图。主图留给最终整局对照，矿场和正式留出集都不使用。对手始终是旧联赛第 78 代冠军。被替换的一方从第一阶段学习 2 秒模型出发。保留原 2 秒门、原生武器处理、合法动作、优先级和强制打断，只更新六动作最后一层的 198 个参数。导出的候选仅改变原扩展 JSON 的 `layers.logits`，使用支持 `movementIntent` 的临时 DLL。通用 `CombatHead.restore` 只能读取去掉扩展后按规范序列化的六动作部分。

## 训练语义

- `endgame_plan.py` 先核对冻结文件、冠军及第一阶段模型，再写下 12 步计划、独立种子组、开发集选择及验收标准。训练每步 3 图、攻守各 48 局。第 4、8、12 步各自与基线比较同一组训练图开发开局。优先选择胜局不少于基线者，再最大化「2 × 净增胜局 − 净增超时局」，同分用较早步。无论开发结果如何都只锁一个候选。
- `endgame_rollout.py` 在采样前检查角色的意图年龄。只在无有效窗口或窗口已到期、本局仍进行且至少两个动作合法时收样。潜在保持窗口整段排除，即使刚好发生提前打断、换目标或投掷，也不事后补样。训练自由决策使用独立随机数，按 N7 的遮罩、0.35 温度和相对分数下限 −20 采样，保存旧分布和实际选项。其余时刻及整局验收沿用原生散列抽样。
- 每组正常整局在第 60、90 秒检查一次。在双方都还有可战成员、至少一方剩 1–2 人且已经见敌时，同一局只取首次满足条件的快照。复制整个向量环境及其随机数、时钟、弹药、冷却、双方 GRU、意图、采样器、首次见敌和历史最低血量，恢复队长和小队共享的数组视图。保留所有并行槽位以复现随机数消耗，只给选中槽位的自由决策换一条独立采样流。分支重算到原来的 120 秒上限，结束局和陪跑槽位不进入分支样本。原后缀重放比较每拍双方动作及关键状态摘要，抽查第一步全部任务和后续每步轮换一个任务。并行游戏共用模拟器随机流，配对统计按整组重采样。
- 每次实际选择使用剩余过程的蒙特卡洛回报。胜局得 3 加结束时剩余时间比例，超时 −1，败局 −2。再加敌方历史最低血量的后续降幅 × 0.55，减己方降幅 × 0.23，减剩余实际用时占整局上限的比例 × 0.10。血量按原五人归一，治疗或复活不能重复记功。任意选择的胜局回报至少 2.67，超时在 [−1.33, −0.45]，败局至多 −1.45。
- `endgame_train.py` 的训练专用 Critic 为 58 → 64 → 32 → 1 的独立网络。输入含冻结战斗隐藏向量、当拍局部观察、双方当前可战人数、血量及历史最低血量、时钟和己方侧别。后八项只在训练时提供给 Critic。Actor 的隐藏层和输入仍用原接口，没有终局信息、裁判统计或新增特征。Critic 零输出起步，先以此前批次的价值估计计算优势，再拟合本批真实回报，每步 24 次 Adam 更新。没有导出价值网络。
- Actor 按整局和残局、进攻和防守四组等权，以优势加权，进行 3 次 PPO 裁剪更新，加入相对于第一阶段的 KL 惩罚。记录单步去掉 Critic、只保留整局样本的对照，固定相同的起始参数和优化器状态。它们用于解释梯度与动作分布变化，没有各自做完整训练和整局验收。
- `endgame_report.py` 核验开发选择、模型、源码、历史开局及输入摘要。两批新开局，每批 3 图、每图 8 组、每组 24 局，每种策略只换攻方或只换守方，N7、5v5、120 秒。按批和地图分层，使用 20,000 次配对自助抽样，组内 24 局和两个角色一起保留。统计差值均为候选减第一阶段，胜率的分母含超时。整局超时率至少下降 5 个百分点且胜率不降才通过，用整数交叉相乘判定。超时分类与 `arena_pace.category` 一致，先分未见敌，再按结束时是否有一方剩至多两人分为残员或僵持。
- 隔离专服沿用已有安全配置，每图两局，双方均加载同一个候选。检查两侧实际模型覆盖、战斗推理、保持、提前中断、强制和安全打断、非法延续与同帧避险冲突。专服近战为四号图，战场相逢时限 180 秒。此项仅验证功能和安全。

## 只读核对本次结果

在仓库根目录开始。依赖本机的冻结输入和先前实验目录。以下命令不产生对局。脚本从归档源码及每步保存的样本复算优化器、选型、整局报告、胜负转换和专服检查。

```sh
cd research/ai-trainer/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=../.venv/bin/python
D=../runs/guard-endgame-4FvOpCFP
(cd "$D" && shasum -a 256 -c evidence.sha)
"$PY" "$D/verify.py"
```

本次训练使用的原始实现和评估器保存在实验目录的 `source/`，`verify.py` 在加载前核对锁定哈希。回归测试发现本机 PyTorch 2.15 对 `clamp(-20, 0)` 在恰好等于上限时给出零梯度。六个分数全相等时，正负优势都无法改变选择。原始失败日志保留在 `tests.log`。交付版去掉冗余上限，最大分数平移后本就不大于零。实际 664,777 个自由选择样本没有最高分并列。以修正公式重放 12 步更新，Actor、Critic、单步对照指标和第 4、8、12 步模型均与原记录一致。可用以下命令核对本次修正及已保存的对照结果。

```sh
cmp endgame_rollout.py "$D/corrected/endgame_rollout.py"
"$PY" "$D/check-gradient.py"
```

## 从空目录复现

使用与上面相同的工作目录、环境和 Python。以下命令会重新训练并跑对局，不能用在已有实验目录。使用预先缓存的 .NET 引用包。构建产物只放在新建目录内。

```sh
set -e
D=$(mktemp -d "$PWD/../runs/guard-endgame-XXXXXXXX")
"$PY" -m unittest discover
"$PY" endgame_plan.py "$D"
"$PY" -u endgame_data.py "$D"
"$PY" -u endgame_train.py "$D"
"$PY" -u endgame_report.py evaluate "$D"
"$PY" endgame_report.py verify "$D"
export NUGET_PACKAGES="$HOME/.nuget/packages"
export DOTNET_CLI_HOME="$D/dotnet" DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_ROLL_FORWARD=Major
printf '%s\n' '<configuration><packageSources><clear/></packageSources></configuration>' > "$D/NuGet.Config"
dotnet build ../../../.UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj -c Release --artifacts-path "$D/unit" \
  -p:RestoreConfigFile="$D/NuGet.Config" -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/unit-build.log" 2>&1
dotnet "$D/unit/bin/GuardPolicy.Tests/release/GuardPolicy.Tests.dll" > "$D/csharp-tests.log" 2>&1
tail -4 "$D/csharp-tests.log"
dotnet build ../../../.AssemblyCSharpSource/DDACsSource/ServerProject/MacServer.csproj -c Release -m:1 \
  --artifacts-path "$D/obj-tmp" -p:ModDeployDir="$D/scratch" -p:RestoreConfigFile="$D/NuGet.Config" \
  -p:UseSharedCompilation=false -p:NuGetAudit=false -p:UseAppHost=false > "$D/scratch-build.log" 2>&1
tail -4 "$D/scratch-build.log"
"$PY" -u endgame_report.py native "$D" --server-dll "$D/scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
"$PY" endgame_audit.py "$D" --save
```

`jobs-*.json` 保存每步的原局与分支结果、起点和复现统计。`samples-*.npz` 保存自由选择时刻的训练数据，`training.json` 保存每步梯度范数、损失、对照和参数摘要。`locked.json` 绑定唯一候选与选型输入。`results.jsonl` 逐组保存每局原始结果，可独立复算 `report.json`。`native.json`、`safety.json` 保存实机功能检查。
