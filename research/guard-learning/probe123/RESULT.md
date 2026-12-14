# 123-E 清场后强引用诊断 · STOP

唯一原生尝试 p123-27255-01-N 已耗。进程内重现会话消失、世界、主艇和三名角色仍存活。诊断器在解析静态根时异常退出，未取得可复查的实局路径。公共根、独立根、真实覆盖和截断情况均未知，不能放行复用。原 122 PARTIAL 保持不变。

## 首差与证据

按包内 native/batch/events.jsonl 的 1 起行号读取。PID 48760 只有一次 boot，第 6 行绑定原 N。第 11049 行为第 5400 帧整局端点，另有 192 帧布置。独立读者核到 5401 个时点和 181 个原裁判样本。runtime.jsonl 共 1914 行，8 次新选、47 次缓存、8 次实发、8 次闭合、6 次反馈，N 复算最大差 0，模型抽数和更新均为 0。这些只核对故障前记录，无原生成功签收。

第 11050 行清场前托管堆 314172360 B、RSS 704315392 B、Gen2 计数 105。第 11054 行卸载中仍有 25 个事件，11055–11056 两次检查所列活动表均空。第 11057 行退出持有对象的栈并集中 GC 后，六槽为 [false,true,true,true,true,true]，对应会话、物理世界、主艇、h0、h1、入场者。堆 278341040 B、RSS 702631936 B、Gen2 计数 108。空表与对象回收是两项独立检查。

第 11058 行为首个托管异常 InvalidOperationException，原文为 “Sequence contains more than one matching element”。Paths.cs 第 54 行以程序集短名在非动态实例上 SingleOrDefault，匹配多于一个。调用链为 RunBatch → Trace → Find → Lookup。缺少逐组进度及失败程序集身份，不能断言哪个短名、加载上下文或字段触发。仅凭文件指纹无法证实运行期实例唯一。距 clear 18.9891 ms 即故障，不能视作扫描总成本。未产出 retention、路径复查、扫描后 GC 证据、round_end 或 done。原生额外释放白名单为空，未断开任何候选根。

外监护另记 exit before release。handoff.jsonl 仅有 challenge。boundary.jsonl 的 266 次存活检查均核身份、无 IP 和派生，wait4 同 PID 退出码 1，finish.json 独立确认消失、运行树删除和原路径指纹一致。进程退出未用作回收证明。子时钟冷启 20.533 s，加载 9.849 s、推进 10.043 s、清场 0.764 s。外部到布置 33.754 s、到 wait 44.834 s、含清场全窗 45.756 s 为各自累计观测，峰值 RSS 707293184 B。

## 增量与限制

先核 122 原包 SHA-256 b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43，复现原收据 f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa。对私有组件用 Cecil 离线读取静态字段声明及使用点。inventory.json 计 3969 项，native/roots.json 筛出 7 个程序集、76 个类型的 196 个候选，分 9 组。增加任务、内容、插件宿主、LuaCs、VCE 及委托等来源，沿实例字段、装箱结构和数组逐跳比较引用同一性。IL 中可见 _impactRagdoll 写入和 Finalizer 清空，不能据此推定持有。本局无证据表明已扫完任何一组。

清单限无类型构造器或具先行使用依据的声明。扫描不求值属性，跳过弱表、依赖句柄、弱引用、线程静态、开放泛型、部分运行时类型及非托管根。每组 56 层、约 63 万节点、450 万次读取、18 秒软限。每组每目标只取首条最短路径。首次遍历退出后使用弱见证，设计上再 GC 并从静态根逐跳重查，实局未到该步。无原始地址、目标对象值、堆转储、诊断端口或外部附加。

预封前 3 次离线元数据程序和 2 次无引擎 Flow，共 5/12 个受测进程。按每套 8 个目标、等值异对象、初始化器、属性、整流及重入共 13 组，两套加 3 组元数据计 29/48。常规编译及禁启动复核另列。开发编译曾漏写 DependentHandle 的命名空间，预封前改为 System.Runtime.DependentHandle。两套均确认静态直连、嵌套容器和订阅三条路径。短栈与仅弱引用消失，弱表和依赖句柄目标活着但不记强边，主动断根后重查拒绝，属性与初始化器计数为零。夹具没有同短名多实例覆盖。正式 0 预跑、1 启动、1 Boot、1 局、0 重试。未安装或加载学习模型，无训练、迁移、晋级或下一局。

## 禁启动复核

在原机解包后的 evidence 根目录，用原 HOME 仅还原沙箱文本摘要。不要调用构建、启动或原正向签收入口。负收据复核命令如下。

```sh
set -o pipefail
sh verify-stop.sh | cmp - receipt.json
```

先验 SHA256SUMS 和 dry 夹具，再强制核对冻结、原始 fault、交接缺失、回收与故障前记录。receipt.json 为事后拒收证明，不能替代不存在的 native/receipt.json。只读复核成功只表示复现 STOP。一次性消费标记镜像为 native/spent.json。包内不含引擎、资产和编译产物。

本轮新增目录 research/guard-learning/probe123/ 共 12 件。预封 9 件为 build123.py、spec123.py、Paths.cs、GraphCases.cs、Inventory.cs、review123.py、permit.json、CONTRACT.md、verify.sh，在包内 source/。停批后另列 reject123.py、verify-stop.sh、RESULT.md，在包内根目录。未改预封代码及历史材料。
