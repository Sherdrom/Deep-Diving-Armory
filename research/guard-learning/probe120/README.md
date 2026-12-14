# 第 120-E 轮 · 冻结选路的成对评估

**只验证无引擎接口。** 一个已见开发开局模板 dda-duty-27255，四种手写契约夹具。全部角色、船舱小图、运动和终局刺激均为测试输入。真实 Probe、游戏、训练、优化和发布为零。真实运行及训练许可为空。禁止将夹具胜负当作游戏胜率或训练样本。

## N 的身份

N 是原有协调追猎的选路基线。它调用 HunterPatrol.Choose → PatrolRoute.Choose，使用 DDA.HunterPatrolWeights 嵌入的 route-v6.json。六个系数有训练来源，打分保留原浮点运算及按房间索引和角色 ID 计算的破平项。PatrolChoice.Select 的 N 分支及另一席的 peer 分支都保留 original。正式 119 的 N 模式在这个位置之后无条件使用外部索引，因此那一局的原建议不能算另一局。

历史 90 秒主动手写参照使用 follow，明确排除携带 route 的角色。另一个历史合约参照以 patrol 分组，要求 choice=Follow 且不带 station。当前 GuardDutyController 在 Original 样式下不创建 HunterPatrol。这里能证明 N 原路返回，无法将它等同于上述完整手写行为。依据为 duties/README.md 第 192–213 行、duties/patrol/route_native.py 第 137–153、324–325 行、duties/patrol/hunt_choices.py 第 52–60 行，以及 SharedProject/SharedSource/EnemyAI 下 GuardSystem.cs 的 Style、GuardDutyController.cs 的 Route 和 PatrolRoute.cs 的 Choose。要比较历史主动手写策略，需另行审批完整分工对照及角色配置。

外置 ordered-six/1 使用 [1,0,0,4,1,0.5] 对六列做线性排序，平分保持首项。它仅为 L 的旧策略诊断。L 加载真实第十步的残差头，以同一六列和合法掩码做 softmax 抽样。外部 N 分数、胜者、身份、后继和终局都未送入模型。仅在 DecisionPort 的私有构建中将抽数源改为 SHA-256(pair-eval/1/120/配对名/从零开始的全局抽号) 的前 52 位区间中点。N 目录不含策略文件，不构建 DecisionPort，不耗号。状态原件与嵌套模型、动量在导入前后逐字节或按规范摘要核对，未接续训练域。

## 复核

核对外部 ZIP 摘要，在内层根运行。入口校验总清单，以隔离 Python 安装禁写、禁网络、禁进程启动的审计钩子，按真实顺序重读两流及旁表，重建整批明细和收据。不需要原运行目录、.NET、游戏或网络。

~~~sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
shasum -a 256 freeze.json plan.json receipt.json pairs.json negative.json files120.json
~~~

| 文件 | SHA-256 |
|---|---|
| freeze.json | 0525f1f00196247c9c6e9f87a83777f90e0e45e69ecaca80f732c6ef2bdcfdbc |
| plan.json | c9096b84f637e767aa4a12ac0421f8e0a8858de36a2012704ffb1f616ef1ce10 |
| receipt.json | d9718457049aae3a2ff1060484d4bccaae22ae9530e3a90effca05f24aa970ed |
| pairs.json | 1eacc5bc4a08c9f0193885212fc304a25b00b3d88ac626c889e75eace856d257 |

历史输入在 history/，仅含旧模板、已耗计划、两份收据和原模型及检查点。两份历史 ZIP 先分别校验 SHA-256 和原只读入口，119 另核报告。119 原生后缀未送入夹具。build.json 保存 119 拼接后八个源码摘要，私有构建只在 ChoiceBridge 加入两臂开关，N 的外部索引只作相等断言，原 pick.Actual 原样返回。HunterPatrol、PatrolRoute、PatrolBridge、ActionExecutor、RuntimeTap、RouteCapture、PatrolChoice 与 119 字节一致。测试程序集 d0d5fae3e847be3e27dd80cce5f42f6a16e8598c614fce75b53bb82879dc098e 仅链接 .NET 11 基础类库，包内无二进制。

## 正式一批

| 配对 | 进程顺序 | N 首终局 | L 首终局 | L 减 N | 各臂有效决定 |
|---|---|---|---|---:|---:|
| alpha | N、L | 60 帧负 | 30 帧胜 | +1 | 6 |
| beta | L、N | 30 帧胜 | 60 帧负 | −1 | 6 |
| zero | L、N | 60 帧负 | 60 帧负 | 0 | 0 |
| both | N、L | 30 帧胜 | 30 帧胜 | 0 | 6 |

