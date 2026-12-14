# 119-E · 多代策略接续

工程自验通过。p119-27255-01 是已见 27255 的单局开发记录，仅供独立审核。两次既有更新与本次采集许可均已消费。禁止复跑、训练、晋级或计作留出与实服验收。本轮未调用优化器。基准为 83cf881936fc35afe776c4001a2362f686cb4b8d，旧源码和旧判不变。

## 解包只读复核

先对照评审收到的外部 ZIP 摘要。在原机解包，进入内层根。第一条复核命令校验清单，在内存还原沙箱文本并重算行为、生命周期、裁判、退出和产物。第二条重建逐席统计。均不启动游戏或调用优化器。保留整个内层根。

~~~sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
python3 -I -B source/report119.py | cmp - summary.json
shasum -a 256 source/release.json authority.json lineage.json jobs.json plan.json freeze.json receipt.json episode.json bindings.json
~~~

28 份沙箱文本均查传输和还原摘要。其中 10 份以 $HOME 脱敏，18 份沿用不含家目录的原文。不同家目录未验。verification.json 记录首次独立解包耗时和中间包摘要。交付包另含该计时、说明、清场和摘要，原始收据与正式冻结清单逐字节保留。

| 核验项 | SHA-256 |
|---|---|
| 原生发布锚 | 1d0a41f503952d6ce00f15af25283521ab0c42afd4b66916dad18003ba028897 |
| 行为计划 | d480cda7b4dd7f8b7889c65d015ef437dda08a4a469b2fd5c11a98d3f2b1db56 |
| 正式冻结 | 2e729d389ed9b131cf8b6ed85aa4d4ef45553ca319f419f65daa66750808f43b |
| 收据 | 46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff |
| 整局 | 656fa4cb045ccd023e53ef3a0b78da7147f5a211304829b63793225f6664daf3 |
| 待审绑定 | 99efc3953ac119c2cb665350c109ab3490dec0d510efab9ecc8d133fe9a940be |

## 实测

- 只读复核 110、115、116-V、117、118-E 和 118-V。由 110 的 finish.final 出发，核完真实 115→116-V 与 117→118-V，逐跳核旧动量、嵌套模型、检查点、收据和抽号。两次消费区间为 [160,204)、[204,212)。118 的原始草案生成器与独立批准值吻合。清单仅含两条真实边，原生和测试各有独立发布锚。夹具使用同一组真实权重与合成世界，不允许手写检查点进入原生。
- 40 组预检用 6 个无引擎子进程。首个夹具包含空、强制、两次多选，第 18 帧个人死亡、19 帧另一席新选、25 帧移除、30 帧裁判。另有零决定完整局。早退、断管、未放行、卡死都拒收并回收。重封祖先、混用两种身份、未批准、伪批准、错游标和重复启动均拒绝。预封前两处装配差异记在 development.json。原生预跑和重启均为零。
- 正式只启动一个隔离原生进程。27255/events.jsonl 第 1 行 boot 无 fixture 字段，2 行绑定真实第十步，6 行无 peer、客户端、Steam 或开服。宿主加载本机 1.15.38.1 引擎程序集的私有副本。外监护 236 次采样，IP 和子进程数均为零。handoff.jsonl 第 1–6 行保存挑战、就绪、验证、最后存活、放行和确认。PID 32059 同号 wait4，退出码 0，实例目录删除，原机指纹一致。clear 时 pending 为 23，实体、角色、物理体和协程等均为零。进程已回收，未验证同进程重置或长期内存表现。
- 第十步 seed 110，抽号 212–228，下一号 229。17 次新选均为多选，K 为 31–35。六列、掩码、票据、合法域、抽数、下标与消费均匹配。分数与概率最大绝对差分别在 1.78e-15 和 4.17e-17 以内。无真实空集、强制、未实发、确证死亡或延迟移除。没有版本强弱或胜率结论。

| 席 | 新选 | 实发 | 物理后继 | 闭合 | 有效 | 本人收件 | 完整交集 | 回调 / 回调返回 | 末新选 / 闭合帧 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| h0 | 8 | 8 | 8 | 8 | 7 | 7 | 7 | 1975 / 1975 | 3935 / 3960 |
| h1 | 9 | 9 | 9 | 9 | 9 | 8 | 8 | 2149 / 2149 | 3726 / 3771 |

