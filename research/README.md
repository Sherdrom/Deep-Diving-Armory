# DDA 敌人 AI 研究

双人巡查已接通行动回执和训练样本。五人哨站和 90 秒追猎均未有新策略通过独立验收。

| 用途 | 入口 |
| --- | --- |
| 查看当前状态、约束和离线检查 | [研究交接](HANDOFF.md) |
| 看选路网络管什么、如何跨局训练及检验改进 | [原生双人追猎训练](guard-learning/README.md) |
| 区分到达、中断、失败和观测截止，复核双人训练 | [行动系统](guard-learning/duties/studies/action-feedback.md) |
| 查找已停止的假设、反例、归档与恢复方法 | [实验归档](ARCHIVE.md) |
| 查询正式行为与任务设置 | [游戏内规则](../docs/guard-policy.md) |
| 查阅任务协议、模型来源和复现命令 | [职责实验总览](guard-learning/duties/README.md) |
| 检查配对样本量和验收门槛 | [配对设计](guard-learning/duties/studies/paired-design.md#两项任务按既定门槛复算) |
| 从既有记录复核选路 | [原生离线复演](guard-learning/duties/studies/native-replay.md) |
| 查看早期 N8 模型及数据 | [接触后决策](guard-learning/post_contact/README.md) |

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

早期 N8 实验的脚本、训练数据、留出数据、冻结权重和复现说明都在 [post_contact/](guard-learning/post_contact/)。临时训练输出可写入研究目录下的 `runs/`，由 Git 忽略。保留已发布模型和基线复验必需的证据。未晋级实验的大型原始记录、临时 DLL 和派生数据放在仓库外，收尾时将结论和定位信息汇入[研究归档](ARCHIVE.md)。游戏载入的 C# 源码位于 [EnemyAI/](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/)。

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
