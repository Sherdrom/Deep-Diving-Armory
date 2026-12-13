# 守卫学习研究交接

**2026-12-13 · [行动回执原型](guard-learning/duties/studies/action-feedback.md)已通过两局双人巡查接入检查。** 16 次实发，6 次入舱、9 次中断、1 次原生计划到期。12 次后续选择都能核实当时可见的上一份回执。两局沿用同一策略且均胜，无法估计替换策略的收益。没有候选进入独立验收，也没有等待补跑的批次。

## 当前决策

- **五人哨站**　只改指挥接报的五个可比布局中，两组各胜 1/10。第 30 帧团队状态校正增加了留出误差，停用该校正。
- **90 秒追猎**　双人复验有九个真实终点。唯一跑齐四局的布局在收到队友消息前就出现了行动差异，符合严格配对条件的布局为零。不能把缺少可比数据解释为零收益。
- **后续研究**　保留原生行为和已发布权重。先验证受控的单席选择能否在多处开发布局中重复改变执行结果，再考虑训练团队策略。保留同臂复跑和无干预对照，旧变体及反例见[实验归档](ARCHIVE.md)。

## 验收与数据隔离

五人哨站和 90 秒追猎分别与同档主动手写策略配对，均须提高至少 10 个百分点。双侧精确配对检验的 p 值分别须小于 1/60 和 1/80。保留正式 AI 对照及原地图门槛。角色只使用自身感知、实际收到的消息和个人记录。全局裁判信息仅用于复核与计分。

训练、选模和独立验收按开局隔离。同一布局的复跑不能增加独立样本数。已移出仓库的试验仍通过[历史开局清单](guard-learning/duties/archives/archived-openings.jsonl)参加去重。清理时连同保留记录和预留项共排除 1,749 个编号、769 个哨站布局、430 个追猎配置。详见[配对设计](guard-learning/duties/studies/paired-design.md#两项任务按既定门槛复算)。

## 无需开服的检查

从仓库根目录运行。前两条检查已保留的基线和开局余量，第三条运行当前测试。

```sh
cd research/guard-learning/duties
python3 -B -m harness.research_check
python3 -B -m harness.mission_budget --inventory
python3 -B -m unittest discover
```

[正式项目](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedItems.props)直接嵌入 [arrival-v5.b64](guard-learning/duties/models/arrival-v5.b64)、[route-v6.json](guard-learning/duties/route-v6.json) 和 [traversal-v7.json](guard-learning/duties/models/traversal-v7.json)。这些路径以及[基线实验](guard-learning/duties/README.md)引用的记录仍保留在仓库中。
