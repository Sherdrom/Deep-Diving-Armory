# N8 双席追猎开发对照

基准为 `a04312729c6b63ef3d6c38be0d54a82d6c00fb24`。本目录只读固定 Git 对象和开局元数据。未加载游戏，未读取 test/hunt 对局、训练轨迹或评估成绩。**6 个开发评估候选，1 个布局，0 个验真开局，0 个最终留出，0 个训练许可。**

## 接线

文件符合 `native-eval-openings/1`。一次只交一份双局文件或事前确定的单个开局，每臂一个独占进程，不能把全表当成一个任务。两个进程使用相同组、开局顺序和配置。场景键、局键和进程实例键分开。不得在拿到成绩后挑组或换序。

| 文件与 set | 两跳，起舱→目标舱 | 一跳，起舱→目标舱 |
|---|---|---|
| openings-01.json · n8dev01 | 210058，377→367，经 368 | 210398，375→372 |
| openings-02.json · n8dev02 | 210442，124→990，经 125 | 211159，379→378 |
| openings-03.json · n8dev03 | 211450，20→125，经 990 | 211287，374→122 |

`openings-all.json` 为相同六行的归档索引。实际布局固定 `deep_meet_on_the_battleground1`，末尾有 1，类型 Wreck，艇文件 SHA-256 为 `6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412`。必须以文件和实装清单绑定，沿旧 seed 奇偶推图会加载错误布局。保留 N8 模板实际方向与配置，`side=-1`，猎手两名 `hunterKit=0`，入侵者 `entrantKit=1`。按 probe108/Probe.cs 的 Stage 顺序，请求偏移为 +70、+30、−100，实际首格房间仍要核。场景 seed 不等于引擎全随机流。

### 资格和来源

* 110-V 元数据重算含 39 条公开追猎登记、221 条预约或历史安排及 111463、111783 两个既有候选。262 条含重复，折叠为 71 个保守形状。连同哨站只保护编号的预约共 357 个不同 seed。包括 17024–17055、17152–17167，保留 27255 和 27262。只取发布清单及开局元数据，不以是否完成过来释放预约。旧 110/111 的判定不变。
* `duties/harness/maps.py` 中 C1/2 为旧训练、C3 为旧验证、C4 为旧 test，原无后缀 W 为确认图和已见 27255 训练图。旧图即使有新几何也不派。W 与 C4 两套路径一致、剔除已知形状后分别剩 28 和 0 个静态组，前者不表示旧抽图规则能发出。其余原划分不变。
* W1 仅判为**相对已核清单的额外布局**。核包声明、内部身份、两套图、居中有效图的匿名 1-WL 指纹和允许平移、左右镜像后的最大舱矩形重合。指纹相等或较小图重合至少 75% 即隔离。对 W 重合 4/34，文件和路径图有别。未完备的历史登记无法排除曾由别名、私有场景或其他版本使用。未获全来源审签、原生验真、独立地图和最终封存。W1 全图专供开发评估，其他几何也不得转作训练、调参或地图级留出。最终留出须另选从未进入开发和模型选择的布局并另行冻结。
* 重新实现 110 的房间路径逻辑。XML 原序，宽高至少 300×168，起舱度至少 3。原坐标和按加载中心偏移 (+8,−8) 的路径图均需吻合正跳数，禁同舱和距离回退。34 个舱给出单艇不同目标上界 33，仍要验加载后的实际 K≤64 和 ID 对应，静态路径不保证动态可达。
* 比较键为两个端点矩形的宽高、水平中心距离的两倍、顶边高差，正反取字典序较小值，保守合并翻转、平移、反向与别名，跨布局也排除旧形状。W1 静态剩 42 组。仅此图扫描 [210000,214096)，沿 `route_native.opening` 的 Random(seed+34712)、XML 顺序与层次回退，先取家和目标，再取两个 kit 和 side。N8 用 (s XOR s>>1 XOR s>>3) 最低位为 0，双席取 s//2 奇数，距离按 s//4 对 4 的余数映到 [0,1,2,1]。历史 27255 将猎手配置强制成 0，本表只取自行抽到对应三项的行。1024 行 N8 双席，40 行配置匹配，30 行不同舱且通过静态排除，按有向舱对先到先保留 20 行。
* 从升序组合中取首组一跳、两跳各三，12 个端点和 6 个形状均不重复。两层内各升序，一对一合并，两跳居前。不同几何不保证独立。210442 与 211450 共用中间通道，另列将共享最短路径舱的组并成连通块的敏感性结果。

## 两臂预登记

先核 L/N 和 L/L，再单独核 L/follow。三种问题分开使用新的同组对抗，不复用 A 的成绩。A 是预先指定的冻结学习版本。B 分别为原 N、已指定父版 L、同档主动手写 follow。在看成绩前锁布局、子集、重复数、两臂、构建、完整角色模板与模型/状态 SHA。L/L 另须由评审从父子原件核谱系并固定证明 SHA，不能从名称推断血缘。

