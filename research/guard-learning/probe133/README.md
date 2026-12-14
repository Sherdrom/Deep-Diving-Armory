# 133-E · 离线强引用路径验收

仅针对合成图。131-E 原生 STOP 与 132-E 离线 STOP 保留，所有旧许可仍作废。解包后进入 evidence 执行禁启动复核。默认只读长期库同名 131、132 ZIP，不需要审批记录、引擎文件、.NET 或临时编译目录。

```sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
```

## 冻结与证据

- 从 132 交付清单逐字节核回九件，用原 project.unit_sources 和同摘要 131 源码生成 BCL 测试源。149998 已在夹具源码中，静态根携带实际 FieldInfo。build.py 只编译一次。Pilot.cs 向同一测试映像提供小例入口，正式分支直接调用原 Cases.Main。两进程各自从只读映像副本启动。两份游戏 PE 只作为原 Metadata.Describe 的静态数据输入。
- 先读新测试映像的 ECMA-335 模块、字段和声明类型表，锁定 MVID、token、所有者与映像 SHA。contract.json 在首个小例前定稿。切换点按原夹具的 Reads.Begin 顺序定义。cut-link 只能为 0，exact 等为 1，later-round 的 2 不得继承旧见证。错实例的同 MVID 不能替代实际读者。静态无初始化器路径没有观察戳。
- 同一 BCL 入口的小例有 10 条事件，另有 10 个逐项变异的拒收检查。正式只有 28 条记录，含身份和元数据。两份原流各自 fsync、设只读、锁摘要后再验收。先锁 pilot，再由 freeze 绑定该锁，正式 start 绑定 freeze。单调时间只在各自进程内相减。原 132 Python 主验收只在内存投影中把轮次常量改为预定映射，另核每条成功和失败路径的首边、后续边和反馈。没有改写旧流。
- review.py 独立读两份锁定流、声明表和变异记录，不导入主核或执行 BCL。按预先钉定的契约核字段、加载上下文、轮次、顺序、预算、逐跳身份回执和失败原因。它验证保留的原始证据，无法脱离原进程重新取回被回收的对象。主核和复核以首错停止。只读复核不运行 build.py 或 run.py。
- paths.jsonl 每行一条正式候选。costs.jsonl 每行一个轮转根。workTicks 除以 frequency 为该根实际计时秒数，reads 是发现阶段读取，replayBudget 是重取的读取上界，pending 含未完成队首，next 是下一个成员或下标。旧 FIFO 只保留原聚合口径。每组仍限 150000 节点、1000000 读、深度 56、3 秒。截断根不能签收，其他根须独立完成且逐跳重验。原 131 纯放行谓词按合成六位输入重用，任一初始目标存活均阻止复用。

## 后续接入边界

依旧通过 132 的 project.py 只投影生产源。只接现有 DropScratch、清表、桥、协程、MessageHandler 和 CharacterList 的真实读取，以及原先可证无静态构造器的路径。不得将 Pilot、Cases、Metadata、Previous 或任何测试许可带入生产。须另核实际引擎类型、批准构建、监护和整批许可。没有本局精确见证的原 observed 项不能记为已读。没有锚的程序集、弱边、排除类型和未完成队列均不能用来排除真实持有链。
