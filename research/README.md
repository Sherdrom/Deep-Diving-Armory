# DDA 敌人 AI 研究

继续哨站精英和合约追猎者的工作，从 [Astra6.3 交接说明](HANDOFF.md) 开始。要了解玩家实际会遇到的行为，读[敌人分级与感知规则](../docs/guard-policy.md)。

| 想找什么 | 从哪里看 |
| --- | --- |
| 最早的 N8 失去视野实验、上下文老虎机、原始训练和留出数据 | [首次决策实验](guard-learning/README.md) |
| 哨站、追猎、普通驻军的职责与服务端指令，历次实验与运行命令 | [任务职责实验总览](guard-learning/duties/README.md) |
| 独立地图上的双人巡舱、专服通信和实际到舱时间 | [巡舱计划实验](guard-learning/duties/studies/itinerary.md) |
| 与主动手写 AI 相比的任务胜率、安保陪练与配对装备 | [同档安保对抗](guard-learning/duties/studies/crew-opposition.md) |
| 透明可破坏墙、热成像身份判断和误伤对照 | [原图玻璃与热区实验](guard-learning/duties/studies/branch-search.md#射门可破坏隔墙和热像) |

## 文件放在哪里

以下路径以 [guard-learning/duties/](guard-learning/duties/) 为起点。该目录保留 Python 的采集、拟合、回放、测试入口，以及 C# 项目文件。历史归档中的脚本直接从这里导入模块。归档还会按文件名读取 `route-v6.json` 和 `squad-v8.json`，两者在这个目录各保留一份。

| 目录 | 内容 |
| --- | --- |
| [training/](guard-learning/duties/training/) | C# 离线环境、地图选路、训练与评估代码。构建入口是上一级的 DutyTraining.csproj |
| [models/](guard-learning/duties/models/) | 冻结权重和拟合参数。各模型是否启用见对应实验报告 |
| [studies/](guard-learning/duties/studies/) | 按实验命名的方案、冻结标准、结果与局限 |
| [results/baseline/](guard-learning/duties/results/baseline/) | 早期职责基线、地图留出和专服对照 |
| [results/patrol/](guard-learning/duties/results/patrol/) | 选舱、双人分工、交接、短程计划和通信校准 |
| [results/station/](guard-learning/duties/results/station/) | 哨站任务、轮巡、派令、驻军与胜负复验 |
| [results/perception/](guard-learning/duties/results/perception/) | 视听装备、障碍、接触安全和时序记录 |
| [archives/](guard-learning/duties/archives/) | 成套专服证据。按包内说明提取原始记录、构建指纹、复算脚本或专用夹具 |
| [patches/](guard-learning/duties/patches/) | 可重建历史实验构建的独立补丁 |

早期 N8 实验的脚本、权重和两份 JSONL 与其说明同在 `guard-learning/`。游戏载入的 C# 源码位于 [EnemyAI/](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/)。研究目录中的候选是否进入正式任务，以该源码和正式构建为准。
