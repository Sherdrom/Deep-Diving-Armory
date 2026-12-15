# 本人任务与交互取证

本目录是[独立验收预案](PLAN.md)的只读实现。无引擎检查不能签收实际对局。

## 生产入口

只平铺 `authority_reader.py`。宿主须先核原始封印、角色注册、单命裁判、四头及 G1、空间与执行流。按局向 `review_authority(*, game, mode, actors, graph, modules, joint, runtime, events, records, authority)` 传原序数组，不得按帧合并或重排。返回 `intent-authority-review/1`。错误直接拒收。独立解包从原件重做，不能引用在途缓存作结论。

* 以联合流已发行数重建本人最近采纳的提案、任务、执行和席内事件。每次实际跨舱回调配一对 pre/post、原生返回、G1 seek、G2 gate 与一次后继或截尾。最终舱内微调及未发请求不消耗跨舱编号。
* 尝试按全局调用栈匹配对象、本人、来源和返回。早于本次回调的外部调用、回调中的本人调用、嵌套与 G2 调用分账。观察器看过、原方法实际运行、返回为真、后续选中及攀爬各有独立证据。不能由调用栈确定原生函数内部走了哪一条分支。
* 实际首个阻断条件须与原 G2 事件及可复算位一致。未运行的 getter 保留未知。相对坐标与世界坐标浮点消减次序不同，几何阈值边缘 0.01 以内保留原比较值，不宣称可由相对坐标独立判定。只有下一帧本席仍同任务且位置与 life_motion 逐值相同才列身体后继。再查后继后首份本人观察和提案。若更早已有决定则单列，禁用较晚记录填空。
* `byTask` 和 `leases` 的单位是已提交任务，可交叠，包含零回调任务。`counts` 是逐次计数，`first` 是互斥的跨舱首因，`unknownFlags` 记录未取值位。例证行号均从 1 起，`callback` 指 runtime，`motion` 指本人所在局的 events，`proposal/graphSeek/observation/decision` 指 graph，`module` 指 modules，其余事件序号指 authority。正链指同物返回真、后继选中并攀爬、同任务观察可见反馈及再次决定。`began_climbing` 才另要求之前未在攀爬。失败后无模块重试只限本次回调。

## 纯库复核

在本目录给出工程语料根目录，含 `{active,shadow}` 各 40 例和 `extra/{active,shadow}` 各 6 例。纯库没有世界，只有测试程序 `bcl.py` 会构造位置、死亡、移除和最后时点占位。生产读者不使用这些占位。

```sh
python3 -I -B -S bcl.py "$CORPUS"
python3 -I -B -S test_reader.py "$CORPUS" -v
```

使用长期包 `patrol-authority-offline-20261216-f9378a8c.zip`，ZIP 摘要见 [预案](PLAN.md)。解包至空目录，`CORPUS` 取 `evidence/samples` 绝对路径。在 `evidence` 执行 `sh verify.sh | cmp - receipt.json` 只核原离线版。终审另用本目录两个命令。

92 组先核原 `review_game`，再核 104 个任务、296 次回调、39 对尝试及返回、1,262 行旁表。包内初版明细摘要为 `917a13389403e625071a1b6e2ba03fc61adb421d8857cfdcc559b4ca6112b4ea`。终审另区分原方法运行、未运行和观察器是否写入，明细摘要为 `f1005410bb59a8db4f5219cd7298a041b179626bd8883df8ef11dbd57bdfcf5e`。9 组专项测试含 42 项定因拒收，另有合成的同物、异物、占用、未实际调用及有无后继对照。开发中错帧先被联合时序拒绝，已调整测试预期。早期 88 例语料不含移除和无任务样例，仅可复跑对应子集。

旧四局 9,885 个跨舱回调可按顺序、席位、帧、目标和执行号与两层事件逐一对应，缺少新旁表，不能补作交互返回。真实钩子次序、原生位置、自然机会和清场仍待独立证据。
