# 双席 L 的第七列观察投影

本目录的独立离线测试为 **PASS_BCL_ONLY**。由上层接入后的[四局原生观察](../route_context_trial/RESULT.md)已单独核验。这里没有调度器、签发器或原生启动命令。仅面向另行审定的开发 L/L，两臂各一进程、各两个独立局键。训练、留出、wk16 和普通评估许可均不可接入。旁表永不进入模型、梯度或训练计数。

## 离线复核

在项目根目录运行以下命令。要求本机有 native_eval 已钉住的历史源码包、静态引用和 Roslyn。只会执行两种纯库夹具和 Python 读者。完整宿主仅编译，临时目录和测试 ZIP 随退出清除。

```sh
python3 -I -B -S research/guard-learning/route_context_native/check.py
```

本次复核的 SHA-256 如下。

| 对象 | SHA-256 |
| --- | --- |
| native_eval 23530339 代码 | `dad32efbf6744bee912c07e4cc9e8188be31284036460dc7ff630e30f835d405` |
| 冻结 L 评价版 HotPolicy.cs | `f62d14ea3b41c259d881e33d613db8b1851ed7c09bb5a18e19f8b940123badc9` |
| 观察接口 | `c20c7dcc22d1cfa82d1956ba25b0f4132525b8ba6662f0945034022bc9ca91c7` |
| 夹具 observation.json | `c6b70bca69b7bb13ecfaa038db49429c933341bef4c54f24f647a532fae55dc0` |
| 夹具静态宿主，29 件 C# | `69f8b7be4e851dc534312b33f090ad5e5cde58276f6e678bf8c9562ab2b5a533` |
| 夹具 request.json | `d1aa238959dc3b873a6e16322a0d12ea6a77b0ad183a0cd9cff19b44a0c0484c` |
| 本次夹具收据 | `3664e311c595e6d81b45cc793dc4068d9302e82c1bcb4134d4bc879b4c2b83e9` |

收据覆盖原始文件和实际 BCL 进程号，重跑会变。同一次解包独立复读必须逐字节一致。真实部署必须重新核定模型、作业、源码、编译件、请求和审批，不能用上表替代。

## 观察和清场

投影沿用原 N8 DDA 二进制与同步调用，省去重编 DDA 和更换原备案地图。原 ChoiceBridge.RouteInput 写入 pending 后，Rank 在该字符串清空前同步调用 Resident.Evaluate。Reach.cs 在进入 HotPolicy.Choose 之前核同一个 pending 字符串、已登记的本人、角色实体、席位、GuardSystem.guards 中的 Duty.Route、路线所有者、主艇、当前房间引用和实际 map。只复制 Rooms 的编号与 Links 的下标，不取策略答案，不构造替代图。与上一版直接在 DDA 插钩的位置相差原生 Rank 到宿主同步回调这一步。实际字段或引用无法证明即失败。

原版 Capture.cs 和 RouteContextPort.cs 原样同编。局初 Binding.Graph 单独申报，BeginLife 成功才能装观察槽。每个新请求核全边、有序合法域和六列，再计算六跳可达量。Life.Request 后原票据 Confirm，缓存、恢复和回执均不多写。六列选择头和抽数域仍为原专用评价路径，按唯一开发局键逐局从 0 计。每局创建 capture/reach0.jsonl 或 reach1.jsonl，空请求写空数组，零请求局仍须有空文件。结束时按 port.Count 完结，刷盘，退出作用域，核槽为空，在 life_endpoint 与 before_clear 之间写 reach_seal。异常退出也解除自有观察槽，未闭合前缀不能签收。

原监护在每次 ACK 前检查私有目录和镜像的旁表集合，旧 events 前缀摘要覆盖 reach_seal。原 decode.analyze 内先核单命、原 107 首终点、动作、回执、原生分与学习头，再调用 reconcile.audit。独立读者移植原 capture/review.py 的有序联表并限定 frozen-six/1，用 validation_series 原 Layout 重算标量。逐行核 wire、六列、本人票据、序号、抽数、下标、实选和计数。原始旁表 SHA、接口 SHA、逐行关联摘要进入记录及放行决定。原清场、回收、门限、前缀复查均保留。

## 后续私有接入

在全新解释器中导入 projector，调用 `projector.project(w, e, pin_e)`，只生成源码投影。w 为库外空的私有 dda-resident.XXXXXXXX，e 为 native_eval 的已独立核定草案，pin_e 为外部规范 SHA。运行键以 ctx 开头，集合以 ctxdev- 开头，必须两个不同开局和两份不同且可解析的已发布 L。ctxfixture 只作手写夹具。pending/observation.json 绑定原始依赖、DDA 来源、观察接口、两臂作业、全部投影源码和读者。投影显式关闭 run 主入口和 evalguard，未提供实际运行许可。

后续独立设计需用原监护接管隔离部署、全局互斥、撤销及一次性领取。须对最终读者重新封印，禁止直接再调用旧 release 覆盖此投影。请求 schema 为 route-context-release/1，新增 observation 指向清单 SHA，files 覆盖整个 pending（请求自身除外），实装 build.registered 须与清单一致。外部审批和消费字段见 verify.consumption。只读解包入口如下，REQUEST、APPROVAL 和收据摘要均须来自独立已核来源。

```sh
set -o pipefail
python3 -I -B -S verify.py native run "$REQUEST" "$APPROVAL" | cmp - receipt.json
```

该接口保留原 wavecheck.replay，核两进程、四局、逐局清场和回收。只有另行审核的独立诊断可产生 DIAGNOSTIC_ONLY。离线夹具另走 `verify.py fixture run "$REQUEST"`，不得传入批准。它走原选择、动作、个人生命、首终点和新联表读者，不伪造原生启动或清场收据。

## 验证范围

两条纯库 L 流各在一个进程中连续跑两局。使用手写权重、合成角色与路径点、原八件选路源码和真实 L 评价核心。每臂分别 3、4 个新请求，2、1 次无新排名返回，各 1 次缓存恢复。共 14 次请求、60 个候选，含空集、同拍到期、个人死亡、队友继续、两局复用角色和房号但远端边变化。开关观察的 runtime 与原旁文件逐字节一致，事件仅去除新增封口和各自进程号后比较。23 项故障检查通过，含在重新绑定票据和旁表后修改六列、跨局串席、错抽数、遗漏、错序、第三份旁表、错模型、远端边变化和异主路线。开发中修正过夹具类型导入，并把一次会同时改变选项的六列故障缩小到仅分数偏移，以验证数值拒收路径。

未验证真实 DDA 的运行时对象、回调与地图时序、宿主隔离、跨局 GC、实际放行和性能。临时编译件及合成数据不供实局复用。
