# 第五阶段 · 原生专服配对验收

## 使用范围

唯一挑战者为第一阶段学习 2 秒模型，原始 SHA-256 是 `42642a63d2be96bd9ac1a0bdb00ef06c9cd229f5a4c9e7eef214b0a986827224`。读取 `guard-overnight-RJ0FlhCd/through80/inputs.json` 并核验第 78 代原始权重、地图和模拟器。挑战者删除 movementIntent 字段后必须与双方第 78 代战斗头完全相同。G1 为守 75、攻 70，防守指挥为 75，双方 G2 为 76，战术为 78。没有引入后续阶段的失败模型。验收不训练、不选型、不发布。

运行使用本机 DedicatedServer 原生世界和专用离线探针。一个全新进程只打一个完整回合，不连接客户端，不开启联网房间。每个进程独立复制游戏和 Mod，临时写权限限制在隔离目录，内层 sandbox-exec 禁止联网、创建子进程或读取真实游戏和玩家目录。探针拒绝有 Steam、连接、对外服务或不符合设置的运行环境。实验 DLL 由 MacServer 项目使用临时输出路径单独构建。实际动作来自原生 AI，探针只观察。只读扩展由 pairedAudit 开关控制。

## 已登记的试验

| 图 | 时限 | 房间安排 |
| --- | --- | --- |
| deep_close_combat_4 | 120 秒 | 4 组有序出生房间 |
| deep_frozen_armory | 120 秒 | 固定 434 → 438，8 个种子共享一对房间 |
| deep_meet_on_the_battleground | 180 秒 | 4 组有序出生房间 |

每批每图 4 个不同种子，两批共 24 组。同一组共享阵营、房间、偏移方向、兵种和装备配置。每批每图双方阵营各守两组，六种出场排列每批各两组。每组 3 局依次按登记顺序分配给最多 6 个工作进程。并发完成顺序可能不同。每局重建世界，避免上一局留下时钟、冷却和模型状态。实际初始化仍可能受原生随机源、异步装填、实体分配和物理细节影响。

- mirror 为原冠军对原冠军，仅运行一次，按被测一方分别记为攻守参照。每个角色 24 个结果，总体有 48 个参照视角，来自 24 局。
- defense 仅防守换为一期。attack 仅进攻换为一期。两者各 24 局。总体有 48 个挑战者视角，来自 48 局。
- 分母始终包括超时。各角色在总体中权重相同。物理对局总数为 72。按批次和地图分层，在 6 层内各对 4 个原始种子组三元组有放回抽样 20,000 次。每次同时保留同一镜像、两局单侧挑战及攻守相关性。汇报百分位 95% 配对区间。小分组样本有限，未做多重比较校正。
- 预先要求所有 48 对满足可比标准，模块实际执行，安全检查通过。合并胜率差至少 +3 个百分点且配对区间下界大于零，两批各自为正，攻守各自不下降。开局不具可比性或执行证据不足时只报告描述性结果，仍保留全部对局。跨组不能事后换种、删局或重选模型。

## 测量定义

探针记录生成时的相对位置和解冻后的实际位置、初始装备、地图及角色属性。逐一核对每侧五人加载的权重路径、文件内容摘要、守方指挥、G2、战术覆盖与实际战斗模型对象，回读每个战斗模型的意图窗口及 15 个系数。原冠军必须无门。服务端最终计数区分推理、战斗决策、门内可选分歧、保持、主动中断、强制中断、安全打断和非法延续。强制中断包含安全打断，两者不可相加。没有合法分歧的对局仍计入统计。

- 原始开局相等比较完整 opening 对象。作战条件检查按队伍及角色槽位匹配，忽略角色实体 ID 和同类物品枚举顺序，保留物品重数、弹种、枪械、配件、弹量、备用弹匣、头盔、护甲与插板状态、天赋、投掷物、医疗品、阵营角色、朝向、房间和主动状态。生成和放行的平面距离容差各为 0.1 个世界坐标单位，生命值、生命上限及弹药比例容差 0.001。地图文件摘要须一致，另比较房间相对位置、尺寸和可见范围。即使记录字段一致，也不能证明引擎的全部内部状态相同。实体 ID 可能影响动作抽样。补充诊断用房间坐标和宽高的多重集对齐，保留重复房间。只有两个多重集相同才按矩形排序核对视距。原生视距读取可能预热 0.4 秒的光照缓存，三臂都使用同一探针。
- 从双方放行后的首个物理帧开始计时。每 15 帧即 0.25 秒，通过 arenastate 的 eng 标志记录各队首次存在可见目标的时刻。它会漏掉两次采样之间的短暂目视，不能等同首次开枪或命中。先见敌率按全局数为分母，同拍不记任何一方先见敌。30 秒内接敌与 60 秒内首次减员以任一方为准。仅在事件确实被观测到时计算等待时间，另报分母。先减员后记录目视的情况不计入接敌至减员时差。
- 每帧按未死亡且未失能定义可战。死亡和存活但失能互斥，均从可战人数中排除。终局伤亡分解按实际状态统计，首次减员可能早于角色恢复。双方尚有可战人员且任一方只剩 1 至 2 人时首次进入残局。超时按未观测到目视、目视后任一队仅剩 1 至 2 人、其余目视后僵持依次互斥分类。它们描述终局状态，不能单独证明原因。
- 第一阶段离线参考使用近战 2，全图统一 120 秒，每臂 2,304 个视角。这里使用原生近战 4 和更长的战场相逢限时，采用真实物理、可见目标和失能规则。两套试验单独报告，不逐局对齐。

## 只读复核

从仓库根目录开始。需要原仓库冻结输入、实验目录、本机游戏与 Python 环境。下列命令不启动专服、不产生新比赛。

```sh
cd research/ai-trainer/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PY=../.venv/bin/python
D="$PWD/../runs/guard-native-KADd5fUu"
(cd "$D" && shasum -a 256 -c evidence.sha)
"$PY" ../native/paired_accept.py verify "$D"
"$PY" ../native/paired_report.py "$D" --check
```

plan.json 记录完整赛程和所有冻结输入摘要，history.json 保存种子排除依据，registered.json 是登记摘要。每个 game-NN 目录包含请求、写入临时世界的任务文件、放行前证据、逐局结果、服务器日志、内层隔离策略和进程退出记录。batch-0.json 与 batch-1.json 绑定各 36 局的原始文件。report.json 包含 36 个分组和 48 个开局比较。各臂计数、时长和人数为总量，timing 为已观测事件条件统计，delta 与 ci95 为挑战者减参照的百分点差、单局秒差或每局人数差。rates 给出用百分点的字段名。

## 新目录复现

仅重新验证原始证据时不执行以下步骤。完整复现需要缓存的 .NET 引用和同版本游戏。用新目录复现已登记赛制，不能把独立运行当作补局。外层宿主需要允许创建内层隔离沙箱，保留内层策略。任何进程、加载、校验或超时异常都会中断执行，保留已完成和失败进程的证据，不覆盖一次性标记。

```sh
set -e
D=$(mktemp -d "$PWD/../runs/guard-native-XXXXXXXX")
"$PY" -m unittest discover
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
"$PY" ../native/paired_accept.py build-probe "$D"
"$PY" ../native/paired_accept.py register "$D"
"$PY" -u ../native/paired_accept.py run "$D" > "$D/run.log" 2>&1
"$PY" ../native/paired_accept.py score "$D"
"$PY" ../native/paired_accept.py verify "$D"
"$PY" ../native/paired_report.py "$D"
```
