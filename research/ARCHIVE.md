# 守卫学习实验归档 · 2026-12-13

[当前交接](HANDOFF.md) · [基线复现](guard-learning/duties/README.md) · [验收设计](guard-learning/duties/studies/paired-design.md#两项任务按既定门槛复算)

本批没有通过独立验收的策略。下表合并同一假设的多轮变体。报告名对应本机归档内 `research/guard-learning/duties/studies/` 下的 Markdown 文件。完整标题索引在压缩包顶层的 `ARCHIVE.md`。

## 已停止的路线

| 方向 | 决定依据 | 归档中的代表报告 |
| --- | --- | --- |
| 手工换岗、临时接手与职责互换 | 多处改派没有带来可重复的独赢。整场策略的事后最优选择只给出旧样本上界。 | `action-support`、`control-envelope`、`work-frontier` |
| 双方随机申请与应答 | 20 局仅有的三次胜利均未出现应答选择。两个能对齐不同执行的布局共十局全负。 | `assistance`、`controllability` |
| 团队记忆、价值估计与策略梯度 | 局部选择可以变化。已有留出对照未证明整场成绩稳定超过手写与复跑波动。 | `team-memory`、`implicit-team`、`team-td`、`hunt-gradient`、`skill-value` |
| 直接迁移不同难度的阶段模型 | N8 留出布局上的个人回报误差和复跑差误差均高于常数对照。 | `phase-transfer` |
| 单人首选、二次改派与移动接管 | 两个可移动开局能复现首段。同期追猎仅一处出现胜负改善，放行时位置已有偏差。 | `first-job`、`second-job`、`march`、`stride`、`whole` |
| 第 16 轮，无线索时返回旧岔口 | 六图四组的净发现变化为 −8、+54、−26、−40，均未达 +185 的筛选线。未进入专服。 | `untried`、`untried-screen` |
| 第 17 轮，只让指挥响应接报 | 五个可比布局各组均为 1 胜 9 负。另一个布局未触发干预却出现两胜对两负，无法归因给角色。 | `receiver` |
| 第 18 轮，校正团队起始状态 | 21 个布局的 47 对复跑中，留出均方误差增加 5.75%。38 对双败中 30 对产生了额外的预测差。 | `team-residual` |

## 尚无法判断的效应

第 19 轮能核实两个开局的路线意向改变了第一席的选路。在线核验异常和候选记录截断使采集停止，仅有四个原策略终点。原件、故障记录和复核结果见 `route-intent`。

第 20 轮采用修复构建独立复验。九个完整终点中，八局通过路线核验。27258 缺少终场计数，27914 在收到意向前已出现不同选择。严格可比的完整组为零，因此无法估计团队收益。旧批与新批未合并。见 `route-confirm`。

两轮设计到此结束。消息送达、实际请求、到达及任务胜利分开计数。旧终点不能用于给未执行的选择打分。

## 归档边界

- 本机 ZIP 保存相对基准提交的 542 份原件，包括 533 个新增文件及 9 个修改版本。内含 114 份研究文档、62 个原始实验 ZIP、脚本、模型、测试和整理前的交接。原始 ZIP 保持字节不变。
- 项目保留正式权重、已提交的基线、现用复算工具，以及本批仍通用的开局排除与配对预算工具及其测试。移出的 62 个实验包中，影响样本隔离的字段合并为[111 条去重记录](guard-learning/duties/archives/archived-openings.jsonl)，只保留编号、档位和场景配置。
- 归档不含可以重建的 `bin/` 和 `obj/`。Git 中不存放本批新增的大包，其他机器需要单独取得 ZIP 才能恢复这些实验。

## 在独立目录复查

本机文件位于 `~/Library/Application Support/Deep-Diving-Armory/ResearchArchives/`。在仓库根目录使用以下命令还原研究目录。ZIP 校验失败时不解压。只为查阅历史记录，无须运行实验或启动游戏。

```sh
(
  set -eu
  archive="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/guard-learning-20261213-e51f4795-b1dfd0c4fa.zip"
  digest=28bd290c720725aaf86fee9b013e90ca60b9eb7d88a0bddf4a3190e0a2729c34
  printf '%s  %s\n' "$digest" "$archive" | shasum -a 256 -c -
  target=$(mktemp -d)
  git archive e51f4795d7cbfbfcc9b974958a5ef7669936baa1 research | tar -xf - -C "$target"
  unzip -oq "$archive" -d "$target"
  cd "$target"
  shasum -a 256 -c RESEARCH-SHA256SUMS
  printf '%s\n' "$target/ARCHIVE.md"
)
```

清单覆盖清理前 1,062 个研究文件。要复跑依赖项目源码的程序，可在上述命令中去掉 `git archive` 后的路径参数 `research`，还原同一提交的完整项目。部分研究另需原游戏目录和开发环境。