四种组合各一对，未完整零对。按唯一开局键计计划 4、完整 4，双方各 2 次测试胜，差为 0。缺臂、错位或未完整时保留计划分母，配对差值为空。原始证据被截断则验收失败。共同开局只表示条件匹配，未控制真实引擎随机流。

每臂 27 次调用，21 张新票，6 次缓存返回。24 次执行包含 3 次从缓存恢复。实发 21 次，其中新票实发 18 次，另有 3 张新票未实发。24 个回调，24 次闭合，12 次本人收件含 9 次新票反馈。各 18 次有效决定。N 抽数 0，L 抽数 21。独立重算分数最大误差 0，概率最大误差 5.56e-17 以内。非零三对都在第一张票分歧，之前相同行为数为 0，初始快照及该票有序候选和原排名均一致。无更长相同决策前缀、真实物理、完整 5400 帧或原生死亡的实证。

首例见 fixture-eval-alpha-N 与 fixture-eval-alpha-L。events.jsonl 第 7–11 行给出新请求、建议、行为、返回和回调进入夹具。runtime.jsonl 第 4–11 行依次有六列、原排名、执行、返回、寻路入口和回调往返。同序 [19,40,85,101,121]，N 原建议均为 85，N 返回并派发 85，L 抽号 0 返回并派发 40。第 3 帧夹具移到各自回调目标，events 第 33 行和 runtime 第 36、38 行核对位置、闭合、本人收件。第 4 帧 runtime 第 59–64 行的替换前快照没有未来回执。events 第 46、48 行是 h0 的个人终止及 h1 的后续请求。终局分别在 events 第 109、77 行。独立无观察进程用仅改类名的原 HunterPatrol 和 PatrolRoute，核对 alpha 全部 9 个选路返回、8 个测试目标传递的先后次序。对照不进分母。

每臂独立目录含 job、进程签收、事件、原始运行流、旁表、明细和收据。图形与引擎接口由 WorldTypes 提供有限夹具，真正执行的是原排名、缓存、ActionExecutor.Decide / Dispatch / Observe、回执和 Life.Poll。单命读者沿用 113 的 inspect，仅把 neural 栏名改为 proposal。个体死亡后该席停止，另一席和每 30 帧裁判继续。手写刺激规则在 CONTRACT.md，两个臂按同一规则运行。开发期两个子进程的报文仅用于调试，首差见 development.json。正式 9 个新进程，无重试。19 个反例及未完整计数检查、8 次原 113 拒训、1 次独占写拒重，连同进程合计 39 例。明细与收据均为评估专用格式，永久拒训，不生成训练绑定。

## 后续接入边界

本包只有禁启动复核入口。工程目录 build.py 的 prepare 阶段仅编译纯策略夹具，suite.py 的 seal 和 formal 只接收冻结测试作业。下述命令展示构建与复核接口，本轮正式预算已耗尽，不得重新执行测试批。构建需要本机原仓和两份已校验 ZIP 分别解到 T 对应的同名内层根，T 为 /private/tmp 下权限 0700 的 dda-p120.XXXXXXXX。工作目录为 research/guard-learning。

~~~sh
python3 -I -B probe120/build.py "$T" prepare
cd "$T/evidence"
shasum -a 256 plan.json build.json
~~~

真实运行尚没有可执行授权命令。下一轮应单独开发和审核评估专用调度器，禁止复用 119 的采集开关。必须另核成对场景清单和模板、各自唯一局键及顺序、唯一运行授权、模型与谱系、N 的原源码和资源、双席评估域及种子、引擎和 DDA 指纹、真实开局角色与装备、退出监护、时限、拒训和裁判。需把 PairPort 回调接到私有托管入口和独立开关，替换 WorldTypes 与 Fixture 的合成刺激，保留 115 的退出握手及 119 的隔离，使用真实地图重建合法候选，删去读者中的小图和夹具时序断言并换用原生证据。每臂必须独立进程和独立签收，不能沿另一臂后缀续演。拟议命令契约如下，仅供下一轮评审，尚无此程序。

~~~sh
python3 -I -B native_pair.py inspect --plan "$PAIR_PLAN" --release "$REVIEWED_RELEASE" --pin "$EXTERNAL_SHA"
python3 -I -B native_pair.py run-once --plan "$PAIR_PLAN" --freeze "$PAIR_FREEZE" --claims "$EXCLUSIVE_LEDGER"
~~~
