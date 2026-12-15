# 27255 开局耗时对照

只供同波四槽、每槽五局的私有源码投影。没有启动、批准、调度、优化器或写回入口。旧包与旧读者不变。离线测试不能证明实际节省了多少时间。

## 接入

在外层冻结、组装及独立重建时使用同一套调用。把本目录加入 Python 模块搜索路径后导入 `project_setup`。把 `sources()` 的三个相对文件名和散列并入原有源码表。按排序紧凑 JSON 加 LF 算得此子表 SHA-256 为 `4106080ecf927f92552bf03c20f6f656e816f409ce48ad6b61ec4a29d85c44d1`。

```python
import project_setup
pins = project_setup.sources()
# 在 Projection.native 返回后，登记 projected 全部文件、编译之前
native_hashes = project_setup.native(src.resolve(), phase=0)
# 在 Projection.finish / delta.install 后，导入 protocol、冻结 source 之前
reader_hashes = project_setup.reader(source.resolve(), phase=0)
```

两处都传临时目录。每次投影要求全新副本，拒绝重复调用或受检代码片段变化。返回值是各自两件实际文件的 SHA-256，外层仍须按原流程登记并核对整树。新增 `SetupProbe.cs` 须进入编译和归档，新增 `setup_audit.py` 须与 `protocol.py` 一同入包。在线与末次完整读者的共同检查点为 `boundary.review → protocol.inspect_round`。此处添加独立计时检查后继续原跟踪、回执、清表与残留核验。单独运行报告只提取时序，不能签收局或证明清场。

要求原整型 seed 27255、Trust.Cap=5、局键以 `-a-0-L` 等结尾，槽 a 至 d，零基局序 0 至 4。统一四槽都传 0。若仍分成两套本地 a/b，第一组传 0，第二组传 1，后者本地 a/b 分别对应全局 c/d。将 phase 固定进外层计划并在重建时核对，不从事件决定分组。

| 零基局序 | 允许省第二次 GC | 原两次 GC |
| --- | --- | --- |
| 0，单列 | a、d | b、c |
| 1、3 | b、c | a、d |
| 2、4 | a、d | b、c |

每槽后四局各两次。两组只在原生开局成功、已核对世界身份、尚未发出 loaded 的诊断点有差异。旧局 6 个主要弱引用和 11 类观察组的累计结构须符合局序，当前脚本已登记，旧主要对象须全死。双方都做第一次全代 GC 和完整终结器等待。只有分到优化组且此时托管堆在 (0,512 MiB] 内才省掉显式第二次 GC。超过上限时执行原两次，按预分组保留且另计回退。计数检查允许运行时自发 GC。原生世界重建、游戏内部 GC、脚本重启、异步任务、全部 Pump、固定步与角色准备原样保留。清场、局间、最终全代回收与全部弱引用/内存/身份门均不改。不能拿这个堆读数替代 RSS 或清场门。

## 原始证据与复核

从仓库根执行，要求同机的历史归档与既有编译元数据。临时编译目录自动清理。

```sh
D=research/guard-learning/map_setup
python3 -I -B -S "$D/report.py" baseline
python3 -I -B -S "$D/test_setup.py"
# 对外层独立核过的 run 目录做复读，二选一
python3 -I -B -S "$D/report.py" compare 0 "$RUN"
python3 -I -B -S "$D/report.py" compare 0 "$RUN_A" 1 "$RUN_B"
```

`baseline` 固定核两份 resident-quad 历史 ZIP 及收据摘要，从原始 events.jsonl 取五个时点，逐局比对收据内四个已有时点的行号、单调钟和区间。原记录无装艇、开局和 GC 内部时钟。以下为秒均值。

| 历史组 | binding 到 script_open | script_open 到 load | load 到 loaded | loaded 到 stage | 全段 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4 个首局 | 0.0144 | 0.0260 | 10.5816 | 2.1052 | 12.7271 |
| 96 个续局 | 1.9059 | 0.0094 | 4.8490 | 1.0686 | 7.8328 |

100 局由原全局时钟增量与实际布置步数反推均为 3 次非世界 Pump。原 Reset 循环无定时休眠。原生 TryStartGame 和 GameSession.StartRound 含世界生成，不能从旧记录推算各自开销。艇信息构造位于 load 前，缓存该处收益上限很低。没有缓存任何引擎对象。

新增 `loaded.data.mapSetup` 与 `stage.data.placementStart`，不增加事件行。仅用 NativeClock 的同进程秒值。报告按计时区间给出以下分解，父区间与子区间不能相加。

- `setup = script + selection + mapLoad + stage`。script 包含 binding 写行至脚本已打开的开销。selection 含校验及 vessel，后者精确包住 SubmarineInfo 构造和大厅选艇赋值。原生世界中实际艇实体构建仍属于 native。
- `mapLoad = native + gcWindow + other`。native 含 TryStartGame、完整开局协程、身份和前局检查。other 是事件与测量边界差。GC 区间分 firstGC、finalizers、secondWindow，末项含堆读取，在对照或回退时还含第二次 GC。
- `stage = prePlacement + placement`。前段含启动物品观察与布置指令，后段从 Stage 入口至 stage 事件，含角色生成、完整物理与位置核对、图和职责注册。核 183 至 536 个原世界步、0 至 120 次开局泵及两段 1/60 全局时钟。
- `compare` 从 `output/{slot}/capture/events.jsonl` 读四个独立 PID 的 20 局。保留逐行索引、时长和回退，按首局和后续分层，同序差取优化组均值减对照组均值。负值代表该时段较短。还需结合原监护的 RSS、清场堆、推进和全波墙钟判断是否把成本后移。进程并行竞争和引擎随机性均存在，不能直接外推吞吐。

`test_setup.py` 按归档的逐文件散列取已封存入口，替换为永远拒绝的五局编译占位 Trust，保留其余旧波业务实现，仅验证投影可编译，不能启动。使用 Roslyn 单核构建库，只将五个游戏依赖作为静态元数据。唯一执行的 .NET 程序只含 SetupProbe、NativeClock 和合成夹具。30 条记录覆盖四槽与双组投影、1/2 次 GC、边界回退、错位和拒错。测试调用投影内的读者新增语句，独立重建比对字节。未编译或运行其他线程正在组装的新四槽宿主，未代替其正式验收。
