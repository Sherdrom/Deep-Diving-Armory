# N8 运行时接入预检（第 93 轮）

本轮只检查可接入性。小程序使用合成引擎表面与独立合成末态，所有数据永久不具原生训练资格。另一份真实研究构建只做离线编译和元数据读取。

## 如何接收

在 duties 目录用 Python 3.9+ 导入 `harness.runtime_link.stream`。输入是按顺序逐条交付的字典迭代器。只在迭代到末尾且外层证据摘要验过后签收。当前只接受明确标为 synthetic 的双席 N8 数据。

```python
from harness.runtime_link import stream
for event in stream(incoming):
    if event["kind"] == "input" and event["model"]["candidates"]["usable"]:
        consume_local(event["model"])
    store_audit(event)
```

每段先登记 game、opening、geometry、hunters、entrant、source、version。运行时每行由同一 PatrolBridge 写出 episode、ordinal、frame、channel、data。收端在读取 ranks 前即交付 input。子进程只经管道逐行索取，一次 NEXT 只换一条，发送端在当前 input 交付前不会给它排名。输入后的 select、request、close、verdict 分别是选择、已证发出、动作结束和按局结算，仅供审计。个人 model 沿用 88 和 89 两组独立语义与掩码，不向模型传编号、帧号、目标、总分、其他席私有数据或未来回执。空集不造选择，缓存恢复仅起新执行。回执按同席已闭合的完整内容与 previousSeq 双核，同帧也受调用先后约束。

时间源仍是 Clock.Prefix 和 Progress.Postfix。插桩在 HunterPatrol.Choose 的内外边界、BeforeDecision、RouteInput、Rank、Decide、Seek 及其实际回调、Dispatch 返回、Drain 和 Stop 写出。入参同源，不以到达目标推算是否发出。真实 N8 代码另有 Successor、Context 和 Sense。允许已知的 switches 作审计记录。无登记、同局重入、跨席、未知通道、无目标非规划返回、丢回调返回、失败派发、fallback、缺闭合、倒序、重复、来源未绑定或裁判不全均拒收。无决定仍有独立终点。整局截断用独立缺失标记，动作 censored 不等于整局负。只支持顺序单线程回调，不保证并发、重入、跨进程日志拼接或断电恢复。摘要只能证明与预封来源一致，不能给不可信来源背书。

## 两项证据

1. 用第 92 轮同 8 段环境，仅新版本一次，共 27 次 Choose。引擎替身只提供图与对象、时钟、调度、位置、消息及空回调体。EngineFixture 不发调用证据。观察器每局只读三字段注册，不读世界脚本。独立裁判在末尾交付原合成的 ticks 与 final，重算 win，再用原 hunter_end 检查。收端没有文件读取权，提交 receiver-seal.json 后才由审计进程读取 92 的原始对照。逐条核对，旧 world 无对应项，旧 endpoint 单独验。新 ordinal、seek_enter、callback_return 单列。个人开头仅换轮次与契约名，其他记录全等。另以每个排名前缀终止供数并改写其他席非输入字段。脚本以外的独立复核、文件负例均不开局。
2. 复用原 stage 的四个补丁和研究脚本的字面插桩，不执行原脚本。库外副本中保留真实 GuardSystem、GuardController.Tick、GuardDutyController.Decide 与 N8 研究路径。8 份共同源码与小程序按字节匹配。MacServer 项目只进 CompileIsolated，限本地包缓存及 VCE 引用副本，禁用联网源、部署复制和启动。核实际 Compile、ReferencePath、EmbeddedResource、IntermediateAssembly 与静态方法调用。ReadN8 用 PEReader 读元数据及调用指令，不加载目标程序集。完整副本至多编译一次，未运行。两项都通过才报工程通过。正式异常停止留证，不补跑。

## 仍缺的原生证据

未来须另行授权两席 N8 运行。接入处由研究调度在 Arm 前提供隔离输出目录和每局登记，按真实生成的角色 ID、构建、模式 N、种子、几何、时间基准关联。现有 patrol/action_smoke.py 的独立 hunt.play 返回值写 referee.jsonl，结束账本写 episodes.jsonl。未来应在采集源明确把唯一 episode 绑定到 referee，不能只按行号或时间猜配。按 failure_timeline.review 检查 fixture、阵容与版本、无干预、两席排序、entrant、起始位置、counts、闭合完整、帧端一致。只用 at90.ticks/final/win。每 30 帧核终点，到 5400 帧或符合早终条件。目标倒地或死亡且最后归属任一追猎席才胜。缺失、跨局或裁判矛盾拒收，不以顶层 30 秒、同舱或动作完成代替。运行时采样、真实转向回调、真实任务终局、负载与无干预性仍待同局核验。未启用原生入口或训练，也未改变五人哨站及 90 秒追猎独立验收。
