# 第 118-E 轮 · 多代计划与离线复载

本版仅可执行明确批准的纯策略夹具。原生批准集合为空，旧局的许可已用尽。第 10、11 步均为手写测试值，与真实训练线无关。无第 10 步真实更新、原生加载或游戏效果结论。

## 禁启动复核

先从独立渠道核对 ZIP 摘要，再在解压的内层根使用原机 HOME 执行。只读核验不依赖临时副本或游戏。沙箱路径按继承的 Evidence 规则在内存还原，传输文件先由 SHA256SUMS 逐个校验。

```sh
sh verify.sh | cmp - receipt.json
```

总收据给出四个新进程的 PID、计划、状态、策略、步数、起止号、抽数、下标、首个多选分数、最大误差与回执序列摘要。各目录的 fixture/events.jsonl 是实际 CLR 发端，fixture/runtime.jsonl 是事前构造的合成回调与缓存带。boot.fixture 为真，游戏、世界和内容字段是兼容旧格式的合成元数据。没有加载游戏程序集。单命和退出沿用 117 冻结夹具和 115 监护。个人回执看 stats.deliveries，普通缓存返回看 stats.cached。早退拒错只查 fault、首错、wait4 和清理，不能作为完整交接。开发首差原件见 bad-motion 和 development.json。

## 草案和只读检查

以下命令以工程根为当前目录，PACK 为外部核过的归档内层根。检查现存草案只需第二条，第一条可将相同输入写到尚不存在的库外目录。替换新局键后必须由审阅方独立提供新的 PLAN_SHA。命令永不启动策略或游戏。

```sh
R=research/guard-learning/probe118
python3 -I -B "$R/lineage.py" draft "$PACK/inputs/native" p118-27255-review "$OUT"
python3 -I -B "$R/lineage.py" inspect "$PACK/native-draft" a7d643ce3c509aee157c76cde5ef2762114400a85f46ee02bcc66af6a540fae1
python3 -I -B "$R/lineage.py" inspect "$OUT" "$PLAN_SHA"
```

也可将 R 指向受信归档的 source 目录。draft 生成未经批准的 plan.json、jobs.json、state.json、policy.json、parent.json、lineage.json、authority.json 和 receipts/。inspect 核实全链和独立传入的计划摘要，不发放许可。gate DIR native 在本版一定拒绝。只有 gate DIR fixture 能识别发版清单中的三种精确夹具计划。不同目录的记录不得相互拼接。

## 交给下一代的格式

输入由受信发布的 authority.json、待验的 lineage.json 及 receipts/ 组成。摘要均为 SHA-256。规范 JSON 使用 UTF-8、键排序、紧凑分隔符、ASCII 转义和末尾一个换行。原始收据按原字节哈希。完整可读样例在 inputs/native，手写扩展在 inputs/a10、inputs/b10、inputs/a11。

- six-lineage/1 的 root 是 110 finish.final 的完整状态，links 按生成顺序逐项保存 source、update、model、state。model 必须逐字节等于 state.model。每跳仅一个已签收的 27255 单命双席开发局和一次直接更新。无信号跳步、跨种子、其他任务和多局合批不在此契约内。
- source 的 kind、episode、archive、receipt、record、job、state、policy、start、draws 绑定来源。job 固定是把局键标准化为 p117-27255-01 后的调度模板摘要，局键另核。draws 使用整局所有新请求。archive 为原采集包摘要，receipt 为其原始收据摘要，record 为整局摘要。
- update 的 kind、archive、receipt、source、previous、parent、oldVelocity、state、policy、velocity、optimizer、step、seed、start、next 绑定更新。source 是上项摘要，previous 与 parent 分别是父状态和父模型摘要。oldVelocity、velocity 和 optimizer 分别取父动量、子动量和优化器对象的规范摘要。next 必须等于 start 加 draws。archive 和 receipt 指独立核过的更新包和更新收据。两份原始收据以各自摘要命名为 receipts/<sha256>.json，不从外部记录导入代码。
- 审阅方应独立解包重判采集来源、行为模型、整局、实际抽数、授权消费、优化器证据及真实父子检查点，再将核准的规范数组 [source,update] 的摘要和 kind 加入受信发布的 edges。收据格式由审阅侧做映射，加载器核原字节和这条独立登记的映射，不推断任意未来收据的字段或更新算法。117 已消费的采集收据仅供核对，不具有更新证明。未经审核的后继不会生成草案。
- 发版方独立安装 authority.sha256，随只读代码分发。来件中的 authority.json 必须匹配此锚，不能把来件自报的哈希写回锚。一次发版可批准多个深度，装载不改源、不切根。当前 C# 构建内嵌同一清单摘要，更新受信清单需重建发布物。新运行许可仍须单独审批精确计划并接上独立原生安全预检。本版 C# 只接受 fixture，禁止拿来执行原生局。

## 工程文件

lineage.py 和 authority.sha256 负责 CLI 与发布信任。Session118.cs 逐跳核验后交给原 DecisionPort。assets118.py、build118.py、flow118.py、suite118.py 负责受信数据映射、纯策略编译、受监护执行与预算。review118.py 和 verify.sh 负责重判。CONTRACT.md 和 README.md 记录判据和接口。仅此十一件为工程新增，模型、夹具记录、生成源与清单均在库外。
