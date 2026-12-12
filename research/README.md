# DDA 敌人 AI 研究

继续哨站精英和合约追猎者的工作，从 [Astra6.3 交接说明](HANDOFF.md) 开始。要了解玩家实际会遇到的行为，读[敌人分级与感知规则](../docs/guard-policy.md)。

| 想找什么 | 从哪里看 |
| --- | --- |
| 最早的 N8 失去视野实验、上下文老虎机、原始训练和留出数据 | [首次决策实验](guard-learning/post_contact/README.md) |
| 哨站、追猎、普通驻军的职责与服务端指令，历次实验与运行命令 | [任务职责实验总览](guard-learning/duties/README.md) |
| 独立地图上的双人巡舱、专服通信和实际到舱时间 | [巡舱计划实验](guard-learning/duties/studies/itinerary.md) |
| 与主动手写 AI 相比的任务胜率、安保陪练与配对装备 | [同档安保对抗](guard-learning/duties/studies/crew-opposition.md) |
| 透明可破坏墙、热成像身份判断和误伤对照 | [原图玻璃与热区实验](guard-learning/duties/studies/branch-search.md#射门可破坏隔墙和热像) |

## 文件放在哪里

以下路径以 [guard-learning/duties/](guard-learning/duties/) 为起点。在该目录用 `python3 -m 类别.模块` 运行 Python 工具，例如 `python3 -m station.contract_replay`。原有 C# 项目文件和归档按文件名读取的两份权重 `route-v6.json`、`squad-v8.json` 仍在此处。

| 目录 | 内容 |
| --- | --- |
| [harness/](guard-learning/duties/harness/) | 通用专服训练场、地图提取和任务计分 |
| [patrol/](guard-learning/duties/patrol/) | 追猎选舱、小队交接、巡舱时间与路线拟合 |
| [station/](guard-learning/duties/station/) | 哨站驻军、派令、任务对抗以及合约波次回放 |
| [perception/](guard-learning/duties/perception/) | 视听、门墙、装备和交战时序的专服探针与回放 |
| [tests/](guard-learning/duties/tests/) | 裁判、交接和双人追猎回归测试。运行 `python3 -m unittest discover` |
| [training/](guard-learning/duties/training/) | C# 离线环境、地图选路、训练与评估代码。构建入口是上一级的 DutyTraining.csproj |
| [models/](guard-learning/duties/models/) | 冻结权重和拟合参数。各模型是否启用见对应实验报告 |
| [studies/](guard-learning/duties/studies/) | 按实验命名的方案、冻结标准、结果与局限 |
| [results/baseline/](guard-learning/duties/results/baseline/) | 早期职责基线、地图留出和专服对照 |
| [results/patrol/](guard-learning/duties/results/patrol/) | 选舱、双人分工、交接、短程计划和通信校准 |
| [results/station/](guard-learning/duties/results/station/) | 哨站任务、轮巡、派令、驻军与胜负复验 |
| [results/perception/](guard-learning/duties/results/perception/) | 视听装备、障碍、接触安全和时序记录 |
| [archives/](guard-learning/duties/archives/) | 成套专服证据。按包内说明提取原始记录、构建指纹、复算脚本或专用夹具 |
| [patches/](guard-learning/duties/patches/) | 可重建历史实验构建的独立补丁 |

早期 N8 实验的脚本、训练数据、留出数据、冻结权重和复现说明都在 [post_contact/](guard-learning/post_contact/)。临时训练输出可写入研究目录下的 `runs/`，由 Git 忽略。用于复现的正式记录放入对应的 `results/`、`models/` 或 `archives/`。游戏载入的 C# 源码位于 [EnemyAI/](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/)。

## 运行历史归档

部分冻结的 ZIP 脚本仍使用 `from native import ...` 等旧模块名。在 `duties/` 工作目录为该次回放创建临时导入目录，然后照包内 README 运行。例如下面从同档安保归档重判哨站结果，与原件逐字节比较。

```sh
archive_run=$(mktemp -d)
python3 archives/legacy_imports.py "$archive_run/imports"
unzip -q archives/crew-opposition-native.zip -d "$archive_run/crew"
(
    export PYTHONPATH="$archive_run/imports${PYTHONPATH:+:$PYTHONPATH}"
    python3 -B "$archive_run/crew/wing.py" "$PWD" report test "$archive_run/crew/test.jsonl" --model "$archive_run/crew/weights.json" > "$archive_run/test.txt"
)
cmp "$archive_run/test.txt" "$archive_run/crew/test.txt"
```

同一组历史命令可共用这个临时导入目录。同档安保包的第七份报告还要给 `linked.py ... report` 传入 `--model "$archive_run/crew/weights.json"`。复采时，将当前研究脚本的目录结构一并带入隔离副本。采集器通过原有的 `duties` 参数选择各自的游戏副本。若包内说明直接调用旧仓库入口 `obstacle_replay.py`，在当前 `duties/` 下运行 `python3 -m perception.obstacle_replay`。
