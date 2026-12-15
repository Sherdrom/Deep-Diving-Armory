# G3 首批读出学习 · 训练前检查

停在零步。只实测了合成重放、解析式、差分与拒收。没有开局、申请或消费许可、更新参数、写权重或写游标。两份父模型保留原文件。真实签收、独占写入、更新和真实子版复载仍待未来独立授权。

以下命令从 `research/guard-learning` 运行，只需 Python 标准库。例中绝对路径为本次测试路径，可以换成同摘要的资料副本。

## 现在可以复核

```sh
set -eo pipefail
D=/private/tmp/dda-g3-bcl.4fdzKdVY
P=53a1a6e2110557927b72ff5ad98fa0e0615cba7fcf389b72ab9f37d05e5c9054
R=d99c15e929d0930c74dfb600d7698e2914d8c4e2fa8a851a4272e7489caece9f
python3 -I -B -S g3_learning/learner.py identity
python3 -I -B -S g3_learning/bcl.py "$D"
python3 -I -B -S g3_learning/test_preflight.py --bcl "$D"
python3 -I -B -S g3_learning/bcl.py "$D" --export |
  python3 -I -B -S g3_learning/learner.py preflight - --sha256 "$P" |
  python3 -I -B -S g3_learning/learner.py preflight /private/tmp/dda-review-recall.kX6BpqXb/batch.json --sha256 "$P" --resume-report - --report-sha256 "$R" |
  shasum -a 256
```

无工程夹具目录时，运行下列自足手例。库外包另存合成主投影 `evidence/batch.json`，可用它接上面的 `preflight`，但它不能替代 36 组完整原流测试。

```sh
python3 -I -B -S g3_learning/test_preflight.py
python3 -I -B -S g3_learning/fixture.py |
  python3 -I -B -S g3_learning/learner.py preflight - --sha256 d8a6a17aa8fe7128039faa6c5a84ca618ee85b0eb2aad18c943ccbde751c53d2 --detail
```

`preflight` 硬拒非 synthetic、携带归档、缺局、重复局、错契约及错父。输入为单个 UTF-8 LF JSON，拒绝重复键、非有限数、未知字段和非法类型。摘要针对原始字节。带 `--detail` 会展开采样项及裁剪前后梯度。恢复要求两边详细程度相同。零步断点只有父版、数据和程序等绑定，重算后逐字段比较整份报告，不恢复部分工作，不承认非零状态。

## 核算分工

- `bcl.py` 钉住工程合成清单 `8122346219f3d172660a4b13530c7e4f8a735dc19b90c0e09837ed0058bbd39a`。用 runtime 的调用、排名及实际返回，events 的提案和选择，原 wire 字节及 records 行号，核对逐席 G1 和四头 commit 归属。检查全体 36 组，只有 samples 四组进入共同主包。额外 32 组互不续接。
- `replay.py` 按游戏、席和角色重置历史，逐次重建原观察、G1 前向、掩码和 G3 选择。逐一核 proposal 到 rank_bind、commit 或 keep、return 的原序原身份。排名计数与决定计数分开。空域仍绑定真实 Rank，目标为 0、下标 −1、返回空，不新建任务。没有保持且非空全禁拒收。采样保持无需排名，同一任务执行号再次出现合格线索也不重复抽。确定性决定会推进本人记忆。
- `core.py` 仅用本人前缀。先按保持、调查、巡查分别扣除组大小的自然对数，再统一归一化。累计严格大于 u 才命中，浮点尾部归最后合法项。G1 数值容差 2e−11，概率和对数 2e−12，抽数与离散选择严格一致。独立前向、已记分数和已记分布必须给出同一动作。
- 每个 open 或 cue 在实际采用后贡献一次。折扣回报 R = (胜为 +1，否则 −1) × 0.99^((终点帧−提案帧)/60)。Actor 梯度为 (V−R)×(所选激活−概率加权平均激活)，Critic 梯度为 (V−R)×[价值隐层,1]。优势不对 V 反传。全部求和固定除以 8，再共同限范数 1。整批无样本拒收。手例差分只移动局部标量分数和估值，保持原动作和优势，不生成参数候选。
- 投影允许一席零机会。删掉完整末段、执行后果、原始掩码物理依据、回执送达、死亡、G2 全部执行和首终点真实性必须由评审对全量原包核回。此处不从后继推测，也不将手制终点当实绩。

