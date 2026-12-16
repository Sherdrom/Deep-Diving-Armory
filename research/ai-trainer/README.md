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
- 保留最大连通分量，少于 6 舱则丢弃。超过 65 舱时，从最小 ID 起按图距、ID 取 48 舱连通诱导子图，后续从距已有中心最远的未覆盖舱继续，直到覆盖所有舱。战区可能重叠，同船始终同组。每个起点用 `graph_network.domain` 检查 1–6 跳合法域，保留完整子图邻接。
- `data/maps.json` 中 `train` 用于梯度更新。另留出 `validation` 做周期选优，先比胜率，平局取成功局平均耗时更短者。`holdout` 只用于最终对照，不调参、不选权重。各组分别为 11 艘 17 图、2 艘 6 图、4 艘 6 图。评测按战区等权，同船的多个战区并非独立船样本。
- `calibrate.py` 默认只读扫描 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-ig390c14dab3f56.zip` 内全部 graph 日志，可用 `--archive 路径` 指定其他同格式归档。对同一局、席位、角色、任务、目标及绑定点的连续有效观测，按前后 gap 差除以正时间差统计有符号速度，另给出正向速度。方差为总体方差。阻塞与未知分别给出全部观测及可续任务口径。claim 和 peer 按还原后的时间戳前移识别刷新，同一观测多舱更新按一次计频率，另统计更新舱数、年龄和间隔。长观测间隙内的多次广播无法逐次恢复。
- 训练及评测仅读取两个数据 JSON，不依赖归档。`verify_sim.py` 不加 `--archive` 即可做离线自测。加此选项会对照百局首条观测的原生拓扑。当前匹配 39/39 个默认目标及 44/46 条无向边，120–124 和 124–372 仅在归档中出现。程序不将归档中的边补入 XML 图。

## 第 2 步　离线模拟、循环 PPO 与留出评测

```sh
"$PY" python/sim_env.py
"$PY" python/sim_env.py --mode sector
"$PY" python/ppo_train.py
"$PY" python/ppo_train.py --mode sector --rounds 18 --eval-every 6
"$PY" python/eval_sim.py --batch 192
"$PY" python/eval_sim.py --mode sector --batch 96
python3 python/verify.py
```

`sim_env.py` 每批 96 局使用手写策略跑吞吐测试。一步指一局的一个有效决策时刻，所有队员同步决策。计数排除已终止局的填充步。每步推进 1.5 秒，每局最多 90 秒。真实舱中心距离和纵向附加耗时决定边通行进度，每步至多过一条边。个体速度围绕百局正向推进中位数抖动，临时阻塞和未知路径按可续任务比例抽样。位置在默认目标点间插值，抵达即结束任务，无室内收尾租约。每次跨舱重置 6 秒期限。无线电在决策后同步发送，队友访问与预留分别按 24 秒和 5 秒归一化。线索来自按校准频率与年龄抽样的历史位置，仅报告可达舱。对手策略、真实距离、胜负和奖励均不进入 G1 输入。

- `hunt` 由两名共享权重、各自保留 64 维记忆的追猎者对抗随机游走、近距避让、避免折返或短停的猎物。同舱或沿同一条边相向交换位置算抓获。
- `sector` 交替训练两人和三人队伍，各自防区为出生舱 2–4 跳。入侵者试探推进至核心舱，停留两步算突破。每步有接触计一点，有两名守军从不同舱同时覆盖入侵者所在舱或邻舱再计一点，累计两点算击退。奖励包括接触、交叉覆盖、分散、超出防区的距离惩罚和突破损失。两种模式均有查证线索和接近对手的辅助奖励。防区中心、半径及核心舱没有额外输入列，防区约束只通过奖励学习。所有判定均为图上近似。
- `ppo_train.py` 从 `models/g1_model.json` 热启动，可用 `--init` 更换。默认 CPU 双线程，float32，64 局一批，54 批。每批 GAE、3 个 epoch、每轮 2 个小批，只打乱完整角色序列，按时间递推并移除终止行。Actor 更新整个策略主干，Critic 在融合特征处分离梯度，两组独立学习率和裁剪。分布先列 keep 再列合法新目标，重复目标掩码。训练报告含各层权重变化、吞吐、选优曲线和逐批指标。
- `eval_sim.py` 默认读取对应模式的 `runs/{mode}_best_g1.json`，可传 `--model 路径 --out 报告路径`。冠军、原父版、手写策略和每步清空 GRU 的冠军使用同一战区、队伍大小及种子，固定每步随机抽样量。模型按 binary64 贪心选取。结果给出胜率、仅成功局平均秒数、同舱率、同目标率、平均间隔跳数、交叉覆盖率及逐图计数。防区外比例仅对 sector 有意义。
- 训练与评测均自动校验导出模型。用 `runs/` 内临时目录存放权重和更新了 graphModel 摘要的契约副本，运行原 C# CLI，与独立 Python 参考逐步比对全部节点分数、隐状态、价值、融合层和节点嵌入，要求最大绝对误差小于 `1e-11`。原模型、原契约不改。输出为 `runs/{mode}_{sim,train,eval}.json` 和冠军 JSON，重跑会替换相应结果。
