# 路线意图旁路

仅做离线推理和私有源码投影。生产选择器、原六列、随机域、票据、回执与执行器没有控制接线。本目录没有授权、启动实局、训练或更新入口。

## 调用

在仓库根执行。编译器使用本机 Roslyn、C# 12 和 .NET 8 引用包，单核、无还原。输出目录在 `/private/tmp`，第一条命令打印 DLL 路径和 SHA-256。本机使用 .NET 11 执行，runtimeconfig 允许向前兼容。

```sh
D=research/guard-learning/intent_port
python3 -I -B -S "$D/build.py"
DOTNET_EnableDiagnostics=0 dotnet "$DLL" "$MODEL" "$SHA" "$EVENTS" "$OUTPUT"
python3 -I -B -S "$D/check.py"
python3 -I -B -S "$D/compile_dda.py"
python3 -I -B -S "$D/project_intent.py"
```

SHA 是外部指定的模型原文件小写 SHA-256。模型为紧凑、排序、一个结尾 LF 的 `patrol-intent/1`，宽 16，`enter-prefix/1`，route 固定为 `a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e`。矩阵最后一列为偏置。允许 1 至 32 个二元头，名称匹配 `[a-z][a-z0-9_]{0,30}`，不能与四个权重矩阵重名。生产导出应有 renew 和 move，通用读者也支持其他子集。模型内的 route 标签和模型 SHA 均受检，实际加载的底层路线版本仍需外部独立核对。

事件为逐行 JSON，每次 HunterPatrol.Choose 一行，含缓存、空排名与同帧调用。本人 call 从 1 连续，按 game 连续换局，已结束的局键不能再出现。下例第二行预测才使用第一行所选六列。

```json
{"game":"g","seat":"h0","frame":2,"call":1,"origin":10,"ranked":true,"goal":20,"options":1,"selected":[1,1,0,0.5,1,0.4]}
{"game":"g","seat":"h0","frame":3,"call":2,"origin":10,"ranked":false,"goal":20,"options":0,"selected":null}
```

非排名时 options 为 0，selected 为 null，goal 只能是 null 或本人上个目标。新排名 K=0 时 goal 允许 0 或 null，selected 为 null。K 为 1 至 64 时须有正目标和六个 [0,1] 内的有限值。每次先以五个 enter 字段执行预测，后四个字段只交 Complete。输出逐行包含 game、seat、frame、call、x、h、logits。概率可用 Prediction.Probability 取得。EVENTS 和 OUTPUT 各可为 `-`。文件输出须指向新文件，成功时原子改名，失败时丢弃临时文件。标准输出可能保留失败前缀，必须检查退出码。

## 旁路与边界

`project_intent.project(sources)` 接收八份钉摘要的 N8 源文本，返回新的文本字典。用 `original()` 可从现有研究源恢复输入。保留 HunterPatrol、PatrolRoute、RouteCapture、PatrolChoice 和 ActionExecutor 原字节，只在 RuntimeTap、ChoiceBridge、PatrolBridge 插入观察调用，加入 Intent.cs 和 IntentHooks.cs。完整插件编译命令仅在一次性隔离目录生成中间库，不加载产物。

默认关闭。未来私有宿主若另行获准，可在每局 PatrolBridge.Start **之前**给当前 AppDomain 的 `dda.patrol.intent.shadow/1` 放置 `Tuple.Create(modelBytes, expectedSha, (Action<string>)sink)`。Start 取走并清空槽，下一局须独立配置。sink 只收本人 enter 预测的 JSON 字符串，不返回动作，不得重入游戏或修改状态。宿主负责绑定底层模型与输出身份、及时落盘、流关闭和异常清场。任何契约错误都抛异常，不退化成虚构值。

在原 enter 记录前按本人 chooseCalls+1 预测。原 evaluate 返回后暂存实际下标对应六列，原 return 记录后核目标并提交。缓存也更新上次目标和时钟，保留上次新排名信息。只读取原有选项及其六列，不读取他席内部状态。旧实现已经把可用的共享信息编码在六列中。每局创建新状态，只持有值副本。原 IsDead 或单命记录确证死亡后拒绝新请求，不将倒地视为死亡。Stop 清除旁路引用。九字段 CLI 流没有死亡事件，无法从流自身证明存活，实局还须原生命期核验。

`OfflineChoice.cs` 只编入 CPU 测试和驱动，不参与 DDA 投影。Enter 与 Complete 之间可调用 `memory.Choose(turn, canKeep, canRank, interrupted, experiment: true)`。默认 Legacy。仅在同次未提交预测、两个许可都为真、无打断、本人目标未抵达且有 renew 头时，按缓存的 renew logit 非负返回 Renew，负值返回 Keep。该函数无抽数、无状态提交、无执行。CLI 始终只输出预测。

`check.py` 使用手写矩阵、独立 Python 数学和 BCL 模拟世界。两局使用原始 N8 选路与已有合成 L 选择夹具，逐字节比对未投影、投影关闭、投影旁观的原始文件，再从原 runtime 还原输入比对 CLI。未使用真实模型或实局记录。实际宿主装载、许可、运行时成本及实局对照均未验证。