* 对手统一为 ddacrew 队 1，awayactive、Team2、offensive。猎手均为 deep_ghost_hunter_elite 队 0、N8。核真实加载、阶段释放三人、请求配置和起始位置、角色唯一、单命、0 客户端、每局重置、完整采样、原始旁表、无训练、清场及签收。跨臂进程须独立。场景级对照不声称同 AI 随机流、同人物号、同观测前缀。
* N 是原站位选路。GuardSystem.cs 的 station/adaptive 选择 Learned，HunterPatrol.cs 用起舱宽度、可见队友选择 traversal 分支，冻结 traversal-v7 四项均为零，应为 route=6。原 N 依六项原打分和原破平，L 保留相同站位壳，改用受检冻结头。两者须验 station=Hunter、route=6、executor=registered、barrier=None 及动作实证，不能只核一个模式字符串。原资源摘要见 manifest。
* 主动手写 follow 沿 duties/patrol/route_native.py 的 auto follow。GuardSystem.cs 设 64 项 Follow，清除 station，Style 为 Original，GuardDutyController.cs 不建 HunterPatrol。接触与监听优先，有近期线索时搜索或调查，否则尝试最久未访邻舱。须两席均核实际 hunter、Follow 表及无 station/route，维持同模板其余执行条件。若做不到，阻断该对比。不能把 N 命名为 follow，也不能将手写臂强塞六列回执。未承诺现版工程支持 follow。
* 唯一主量为每个几何内同次完整任务的成功指示差 A−B，先平均同几何重复，再对预登记几何等权。逐局胜负一次，报告 B→A 四格、增失胜、完整对数及几何数，另按共享通道合并等权。同几何的重复、双席和帧不增加几何分母。仅在对内可交换假设下提供几何层全部正负翻转的双侧尾概率，含平局，不作多比较选优。六组即使全部同向，最小双侧值仍为 2/64。不能替代五人哨站、90 秒追猎的地图要求、净增至少 10 个百分点和原 p<1/60、p<1/80 门槛，不据此晋级。
* 首终局由 0 开始每 30 帧采样，依据 probe113/life.py 对 107 的单命口径。入侵者死亡或倒地且最后归因在两名猎手中即胜。首个满足胜、入侵者死亡、双猎手均死或 5400 帧者终止。只认具名死亡证据及后续引用，拒绝无证消失、提前补值、晚报同胜负、漏采和错人。动作完成、30 秒快照、死亡本身与同舱均不代替整局胜负。
* 旧有效数按非空新排名中 K>1、确实发出且非 censored 的执行计。恢复、重试和收件不新增决定。无决定但完整终局仍入分母。follow 无对应票据，诊断为 null。缺臂在 missing 标出，主量留空，退出码 2。畸形、伪绑定、截断等拒收并退出 1。完整输入退出 0。

## 命令

在本目录执行。前两个命令分别按固定 Git 对象重建并逐字节比较、独立 DOM 解析与全对最短距离重算。后者只从已核 110-V ZIP 读 census.json，可加 `--census /path/to/opening-isolation-110V-gENobMT4.zip`。小测试临时文件仅在库外。

```sh
shasum -a 256 -c SHA256SUMS
python3 -I -B -S openings.py
python3 -I -B -S verify.py
python3 -I -B -S test_eval.py -v
```

外部预登记示例。所有摘要为 64 位小写十六进制，先用 --seeds 锁定完整计划的有序子集，发给工程的每个 set 仍最多两行。比较 L/L 时另传 `--parent "$PARENT_MODEL:$PARENT_CHECKPOINT" --lineage "$LINK_SHA"`。重测数默认 1。由评审在结果前后分别封存计划与证据文件的字节摘要。工具没有发证或启动功能。

```sh
python3 -I -B -S score.py plan --series dev01 --comparison L/N \
  --seeds 210058,210398 --build "$BUILD" --profile "$PROFILE" \
  --child "$MODEL:$CHECKPOINT" > "$OUT/plan.json"
python3 -I -B -S score.py score --plan "$OUT/plan.json" --plan-sha "$PLAN_SHA" \
  --results "$OUT/results.json" --results-sha "$RESULTS_SHA"
```

## 计分证据边界

`openings-*.json` 是直接送入工程的开局契约。计分入口接收**审核后的只读投影** `n8-paired-evidence/1`。尚未读取工程在写目录或在原生 ZIP 上联调。可用 `python3 -I -B -S test_eval.py --plan` 与 `python3 -I -B -S test_eval.py --results` 查看同一手写输入。两份输出始终为夹具，不能用于放行。

- 顶层包含 schema、plan（规范计划文件 SHA）、source（fixture 或 reviewed-native-projection）和 games。每局用 seed、repeat（从 1 起）、arm（A 或 B）、game、pid、process（本次进程实例 SHA）、policy、opening、build、profile 绑定。opening 是清单原行，policy 是计划对应臂。stage 是实测字段投影，结构见 score.py 的 stage，严禁用期望值补实测。raw 为单局原流 SHA，receipt.sha 为单局签收项 SHA，整批收据可对逐局条目单独取摘要。receipt.opening 取单行按键排序、紧凑 UTF-8 JSON 加 LF 的 SHA。按清单 set、重复序号与臂核同进程，拒收跨臂共用、重复原流或重复签收项。
- actors 顺序 h0、h1、入侵者，life 取同局同 PID 的 life_start、life_end、life_removed、life_sample、life_endpoint，有序保留 kind、tick、game、pid 和 data，原 position.state、死亡 key、refs 均须保留。at90 只取 ticks、win 核对。tickets 从本局排名与执行表按原顺序投影 game、seat、seq、start、legal、target、issued、end、outcome，仅含非空排名，漏发为 null，空表与缺表不同。receipt 同时绑定原始 nonempty 和 valid。follow 的 tickets、nonempty、valid 为 null。
- 评审或工程验真层应先核传输、实装及资源、真实身份、全时钟、逐票原始行为与模型、采集和退出，再从已签原件产生投影。此计分器校验外部固定 SHA、关键字段、首终局、有效数与配对统计，不能凭单个自报技术通过字段、手写 SHA 或合成正例证明真实性。禁止派发未签场景、改标训练或把缺失成绩填作失败。
