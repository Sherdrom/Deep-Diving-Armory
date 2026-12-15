# 四槽同步试验的独立复读

从仓库根目录执行。唯一业务输入是外部已核准的一份完整 ZIP 和它的 SHA-256。没有解压、动态导入、执行包内脚本、访问现场、写状态或发证的路径。命令使用本地标准库及已有的 `validation_series.summary` 和 `validation_endurance` 纯读函数。主读者不接受旧双槽包，不会自动扫描目录。

```sh
python3 -I -B -S research/guard-learning/validation_sync4/audit.py \
  "$ZIP" --sha256 "$SHA" --work-seconds "$WORK" --elapsed-seconds "$ELAPSED"
```

外部秒数可省略。WORK 为外部计时的全部工作命令墙钟之和，ELAPSED 为从首命令开始到末命令结束的含等待墙钟。缺值输出 null，外部计时只能检查大小关系。加 `--compact` 仅省略输出中逐局明细。完整一致时退出 0 并输出 `SYNC4_AUDIT_MATCH`。缺槽、中断、资源或数值不符时退出非零，标准错误给首差，标准输出无产能。仍须用工程原全量读者独立签收。

## 证据与分母

- 限 `evidence/run/` 下的 `sync-four/1`、`isolated-sync-four`、单组 a/b/c/d、每槽五局。外层 `evidence/receipt.json` 必须是 `PASS_PRIVATE_SYNC4`。核请求、研究域、声明和消耗记录、构建及每槽实装、PID 与出生、四端冷开和每次清场会合。仅比对包内审批引用与已给定的文件摘要，不访问外部登记或判断许可时效。
- 按 PID 顺读 events、runtime 和旁表，逐帧核角色和资格、按 30 帧证据重判首终点。逐票核原序六列、全合法掩码、目标与实际执行、回调和闭合、上一回执。每次闸口重建包含 LF 的字节偏移、累计摘要及新增行数。首段含冷开，后段含上局 ACK，结束于本局 round_end。最后 ACK 和 done 另核尾摘要。gates 中的重复读取量是前缀与增量的理论字节及行数差，不折算成节省时间。
- 仅接第 219 步已知父版在独立域的游标分叉。每批四个新流按槽 0 到 3 编号，第 k 个新请求占 start + 4k + slot，空集与强制也消耗。缓存、恢复和回执不另耗号。下一起点为 start + 4 × 最大请求数，逐批列出 used、skipped。每个已消费多选进入分母为四局的数学复算，旧有效数 valid 单列，不筛未发或截尾。全批无多选报 NO_SIGNAL。
- 用分值、softmax、逆 CDF 和 64 项解析导数复算。每局每维先用 math.fsum 合并多选，再乘该局唯一回报。四个有符号向量逐维 math.fsum 后除以 4。逐槽与批次均核规范 JSON 加 LF 的 SHA-256，校验速度与 0.5 倍父速度之差、权重与父权重之差为 0.24 倍新速度，绝对误差上限 2e−12。五次单链私有提交到第 224 步，16 次换版逐票绑定。shadow 表示上一版本用当前固定输入和同抽数重算的差异，不能沿用分叉后果。不会调用更新器或生成检查点。
- `workers.*.games` 列原始 mono 秒数、行号、释放引用、阶段时长、布置阶段的世界计数差、终点及资源。setup 为 binding 至 stage，拆成 binding 至 load、load 至 loaded、loaded 至 stage。mapLoad 已计入 setup。若全部 20 条 loaded 附加 mapSetup 对象，另列摘要及字段数，内部子项语义留给专用审核。没有附加计时则保留缺测。
- advance 为 stage 至 life_endpoint，clear 至 clear 行，diagnosis 至 retention，pairWait 至 round_end，gate 至 ACK。另列 ACK 后到 between 或 final，和进程准备、首绑定、退出、删除。跨进程仅用同一主机 mono 时间轴，在 window 内按半开区间计算各阶段 0 到 4 槽并发秒数、并集与共同交集。批次 envelope_s 是最早开始至最晚结束的跨度，可能包含空档。逐批推进交集之和须等于全窗四端推进重叠及原签值。单进程 wall 对照分开，提交方只做其自身时差，不跨钟相减。推进区间重叠不能证明四核每时刻都在计算。
- 逐次绑定 peer1/2/3 与紧邻前槽，核三个至少 4 秒的间隔、监护与释放采样、资源账本和退出。单槽、AB/CD、总 RSS 分别限 1.5、2.5、4 GiB。采样合计使用各槽最新已记录值，列最早样本的年龄。wait4 峰和另列，不宣称同刻峰值。warning 允许，critical 只容许非准入点连续不足 5 秒。过程窗 600 秒、总窗 900 秒，监护样本每槽最多 4872，合计最多 19488。
- rates 分开列原始窗口、完整命令运行、含构建、外部工作时间和含等待墙钟，分母为 20 个完整局、5 次私有更新，另列任务帧和多选。仅作现场记录复核，不能外推持续产能、训练许可、对局强度或正式发布。

## 离线测试

```sh
python3 -I -B -S research/guard-learning/validation_sync4/test_sync4.py -v
python3 -I -B -S research/guard-learning/validation_sync4/test_sync4.py --legacy-ten \
  "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/resident-ten-20261215-en7d77d8f392be.zip"
```

首条是纯内存手例，包括非对称四槽和 64 维中心差分。第二条可选，仅对钉住摘要的历史两槽各十局交叉验证共用读取层、单局梯度和旧双槽算术。成功回显 LEGACY_ONLY 和原始行数，不能代替四槽端到端实测。

## 首包复核记录

四槽主包的工程收据与解包复读均通过。独立读者首次核对工作进程的 claim 时返回 BLOCKED。公用函数 `fields(obj, label, **expected)` 已占用参数名 `label`，而 claim 和 permit 的槽名字段也叫 `label`。首版没有产生独立结果。现用 `labeled` 先按类型和值核槽名，再调用原函数核其余字段。新增测试覆盖四槽、两类凭证、缺失、错类型、错槽和其他字段冲突。复读使用同一份原生 ZIP，未重新采集或优化。原始诊断和初版读者随计时包保留，复核指引见[短测记录](../sync4/RESULT.md)。
