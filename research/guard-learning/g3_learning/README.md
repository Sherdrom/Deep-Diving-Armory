# G3 首批 100 局 · 读出学习

批键 `g3-first-100-001`，契约 `90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a`，采集 run 为 `ig390c14dab3f56`。四进程，每进程 25 局，同一对父版全部收齐后才可申请一次更新。旧四局的程序、目录、合成投影、审核及许可均不可沿用。

**本次交付停在合成预检。** 没有申请许可、启动原生、调用真实入口、执行更新、写参数或游标。以下已运行命令均在 `research/guard-learning` 下，只需 Python 标准库。

## 零步复核

```sh
set -eo pipefail
D=/private/tmp/dda-g3x-bcl.WfH5nH0A
P=df9d2257d44d75ab6f3b6649f9c8f0a38da04a415c7a19eaa1962544c246c24e
R=f06f1d716bcaf7b87ed2c9b233e61179ff905ebcfb70fed0ac41413c63cc8ef1
python3 -I -B -S g3_learning/learner.py identity
python3 -I -B -S g3_learning/test_preflight.py --bcl "$D"
python3 -I -B -S g3_learning/bcl.py "$D"
python3 -I -B -S g3_learning/bcl.py "$D" --export |
  python3 -I -B -S g3_learning/learner.py preflight - --sha256 "$P" |
  shasum -a 256
```

预期最后一行摘要为 `$R`。D 指工程独立合成目录，`bcl.json` 的摘要为 `57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff`。切换到已封装的训练侧 ZIP 时，无需完整的 BCL 原目录即可重核主投影。以下令 Z 为训练侧 ZIP 的已核路径。

```sh
set -eo pipefail
unzip -p "$Z" evidence/batch.json |
  python3 -I -B -S g3_learning/learner.py preflight - --sha256 "$P" |
  cmp - <(unzip -p "$Z" evidence/preflight.json)
python3 -I -B -S g3_learning/test_preflight.py
python3 -I -B -S g3_learning/fixture.py |
  python3 -I -B -S g3_learning/learner.py preflight - --detail \
  --sha256 97e36dc317c7f39a7d1de3f224a9f9d2b1be15d148c9899f6109ba40b098a95b
```

零步异进程复载时，令 S 为包内 `evidence` 的独立展开目录。

```sh
python3 -I -B -S g3_learning/learner.py preflight "$S/batch.json" --sha256 "$P" \
  --resume-report "$S/preflight.json" --report-sha256 "$R" |
  cmp - "$S/zero-resume.json"
```

预检仅接受 synthetic 且 archive=null。断点绑定程序、数据、契约与父摘要，重算后整份报告必须相等。恢复前后需同一详细程度，拒绝带进度、输出、授权或游标的状态。模型文件、契约和公共向量从已核仓库读取，不从 ZIP 执行代码。

## 测量接口与复核边界

