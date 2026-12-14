# 第 115 轮 · 退出交接与单局 v2 候选

**工程 PASS，待独立审核。** 唯一实局 p115-27255-01，107 已见开发场景 27255，仅限训练管线开发。原生预跑 0、正式 1、补跑 0、训练和更新 0。不得计入留出、晋级或原生验收。111 STOP、112 PARTIAL、114 STOP 不变。

## 禁启动复核

先核评审提供的 ZIP 摘要。解包后进入含 verify.sh 的内层根，在本机同一用户下执行。此入口以 Python 隔离模式、禁字节码、只读审计钩子重建原收据，禁止启动进程、网络和写入。前置 shell 仅做清单校验并调用读者。SB 文本中家目录已脱敏，读取时按本机家目录在内存还原。无需游戏、编译树、原包或启动命令。

```sh
sh verify.sh | cmp - receipt.json
shasum -a 256 freeze.json assembled.json episode.json receipt.json bindings.json
```

| 内层文件 | SHA-256 |
|---|---|
| freeze.json | 4c551d65f6cac9884794df4244908b2babe987838eacf3e1f3c074d1a5a2e3f9 |
| assembled.json | 8a1f5dde589698b57ca8a23f2c90be47fcfd8731b7e7daf7587f7ddcb7ffb1f9 |
| episode.json | 7e053ba0ca67d35cc86c8e90a4a0ef8b815b7336520083c139c833736ed2f677 |
| receipt.json | 0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb |
| bindings.json | ca04fd36d05cac088a2b94549017195e3beb6b42bb36623425f51eb0ff51af59 |

## 审核与读取契约

- jobs.json 只有一项，lifeRule=n8-single-life/1。source.json、engine.json、freeze.json、reference.json、prior.json、precheck.json 分别绑定源码和依赖、引擎指纹、预封条件、107 布置、历史构建和预检。policy.json、state.json 是 110 primary/model-8、finish.final 的 state-8，种子 110。initial.json、original.json 仅供同请求对照。禁止载入 113 的第九步。
- assembled.json 是 life.assemble 原输出，trainable=false。episode.json 仅在完整签收后把 trainable 变为 true。receipt.json 的 trainingEligible=true 仅指质量，authorized=false、updates=0。bindings.json 只是 native-grant/1 待审模板，folder 为内层根点号，journal 为字符串 27255，另含局键、计划、来源、冻结、记录、收据和裁判摘要。外部审核需独立绑定整份清单与行为起点。113 AUTHORIZED 仍为空。禁止以模板自授权。
- 原生 27255/ 下有 intent.json、policy.sb、guard.jsonl、handoff.jsonl、boundary.jsonl、watch.json、events.jsonl、runtime.jsonl 以及 starts、route_inputs、ranks、actions、switches、closure、senses、positions 各自的 jsonl 旁证。finish.json 是原副本回收与基线复查，cleanup.json 是构建树删除后再核，verification.json 记录签发、复读及首次独立解包时间，其中 archive 指加入后续说明和清场凭证前的内部核验副本。
- 实局 events.jsonl 第 1 行 boot 的 data **无 fixture 字段**，夹具才显式写 true。第 2 行唯一 binding，37–41 行依次为 stage、eligibility、life_start、life_motion、life_sample。新请求依次为 life_request、neural、choice。第 11153 行最后一次采样，11154 行唯一 life_endpoint，11155 行 actionend 命令，11156 行 clear，11157 行 done。runtime.jsonl 第 16779–16781 行为 closure、senses、positions。保留原顺序和一基行号，候选下标从 0 起。
- 使用 113 admission.decode 与 life.settle 核整局，两个席位共享一次回报。receipt.reward=-1 是同一判定的核算副本，不再相加。不得按个人、步数或动作重复分发。测试、故障和既有监护记录分别在 testflow/、testzero/、faults/、small/，不得进入实局分母。source/ 含预封源码及同字节入口 audit.py。probe108/、probe109/、probe111/ 至 probe114/、policy110/、policy113/、pinned/ 为冻结依赖。entry.cs、Fixture.cs、ChoiceBridge.cs 为私有生成源码，sandbox.sb 为隔离策略。全文件目录见 SHA256SUMS。

