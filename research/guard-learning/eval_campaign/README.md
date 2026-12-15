# 双进程原生开发对照

## 事前约定

首个设计 `wk15` 在训练完成前锁定，SHA-256 为 `b8762ddb9ccc734f99c1b5c46899ae78e6fc0f8f58a174ff5e7f78c3e1282a35`。训练计划 `2d4891e156208aaa312caf48aa60e7a3cdc843de3514b35dd30f389057af9ae2`。只取计划最后一次正式发布的模型。训练中途失败会使这个设计缺少指定子版，不能拿中途最高分的版本替代。对照版本是第 220 批已发布的第 95 步。第 221 批隔离后只改抽号，第 222 批开始的新计划须完成 50 次整批更新。签出评估前逐跳核对训练档案和两份模型的关系。

主要比较为本批末版 L 减历史主动手写职责 follow，按 90 秒整局首终点判胜。另两项分别比较同职责下原生选路 N 和本批初始冻结策略。N 使用含早期训练来源的 route-v6。以每个进程真实加载的职责、策略与行为作准，三个比较不复用成绩。L 始终保留采样执行方式，使用与训练隔离的评价抽数。开局相同并不保证随机过程相同。

使用 [W1 开局表](../eval_splits/README.md) 指定的六个开局。第一遍为 L 先启动，第二遍反过来，组内开局顺序不变。两遍先在同一几何内取平均，再给六组相同的权重。另报共享路径合并后的五簇结果。三种比较各 24 局，共 72 局。先用第一项 L/N 检验实机接入，若全部技术检查通过则保留原结果。具体顺序、角色和身份均在取成绩前固定，不按战绩停批或调整。缺臂、拒收或中断保留缺测，未完成的比较不出主量。失败后的工程修订须另立独立设计，不能拼入原比较。

只有一张额外布局，且开局有共享路径。结果用于选择下一项开发实验，不能代替五人哨站、90 秒追猎各自的实服验收。评估禁止训练、晋级或部署。

## 使用

在本目录运行，均用 `python3 -I -B -S`。文件留在库外，正式入口见 [native_eval](../native_eval/README.md)。`python3 -I -B -S test_plan.py -v` 使用第 220 至 223 批原件做离线测试，无需开局。

1. `plan.py design --tag TAG --parent PARENT --pin PARENT_SHA --last CHILD --plan TRAIN_PLAN_SHA --updates 50 --out DESIGN` 只锁定比较。PARENT 和 CHILD 都是长期库中的发布文件名。输入摘要绑定原有排版，另记传给引擎的紧凑 JSON 摘要。语义与顺序必须完全一致。
2. `plan.py freeze --design DESIGN --pin DESIGN_SHA --child-pin CHILD_SHA --out DIR` 通过末标记反查完整谱系，产生三份计分计划、十八份采集草案和索引摘要。草案不含许可。
3. `window.py stage WORK DIR INDEX_SHA RELEASE FIRST COUNT` 分块准备私有副本，FIRST 从 1 开始，一次最多准备 6 组。WORK 是外部独占的 `/private/tmp/dda-resident.XXXXXXXX` 目录。独立查看对应的请求、发布字节、布局、模型、唯一键、职责、进程数和原机清单后，才允许单独核准。RELEASE 仅供外部复核。
4. `window.py consume WORK DIR INDEX_SHA ARCHIVES RELEASE RELEASE_SHA APPROVALS APPROVALS_SHA` 只接受已核准的逐项外部许可和指定运行键到许可摘要的精确映射。前台串行处理这些双进程窗口，不新增或修改审批。任何错误中止，不重复派发。每个成功窗口经独立读取、封包、解包和再读后保存归档记录。后续用独立读者复核原始记录和首终点。