runtime.jsonl 共 17156 行。原始 enter / return 各 280 条，h0 为 134 对、h1 为 146 对。减去新选后有 126 和 137 次缓存返回，不耗号。4124 条 callback 逐条匹配 callback_return 和 seek_return。收据 stats.cached 与 stats.deliveries 分别为 263 与 15。旧 decoded.cache 只计 legal 为空值的 execution，decoded.delivered 只计送入更新流的独立送达事件，因此两者为零。实际本人收件以 before.previous、对应闭合和紧随其后的本人新请求为准。

首例为 h0 抽号 212。events.jsonl 第 45–46 行给出神经选择和消费。runtime.jsonl 第 4–7 行见请求、排名、目标 336 的执行和返回，9–11 行为首次回调与两次返回。events.jsonl 第 43、307 行见物理后继。runtime.jsonl 第 1055 行闭合，1123–1124 行本人收件和下一请求。h1 末选 227 在第 17040 行因 policy_change 闭合，此后无新请求。h0 末选 228 在第 17153 行由 episode_end 截尾，旧口径无效。两者均无送达，保留全部抽样。

每帧单命资格共 3961 次，按 107 每 30 帧采 133 点、399 条原始实体行，零缺测。events.jsonl 第 8144–8145 行为第 3960 帧首次终局，h1 和对方倒地、均未确证死亡，追猎方胜，团队只结算一次 +1。8147–8148 行为 clear、done。布置完成 32.069 秒，含冷启 19.687、加载 9.934 秒。推进 6.630 秒，约 9.95 倍，清场 0.461、回收 0.353 秒。峰值 RSS 695791616 字节。至清场及指纹复查 40.583 秒，连同签收与首次独立解包共 44.886 秒。

assembled.json 保持 trainable=false。episode.json 为 ordered-six-episode/2，source=native-development。质量字段 trainable 和 trainingEligible 为真，authorized=false、updates=0。bindings.json 的 plan 为 jobs.json 摘要，行为计划另见 receipt.behaviorPlan。receipt.reward 是同一次结算的核算副本。

## 下一次独立授权后的接口

以下仅说明下一代调用，禁止使用本次许可。先独立审核新的来源、更新和祖先，外部给定新局键、边、模型和状态摘要、原 118 未批准草案清单摘要、谱系、作业和计划摘要。批准清单仅把 native 换成这一个新计划，fixture 为空。另行固定仅用于合成世界的 fixture 清单、计划与作业。将这些数据放入独立开发副本中的 release.json，另从评审渠道核定整个文件摘要和原生发布锚。不得从待运行目录生成批准值。原包保留原版本。

保留 root、history、template 三个基准，沿用 117 作业模板。archives 和 receipts 各增加相应的已审 ZIP 与原收据摘要，按顺序追加 edges 项，pin 为规范化 [source,update] 的 SHA-256。来源根需 jobs、receipt、episode、state、policy、bindings，更新根需 receipt、state-N、model-N、optimizer-proof、claim、once、audit-lock，均为 JSON。后继更新沿用 118-V 的 priorReceipt、sourceReceipt、previous、parent 等字段。若更新格式、场景、根或头部契约变化，须单独评审适配。四份原始边收据在 receipts/ 按摘要命名，每多一跳多两份。计划深度、步号、权重、抽号均随校验后的叶节点导入。

从研究区 guard-learning 目录运行。T 为 /private/tmp 下权限 0700 的全新 dda-p119.XXXXXXXX 目录，每个已核验的原包内层根置于 T 下同名目录，110 平铺包须加同名目录。长期库只读。RELEASE_SHA、ANCHOR、FREEZE 分别由外部指定新发布文件摘要、原生清单摘要和本次预封输出。编译会重新生成私有 C# 信任常量。预检和正式命令须能使用独立 macOS sandbox-exec，禁止移除隔离。

~~~sh
set -eo pipefail
test "$(shasum -a 256 probe119/release.json | cut -d ' ' -f1)" = "$RELEASE_SHA"
python3 -I -B probe119/inputs119.py "$T" draft
python3 -I -B probe119/inputs119.py "$T" publish
python3 -I -B probe119/build119.py "$T" "$ANCHOR"
python3 -I -B probe119/preflight119.py "$T" "$ANCHOR"
python3 -I -B probe119/run119.py "$T" "$ANCHOR" check
python3 -I -B probe119/run119.py "$T" "$ANCHOR" seal
python3 -I -B probe119/run119.py "$T" "$ANCHOR" formal "$FREEZE"
~~~

正式开始前以计划摘要在 /private/tmp 独占创建消费标记，另留本局锁与 spent.json。即使失败也不得重试。临时目录标记仅防本机重复进入，跨机和系统清理后的永久消费状态仍依赖评审账本。本次仅实测两跳，未运行第三跳或新局。