## 退出证据与覆盖

宿主沿用 114 原 DDA 与托管入口。父端在启动前创建随机 256 位挑战并持有控制管写端。宿主只在托管返回成功、布置已确认、采集文件 fsync 并对两份主日志计算 SHA-256 后才原子发布就绪。父端核对完整末尾与主日志摘要，复查身份并持久记录放行，再发送管道字节。子端确认后才正常退出。放行后父端只做有界 wait4，随后读取确认并独立核消失。硬截止在等待中仍有效。observe115.c 区分 sysctl 失败 -10 与长度、PID、PPID、状态不符 -11 至 -14，另记 procErrno 和 sysctlErrno。未知身份拒收。

- 27255/handoff.jsonl 第 1–6 行为挑战、就绪、尾部验证、最后存活、放行、子端确认。boundary.jsonl 第 2–230 行共 229 次存活检查，PID 45502、父 PID 45445、出生时间及路径一致，IP 与派生均 0。第 231 行同 PID 退出 0，第 232 行已消失。放行至子端确认约 1.22 毫秒，至 wait4 返回约 56.32 毫秒。独立复查、清场和指纹均通过。
- 托管就绪 17.779 秒，加载含布置 9.418 秒，外测布置完成 29.582 秒，推进 8.074 秒，约 11.15 倍。内部清场 0.479 秒，进程 38.513 秒，回收目录 0.414 秒，含末次基线 39.566 秒。签发和复读 4.566 秒，独立解包 2.591 秒，全窗 46.885 秒，峰值 685.50 MiB。
- Sandbox、0 客户端、有重生管理器、Normal、三人均在补员名单之外。5,401 次资格与运动记录、181 次判定、543 条实态，0 缺测。107 和 113 均判第 5400 帧首次终局，追猎方未胜。三人存活，原生死亡、死后引用、延迟移除与提前终止均未覆盖。
- h0、h1 分别 19、25 次新请求，全局抽号 160–203，下一号 204。共 1,522 个候选，44 次均为多选，空集与强制各 0。全量重算抽数、下标精确，分数误差 0，概率最大误差 1.11e-16。42 次与当时 N 不同，19 次与同抽数零残差不同。缓存返回 244 次，未消耗抽号。
- 理论梯度位置 44，实发、闭合、可查物理后继各 44，回调 3,986 次。第 203 号被终局截尾，旧口径有效决定及其中具后继者均 43。本人实际送达 42，形成 h0 的 18 条和 h1 的 24 条完整链，其中与 N 分歧且完整 40 条。第 198、203 号无后续收件。冻结 113 的 decoded.delivered=0 仅计显式 delivery 事件，读者通过 previous 和 receivedAt 核实实际送达，分母见 stats.deliveries。decoded.cache=0 计恢复执行，不含 244 次缓存返回。
- 首例 h0 第 2 帧。events 第 44–46 行的抽号 160、下标 1、概率 0.12381137931810905，目标 40，原 N 目标 125。runtime 第 4–7、9–11 行可见输入、排序、执行、返回及首回调。events 第 43、105 行显示相对横坐标从 -362 到 -520.2539。runtime 第 235 行第 29 帧闭合，303–304 行第 45 帧本人收到闭合并再次请求。

## 新增文件与预检

本目录仅 9 件。CONTRACT.md、build115.py、host115.c、observe115.c、monitor115.py、verify115.py、tests115.py、run115.py 为预封规则、构建、宿主、进程检查、监护、读者、无引擎测试和一次性入口，另有本说明。未修改旧代码、授权表、共享交接或正式模组。原局预算已用尽，复核仅使用上方只读命令。

预检 39 组，含 10 次合成请求、零请求、22 项变异、4 个故障和两次解包。共 6 个实际无引擎子进程和 2 次独立复核，编译单列。合成进程只含 .NET 运行库和纯 C# 夹具，身份、世界及回调为合成，使用同源真实策略选择和退出协议。早退 0、断管 125、未放行截止 124、放行后卡死 -9 均拒收并回收。testflow/fixture/events.jsonl 第 80、83、99、112 行见个人死亡、队友继续、延迟移除与整局唯一终点。testzero 也只结算一次。
