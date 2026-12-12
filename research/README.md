# DDA 敌人 AI 研究

继续哨站精英和合约追猎者的工作，从 [Astra6.3 交接说明](HANDOFF.md) 开始。要了解玩家实际会遇到的行为，读[敌人分级与感知规则](../docs/guard-policy.md)。

| 想找什么 | 从哪里看 |
| --- | --- |
| 如何复查 1,354 次真实选择、局部改选和实际换舱 | [原生决策复演与出口复核](guard-learning/duties/studies/native-replay.md) |
| 队友改向受消息还是移动影响，怎样只补跑有分歧的开局 | [四组对照、反馈规则和原生实收](guard-learning/duties/studies/peer-signal.md) |
| 改报出口后，队友是否在本人到达前改选，如何离线重判 | [首次分歧、反馈和新开局筛选](guard-learning/duties/studies/peer-deadline.md) |
| 开服前快速复查，分舱和错时起步要不要通报后续三站 | [离线检查、首次分歧与第二站去向](guard-learning/duties/studies/peer-inference.md) |
| 起步时要不要交换后续三站，换一批隐藏标记能改变多少结果 | [同路复查、本人计划对照与配对复测](guard-learning/duties/studies/opening-reply.md) |
| 能否在决定前预判绕行，双人清场能否安全省时 | [144 段路径、对象引用和 8 组成对计时](guard-learning/duties/studies/detours.md) |
| 真实选路能否到达，加载和退局各耗时多久，两名角色能否清场复用 | [64 局原生一站、32 段成对计时及 8 局空场复查](guard-learning/duties/studies/native-projection.md) |
| 比较全部出口能否改善协作，是否需要多发三站，如何不开服检查建议 | [分路机会、八图复测、同算法一站与 96 段原生回放](guard-learning/duties/studies/opportunities.md) |
| 选择前的位置能否改善估时，专服单局时间花在哪，慢速双人为何失分 | [16 局新记录、两次训练选模、逐拍首次相遇和分阶段耗时](guard-learning/duties/studies/decision-origin.md) |
| 任务中断后多久恢复，路程估时能否换图使用 | [五人恢复、安静复查、跨图测量和四种训练对照](guard-learning/duties/studies/interrupted-travel.md) |
| 选路相同能否省掉整场，半秒采样会漏掉几次到达 | [首次选舱、原图复跑、追猎记录和离线训练](guard-learning/duties/studies/first-choice.md) |
| 分路后谁没走到，改向后是否需要队友接手 | [五人记录、实收核验和重选对照](guard-learning/duties/studies/split-arrival.md) |
| 多个专服如何按整组领任务，能减少多少等待 | [240 局排程回放及 6 局原生队列验证](guard-learning/duties/studies/opening-queue.md) |
| 专服开局为何等满 90 秒，只载主船能节省多少 | [12 对短测与开局异常复测](guard-learning/duties/studies/empty-water.md) |
| 连续几次不可达才适合改道 | [巡查请求、可用出口与路径恢复](guard-learning/duties/studies/path-wait.md) |
| 十秒窗口能否代替整场诊断，巡查为何停顿，138 两端能否通过 | [逐帧交还、两轮计时对照和双向寻路](guard-learning/duties/studies/movement-gaps.md) |
| 同图短测能节省多少等待，155 到 157 为什么反复失败 | [首轮目视后的移动、复用计时和 24 局五人回归](guard-learning/duties/studies/after-contact.md) |
| 五人任务里先看见是否也能赢 | [80 局目视时刻与整场结果](guard-learning/duties/studies/contact-outcomes.md) |
| 连续通报估时、同舱分头和慢速损失在哪一组 | [实收消息与出发对照](guard-learning/duties/studies/receipt-history.md) |
| 真实整场需要多少开局，何时能少跑几局 | [独赢、独输与配对预算](guard-learning/duties/studies/paired-design.md) |
| 寻路就绪、到达后续行和逐站通报何时有用 | [训练、原八图门槛与首次分歧](guard-learning/duties/studies/readiness.md) |
| 正式通报内容、路径是否就绪与到访预测 | [96 段实收消息和路径复核](guard-learning/duties/studies/message-routes.md) |
| 跨舱目视、观察者、个人巡查重训和接报分工 | [32 局逐帧记录与地图对照](guard-learning/duties/studies/contact-frames.md) |
| 重复通报估时、起点邻舱、追猎 90 秒复核与联合验收省局数 | [两批 98,304 条配对与专服预算](guard-learning/duties/studies/renewal.md) |
| 首次分歧、本人到访与剩余时间、固定路线重抽标记 | [40,960 条配对复核与五组选路对照](guard-learning/duties/studies/first-difference.md) |
| 两次换舱的路程和耗时、通报兑现、十图发现率上限、冲突时重选 | [路线与通报两种估时的复验](guard-learning/duties/studies/transit.md) |
| 侦听后恢复、早期换舱预测和十图错时出发对照 | [五人哨站的巡查起步与恢复](guard-learning/duties/studies/patrol-resume.md) |
| 五人哨站第二次发现、接报后实际到舱、十图首步与分舱对照、批次上限 | [80 局回放和少开新局的条件](guard-learning/duties/studies/second-contact.md) |
| 双人同步放行、原生寻路等待和走跑时序、152 段复测及两版分工复验 | [原生起步与配对复测](guard-learning/duties/studies/dawn.md) |
| 双人出口分工、同种子复测波动、128 段离线重判与复用耗时 | [双人巡查的通报、路径与实际出口](guard-learning/duties/studies/duet.md) |
| 位置报告抵达时效、双方到达顺序、出发分工与受阻重试 | [位置报告与巡查计划的到达时间](guard-learning/duties/studies/reach.md) |
| 长舱绕路、120 段专服移动、48 局哨站、离线比较时限和通报有效期 | [长舱的路程与巡舱改向](guard-learning/duties/studies/crossing.md) |
| 两轮首步选舱、单人搜索上界和队友计划兑现率，离线复算与重训 | [首次选路与实收到舱通报](guard-learning/duties/studies/sector.md) |
| 五人哨站 131 局、首个岔路、移动超时和 24 张地图的专服路径图校准 | [五人哨站的岔路选择与任务超时](guard-learning/duties/studies/station-survey.md) |
| 无需开服的复算、一次开局反复走同一路线、换图成本与新样本复验 | [专服换局成本与移动短测](guard-learning/duties/studies/platform.md) |
| 五人哨站三种分工共同超时的开局与复测顺序 | [哨站超时复查](guard-learning/duties/studies/crew-opposition.md#哨站超时复查) |
| 原生离梯原因、上行保护配对、逐帧压缩读取和单局耗时 | [跨舱后离梯与再入梯](guard-learning/duties/studies/ladder.md) |
| 计划外换舱、重试权重、原图与临时补点图复验、梯口折返 | [计划外换舱和地图连通性](guard-learning/duties/studies/patrol-map.md) |
| 巡舱耗时、同帧采集、移动校准、地图筛选和 72 局任务对照 | [按实际到舱时间和实收报告校准巡舱](guard-learning/duties/studies/patrol-clock.md) |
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
