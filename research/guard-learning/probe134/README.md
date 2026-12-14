# 134-E 单冷局清场诊断，离线待审

范围仅含 27255、原生 N route-v6、单命、一个独立键 `p134-27255-01-N`。本次执行权限为空，旧许可无效，不涉及模型、训练时钟或更新。编译后的 Probe 只作 PE 静态检查，绝不由这里启动。

## 禁启动复核

进入脱敏包的 evidence 目录，保留长期库原 131、132、133 三个 ZIP 的文件名与字节。无需临时构建目录或外置审批文件。

```sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
```

校验器禁子进程、动态本机调用、网络与写入。它重建源投影与精确作业，检查负例，另从五份锁定的原始行按独立期望核对身份、成本和逐跳结果。三份 ZIP 的固定摘要见 project134.py。只读复核不再次编译或运行 C#。解包前先用评审记录的外部 ZIP 摘要校验整个包。

## 证据位置

- request.json 是内容待签清单。计划、单作业、未授权描述符、内容冻结和编译结果分别为 plan.json、jobs.json、permit.json、freeze.json、build.json。entry 只绑定新 Probe.dll。host 和 observer 为要求复用的 131 摘要，未重建、未执行。
- coverage.json 对 196 条旧声明按程序集、声明类型、字段筛出 34 个原读位置和 19 个无类型初始化器字段。53 项互不重复，旧目录其余 116 个无精确读点、20 个无实例和 7 个受过滤或只有数组转换的字段不进入搜索。实装行锚、投影源码摘要、声明行、模块摘要与 MVID、预期轮次及真实使用类型逐项给出。36 个 token 有旧静态记录，其余 17 个只能由已钉住 PE 的运行期声明核验，不假装提前已知。instance、context、witness 为 null 表示原生未测。
- Scope.cs 只取声明元数据。取当次实际 GameMain、DebugConsoleCore、PatrolBridge 所属程序集，按引用、ALC、模块、声明字段与轮次绑定。已有读取完成后才记见证，缺读时拒绝，不从相邻读或派生型推断。无初始化器组须实查 TypeInitializer 为空，允许诊断取值不等于已有读取见证。程序集同名副本只在实例清单内展示。原读点有条件，例如未达到正常卸载条件时跳过 scratch。没有增设强制初始化。
- 五份 jsonl 是 BCL 合成记录，PID、时钟和 RSS 是夹具常数，不能作机器采样。真实 C# 共用 Cycle.Finish、全代 GC、Identity、Reads、Scope、Fair、Paths 与独立 Replay。仅夹具注入回放前断链回调，替换游戏布置、内存计数和退出管道。strong 第 3 行和 observations.json 内 first 给出三跳，cut 保留断开的首边。shadow 是同一 PE 的另一加载上下文独自读取，stale 是旧轮读后失效，empty 无存活。rejected 与 truncated 记录拒因。trial.lock 以采集时投影的源码前缀封印，之后追加的 supervisor 函数仅生成外部监护与读者，不改变编译输入。
- 上限逐组 150000 节点、1000000 读含重验、深度 56、3 秒、每次 32 步。每根列工作、剩余、拒因和丢弃数。保留原生起始存活与再 GC 后位图。截断分支不出证，已完成的其他分支仅可定位。无命中、截断、缺证、旧对象存活或活动表不净均不得放行复用。无存活仅能完成本次退出，始终 canReuse=false。

## 接入边界

project134.project() 返回 14 个原生源和隔离的 8 个纯库源、字段表、材料及冻结来源。project134.supervisor() 投影包内 source。生产以 131 的真实 EndGame、撤回本次注册及 Probe 自有桥计数复位为界，保留隔离检查和原裁判。不主动清空游戏静态缓存，不删映射、升级引用、主艇槽或手工置空 session、spawner 等根。原 131 主动清空后的状态与此观测点不能直接比较。非零活动表先保留诊断前缀，原读者仍在给 ACK 前拒绝。诊断不改变内存压力保护、身份检查、禁止网络与派生、双向释放、wait4、消失复查及 finally 清场。受限搜索不能排除其他静态字段、句柄、线程或未锚定程序集。

仅供新批准前的构建方了解重建步骤。在仓库根使用全新库外临时目录，在已批准的离线构建额度内按以下形式调用。每次 build 消耗两次编译，collect 消耗五个串行无引擎进程。本轮额度已使用，复核只运行上面的 verify.sh。

```sh
t=$(mktemp -d /private/tmp/dda-offline134.XXXXXXXX)
s=research/guard-learning/probe134
python3 -I -B "$s/offline.py" build "$t"
python3 -I -B "$s/offline.py" collect "$t"
python3 -I -B "$s/check134.py" package "$t/evidence"
```

后续另审须先检查原始指纹、冻结实际路径和私有树、host、observer、沙箱传输及还原、独占消费入口和最终部署冻结。除新入口外应逐字节匹配 131 旧树，内存中只把已先核实的新入口摘要映射回原值再对照 4391 文件总摘要。新路径和实际主机签发均不包含在本轮内容冻结中。外部评审需另钉完整部署六元组，不能把内容提案、旧审批或夹具当作授权。本包不提供原生调度或签发命令。没有实局、真实残留数或真实持有链结论。
