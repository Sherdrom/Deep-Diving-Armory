# 舱内空间决策头 spatial_move/1

独立的候选点打分器，接在 [Listen 恢复和防连续改派](../intent_resume/README.md)之后。只用于隔离研究宿主。正式模组、已训练选舱器、共享 GRU 和游戏原生寻路器保持原样。[冻结计划](PLAN.md)和[实测结果](RESULT.md)分别说明试验口径和覆盖范围。

## 一次决定

1. 本人进入本次调用时，共享网络先根据已见历史产生个人记忆。原 reconsider 仍只负责能否提前重排。第 219 步选舱器负责目标舱，沿用原随机流。辅助头 move 只预测下一次是否换舱。
2. 只有带目标的新排名产生一次选点机会。取本艇启用且未移除的 Path 节点和有向链接，从当前舱中离本人最近的节点广搜。目标必须在选定舱内，坐标在舱室矩形内，能够沿图抵达且有出边。梯子和舱口可中转，不能成为落点。按相对 x、y、节点编号排序，相同位置去重。图上有路不能保证运行时一定能通过。
3. [PointHead.cs](PointHead.cs) 对合法点共享同一组 208 个参数。输入为舱心相对 x、y（按半宽高归一化）、两者绝对值、本人至点距离、出度、路径跳数、距矩形边缘的归一化余量，再拼本人当次 enter 的 16 维隐状态。距离除以 1500，出度除以 4，跳数除以 24，三者上限均为 1。24 维经 8 个 tanh 单元和一个无偏置读出得到单点分数。取最高分，精确同分取排序首项。舱号、点号和绝对位置仅用于结构、执行与审计。
4. [PointNavigation.cs](PointNavigation.cs) 把选中点绑定到当局本人和执行序号，弱引用跟随艇体移动。原 GuardDutyController 接收该点的 WorldPosition，原 GuardController 最终提交原生转向。不会写入人物位置。进舱时原选舱回执正常闭合。若仍未接近落点，保留最多 120 帧末段导航，要求同舱且欧氏距离不超过 70 个游戏显示单位。末段调用不生成虚构选舱票或本人回执。
5. 缓存只续用绑定，不反复打分。让出导航、失效、离舱、死亡、重排、超时均会放弃旧点。非排名恢复使用原导航。没有可用点或超过 64 项时回落原代表点，单点直接选用。局末未完成只算截断。损坏的模型和不可信的任务绑定直接拒绝。

## 模块与训练

[原始接口表](../intent_contract/versions.json)记录旧版本。新宿主通过独立槽位 `dda.patrol.spatial_move/1` 装载一局，沿用原表中 `spatial_move` 的名称。运行 `profile_check.py` 可读出三种版本。off 不装载，shadow 只打分记录，active 才能改变坐标。恢复默认只需下局不装载点头。不得在执行中把不同模型或模式拼接。停用、旁观与旧宿主用相同合成输入核对所有旧输出。

[point_model.py](point_model.py) 支持只更新本头，输入为一组或多组 `(合法点特征行, 本人记忆, 目标行下标)`，每组至少两个可选点。采用按组均权的 softmax 交叉熵和独立 SGD。检查点保存步数、权重、数据和父摘要，SGD 无动量及随机游标。共享层和选舱器均不更新。发布物 [model.json](model.json) 仅含推理所需数据。首版从 72 组合成几何条件学习偏好，记忆的 16 列权重为零，尚未学习如何利用个人历史。合成训练结果不用于判定实战增益。真实轨迹的到点、中断或截断也不能直接作为所有未选位置的优劣标签。

在 `research/guard-learning` 下可离线复核。两个含对照的命令使用已归档的高低层父版和本机 .NET。全程不启动游戏，末两条在新临时目录重建合成检查点并比较模型。

```sh
parent="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-intent-control-20261215-9372d4033351.zip"
python3 -I -B -S spatial_move/profile_check.py --compare "$parent"
python3 -I -B -S spatial_move/check.py "$parent"
tmp=$(mktemp -d)
python3 -I -B -S spatial_move/point_model.py "$tmp/weights"
cmp spatial_move/model.json "$tmp/weights/model.json"
```

## 原生证据

[point_project.py](point_project.py) 在临时目录投影 DDA，[spatial_release.py](spatial_release.py) 生成有明确范围的对照宿主和独立读者。私有构建与两窗绑定已消耗，不包含通用启动或签发权限。再次实测要独立审查新构建、开局和计划。[point_audit.py](point_audit.py) 使用每次排名前的有向图快照、本人坐标和原 GRU 预测重新构造合法域、分数和选择，同时查票据、回调、进舱和到点。额外的 [verify_points.py](verify_points.py) 检查冻结源、两份归档、原代表点的排序依据、进程回收和独立逐帧位置。空间日志中的 choice、sent、enter、final、arrive、end 依次表示打分、首个成功导航回调、进入目标舱、首次舱内续走、控制采样到点与结束原因，缺项依实际流程保留。