- `from g3_learning import learner` 后调用 `learner.measure_file(path, data_sha256, *, archive_sha256=None)`。path 为 str 或 Path。评审对原生投影另传已核 ZIP 摘要。返回 dict，含 denominator、samples、loss、gradient、actorLoss、valueLoss、norm、clipFactor、clipped、games、termsSha256。此函数只做复算，不认定签收，不产生许可或权重。
- 原文件按键排序、紧凑 JSON、UTF-8、ensure_ascii=False、单 LF。按契约顺序 a0…a24、b0…b24、c0…c24、d0…d24 显式对号。禁止前导零。普通文件先核 SHA，再对读取内容同步复核。管道在 EOF 核完整 SHA，未核尾部不出结果。按局解析和释放 graph，只跨局保留摘要、游戏及绑定集合、汇总项和各局 67 个求和量。仅合成 --detail 保留逐样本明细。BCL 导出在内存汇集 100 个主组的规范字节，不用于原生批。
- `bcl.py` 在 132 组工程原流中将每次实际 Rank 与 runtime 的 wire、序号、目标、events 的提案及 Evaluate、records 行号、原图和四头 commit 对齐。132 组共 843 次决定、209 张排名票。额外 32 例独立核验，不进入主批次。每条 lane 从 0 重置，按 i%4 轮用 multi、stall_clue、radio、empty。测试端手制终点为 600/1200/1800/2400 帧，偶数局胜，d24 为 multi、600 帧胜。没有原生物理或裁判证明。
- `replay.py` 按局、席、角色从零重放个人 GRU。逐拍核观察、掩码、分数、融合、估值、保持或新选、排名、采用与返回。确定性提案也推进历史。排名序号和决定序号分开。无保持且非空全禁拒收。空域仍绑定原 Rank，目标 0、下标 −1、返回空，不新建任务。允许无机会席，整批无采样则拒绝。单独的投影无法验证被整段删除的原始记录、物理掩码依据、回执送达、清场或首终点真实性，均要求评审先对全包独立核验。
- `core.py` 使用本人当拍记录和前史。保持、调查、巡查各组分数扣 ln(组大小)，一次稳定 softmax，保持在先，累计严格大于 u 才命中。抽号按 tag 与席独立从 1 起，只在 open/cue 前进。每个旧任务及执行号最多一次 cue，抽中保持也计。G1 数值容差 2e−11，概率与对数 2e−12，离散选择和抽数严格相同。每个样本 R = ±0.99^((终点帧−提案帧)/60)。Actor 导数为 (V−R)×(所选激活−概率加权平均激活)，Critic 导数为 (V−R)×[价值隐层,1]。优势对 V 停梯度。逐局用 math.fsum，合并后除以固定 200，最后统一限范数 1。
- 主包 100 局 720 提案、165 张排名票，80 open、19 cue、453 greedy、144 forced、24 empty。99 个采样项中 6 次 cue 保持。120 个零样本席仍在分母内。损失 −0.14167387912206478，范数 0.5429820114648646，65 维预裁剪梯度字节摘要 `8106c9bc7cdb16616dbf440b741de65ab1a000e380e8b797c873ef71e6d1c4a4`。中心差分在原动作与固定优势下只扰动局部标量，最大绝对差 4.19e−12。手例另测连续同票 cue、稀疏整局、裁剪、复载、错序、截断、旧批及小分块等。合成结果不能代表实局或真实资源峰值。

## 仅供未来签收、批准之后使用

1. 训练实现摘要 `5437d21a6c1ebb7a41b7a64129072fc4cc53e0b39cd94aa106dc106a548480db` 为六个相对路径至文件 SHA-256 的映射按键排序、紧凑 JSON 加单 LF 的 SHA-256。包括 `g3_learning/{core,replay,learner,native}.py` 与 `validation_graph/{reference,stream}.py`。契约和 G1/G2 两个模型另钉，详见 identity。
2. 评审在完整原生 ZIP、审批、四进程退出和清场、所有执行、G2 与首终点审核通过后，独立产出 `OUT/{batch,review,gradient}.json`。登记根为登录用户的 `Library/Application Support/Deep-Diving-Armory/ResearchArchives/g3-first-100-001`，OUT 为其 review 子目录。review 至少含 schema=intent-native-review/1、status=PASS_NATIVE_REVIEW、batch=g3-first-100-001、source=native，以及 archive、data、contract、graphModel、modulesModel、program、gradient 七个原字节摘要。batch 必须是契约原格式，source=native 且 archive 相符。
3. gradient.json 严格含 schema=intent-gradient/1、data、denominator=200、samples、loss、gradient，末项依次为 score 非偏置 32 项和 value 含末偏置 33 项原始损失导数。逐项及 loss 绝对差不超过 1e−10。未来只读命令为 `python3 -I -B -S g3_learning/native.py check ZIP OUT REVIEW_SHA256`。验证 archive 文件摘要与投影，不替代评审的原始审计。
4. 必须另行明确通知更新，并由评审在固定登记根下注册 `approval.json`。严格含 review、上述七个摘要、schema=intent-update-approval/1、batch=g3-first-100-001、scope=readouts-only、initialStep=0、steps=1、output=readouts.json。review 为签收文件 SHA。两份外钉摘要分别由受信评审提供，训练器无签发功能。固定根与占位保留由评审管理，不能防止同账户任意删除或改写整个登记根。
5. 未来唯一执行接口为 `python3 -I -B -S g3_learning/native.py update ZIP OUT REVIEW_SHA256 --approval-sha256 APPROVAL_SHA256`。必须自行重验，原子独占创建 `step-0001/` 后只做一次学习率 0.003、无动量 SGD。独立保存读出，不动 Actor 偏置或父件。目录存在即拒绝更新，包括中断状态。必须有 reservation.json、readouts.json 和最终 receipt.json，之后将 update 换成 verify 在另一进程复核绑定与全部 65 项。此次未运行任何真实入口或构造真实许可。
