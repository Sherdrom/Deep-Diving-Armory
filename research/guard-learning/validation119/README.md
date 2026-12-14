# 119-V 选路回调时段审计

基准 ecbccd4aca81fc06fe10ddac9bf4deede2767aa7。仅处理已签收的 115-E、117-E 开发记录。固定摘要见 source.py。两局共用 27255 开局，不是独立留出。无需游戏、探针、训练器或网络。

## 预登记

- 先核原传输包、收据、角色、执行版本、原件和消耗计数。以原 107 单生命每 30 帧的首终点 T 为界，t=0 仅核初态。分母为任务推进帧 1..T，各帧 1/60 任务秒。entry.cs 在 Step 前递增 tick，每步后记录 motion，每 30 步后 Poll。Evaluate 要求实际回调 frame==tick。通过事件票据、启动和末尾时钟对齐 journals。
- 主量只计已消费且非空的模型选择，在相同局、席、执行序号下，有原实发且 callback、callback_return、seek_return 全部一致的帧。每席每帧一次，另保留每次原始调用与行号。按执行序号看待同帧改道，上一目标的闭合不抹去它在该帧已返回的回调。无排名恢复另列有来源的回调，不跨执行序号归到原排名。缓存直接返回不产生新票。断链拒收。
- 实发窗口取首发至闭合的闭区间，两端均含，未发无窗口，同帧重叠按并集计。目标沿用、有效位移或模块控制权无法从窗口推出。送达只认后续本人 before.previous 与闭合原行完全相符。新输入、非空、多选、缓存返回、恢复执行、未发、重复发出、闭合类型、截止及送达分列。旧有效指多选且实发且非截止。
- 主集合分别给 h0、h1、任一、同时、均无，核四格守恒。另算每席及合并无新采样段。最长连续空窗并列取最早，尾段必须结束于 T，空段记 null。保留最大空窗内的原始裁判时点索引和 switches 行，列每席合法时点、缺项、原字符串分布。只描述 demand 逗号分隔第 4/5 字段与 GuardAction/CueKind 枚举名的一致性，未取得完整生成映射时不作正式职责解释。switches.next 是活跃执行期间写出的 GuardAction 名，非后继调用凭证。不同源同帧只作时钟对照，不插值，不推断接手模块或胜负原因。
- 方法一顺序扫描调用栈与状态，用逐帧标志记账。方法二按执行键从闭合、回调、票据反查，用集合与区间运算。两法须核全体回调的原行、回执、样本、逐帧分区、窗口、空窗、首终点和输入来源。首次不一致即停。上限两份存量、20 组手写测试、一次主核与一次独立只读复核。无拟合和授权。

## 使用

在本机长期库保留两份原 ZIP。解包本轮归档后进入内层根，执行 `set -o pipefail; sh verify.sh | cmp - receipt.json`。只读复核禁止写入、建连和子进程。复核使用独立反查代码，不重启原验证作业。每局两份材料分别为 *-scan.json 和 *-index.json，行号为原 JSONL 一基；区间均为闭区间，比例以 0..1 表示。

程序接口 `audit.evaluate(source, method)` 接受经调用方从外部固定的证据描述和 scan 或 index。先核原收据和原包，再传入含包名、包及收据 SHA、局键、几何、抽号起点、步号、模型及检查点 SHA 的字典（见 source.SOURCES）。程序从原始裁判、执行和选择证据确定实际时间长度与计数，无需给定 T。只支持这两种已验证的单生命、双席和全合法有序六列格式；新来源须另审，未证明兼容。

最小补采建议为在每席每帧最终移动仲裁处追加只读的实际接收模块标识，连同本帧已执行的路由序号或明确的无请求标记。空缺保持未知。

## 证据定位

- 每个 executions 项的 input 指向 runtime 的 route_inputs，前一行为 before，后一行为 ranks；对应 tickets 项的 choice 指向 events 中的消费行，前两行为 life_request、neural。execution 和 close 分别指实际开始和 actions 行。calls 中的 [行, 帧] 指 callback，往后两行必须为原样 callback_return 和 seek_return。同序号首次 seek 在前一行，无排名恢复的第一次 seek 在前两行。received 只指后续本席回执，null 表示未证实送达。cache 为 [enter 行, 原输入行]。evidence.switches 只列实际存证。
- gap.observations 的 event 是 life_sample 行，sameTickSenses 仅按相同帧和席位关联 ChoiceBridge.Sense，offset 是末尾 senses.observations 一基序号。field4/5 只取该席 DDARAID 的 demand 原名，逐席统计，未见填 missing。邻近交接仅给定位，绝不前向填充。专有序号、票据摘要只用于审计。
- 预登记检查点见冻结包 entry.cs 的 Pump/Play/Evaluate 与 ChoiceBridge.cs 的 RouteInput/Rank/Successor/Sense。两份包原读取器先在本机独立解开按禁启动命令通过；新脚本不加载原包代码。源码仅承认两个已签收的版本。新证据不在本批范围。运行手写校验可用 python3 -I -B code/fixtures.py。只读核对仅用 Python 标准库。