## 冻结合成结果

公共 16 例输出摘要 `684ef313c14d02aad583db0c302e02eff9d84ac963a3b8ec9a58a020888357cc`。36 组 152 次决定包含 open 16、cue 8、greedy 72、forced 52、empty 4，共 51 张排名票。cue 7 次调查、1 次保持。连续同票再遇确证由手例覆盖。

主包四个终点为人工 600/1200/1800/2400 帧，胜负依次真、假、真、假。29 次提案里 a0 两席首拍各一次 open，a1 的 h0 在第 1 帧 open、第 280 帧 cue，b0、b1 无样本。合计 4 项，损失 −0.12808864437007916，预裁剪范数 0.6122057424173952。65 维中心差分最大绝对差 3.97e−12。手例另有 8 项含 4 次采样保持，范数 4.756663803409115，裁后为 1。手例初次变异测试因内存列表共享同时改了两处，改为逐个 JSON 字段变异后按预定原因拒收。

## 未来正式接口，本轮禁用

只有新的用户启动指令、原生采集完成并由评审独立签收后才会有正式输入。以下仅为接口说明。当前不生成任何注册、批准文件或占位锁。

1. `learner.py identity` 输出程序清单。以 guard-learning 为根，取 `g3_learning/{core,replay,learner,native}.py` 和 `validation_graph/{reference,stream}.py` 六件相对路径至原字节 SHA-256 的映射，按键排序、紧凑 JSON 加 LF，再作 SHA-256。程序摘要 `fb9eafc8ca8a4b8da123637962e09d5833ecc5f2dd6b911507de9159bd1253a7`。契约 `1b44721aadfff27581a8af87360ff60f06be220e404f2b4b69a34ee8dbc698a1` 另钉两份父模型。
2. 评审侧从全量 ZIP 独立准备 `OUT/{batch,review,gradient}.json`。OUT 约定为本机登录用户 `Library/Application Support/Deep-Diving-Armory/ResearchArchives/g3-first-001/review`。以下称其父目录为登记根。review 至少含 schema=intent-native-review/1、status=PASS_NATIVE_REVIEW、batch=g3-first-001、source=native 和 archive、data、contract、graphModel、modulesModel、program、gradient。archive、data、gradient 分别钉 ZIP、batch.json、gradient.json 原字节，均为 64 位小写 SHA-256。batch 必须是契约原格式，source=native 且 archive 相符。
3. gradient 严格含 schema=intent-gradient/1、data、denominator=8、samples、loss、gradient。末项为 65 个裁前损失导数，依次为 score 32 项不含偏置、value 32 项及末偏置。损失与各维绝对差不超过 1e−10，计数及绑定严格相同。未来只读核对接口为 `python3 -I -B -S g3_learning/native.py check ZIP OUT REVIEW_SHA256`。它核归档字节和投影，依赖评审全流签收，不能替代该审核。
4. 另一次外部批准由评审独立登记在固定根下的 `approval.json`，文件严格含 review、上述七个摘要、schema=intent-update-approval/1、batch=g3-first-001、scope=readouts-only、initialStep=0、steps=1、output=readouts.json。review 指签收文件原字节 SHA。review 和 approval 外钉摘要均须来自独立受信评审。程序不自签，不把文件自报的摘要当作外部授信。固定目录及其保留由评审管理，同一账户任意改写登记根不在防护范围内。
5. 未来唯一执行接口为 `python3 -I -B -S g3_learning/native.py update ZIP OUT REVIEW_SHA256 --approval-sha256 APPROVAL_SHA256`。每次自行重验。全部通过才独占创建固定 `step-0001/`，登记来源后一次无动量 SGD，学习率 0.003。只存独立读出，不动 Actor 偏置或任何父件。目录存在即阻断重入，包括中断状态，不换名重试。目录仅含 reservation.json、readouts.json、receipt.json，最后落完整收据才可验收。之后以同参数将 update 换成 verify，在新进程复读 65 项与绑定。真实入口三种命令本轮都未调用。
