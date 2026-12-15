# G3 百局训练的独立复核

本轮按[首批契约](../intent_batch/contract.json)使用批键 `g3-first-100-001`、采集键 `ig390c14dab3f56`。原四局离线版在提交 `160f3dff` 和对应三份长期归档中。两次的计划、清单与许可互不兼容。这里的 [程序清单](program.json) 和 [离线收据](receipt.json) 没有授权效力。

## 审什么

四个本机隔离进程各自串行 25 局，按 a 到 d、进程内 0 到 24 数字顺序收齐。每局用开发开局 27255，两席从头开始。冻结 G1、G2、原空间头和第 219 步零抽数，所有进程共用同一父版。地点记忆、交互取证旁表、旧训练器、留出数据不接入本批。单个布局重复运行不能估计跨布局实力。

1. [行为读者](g3_reader.py)根据本人当拍观测与此前记忆重算 G1，核保持、新排名、掩码、抽号与实际动作。非空全禁且没有保持时拒绝。只有 open 和每张有效旧票首次符合条件的 cue 抽数，抽到保持也消费本次机会。保持不续期。新目标按原序核 rank_bind、原始 wire、执行与 G2 后继。空域保留空排名。
2. [合成提取](export_batch.py)与原生提取分离。手写 132 组，主组按槽内序号除以 4 的余数取 multi、stall_clue、radio、empty，人工终点为 600、1200、1800、2400 帧，依次为胜、负、胜、负。额外 32 组也按完整合成协议重放，不进入百局输入。主组共 720 次决定、99 项采样。每个进程的新局都重置计数，a9 后是 a10，a24 后是 b0。不能用合成标签、旧轨迹或截断前缀代替任何原生局。
3. [独立数值检查](calculus.py)使用冻结的标量前向与本人观测重建，按动作组用 48 位十进制重算概率，以所选项和各替代项的激活差检验 65 个读出参数。每个采样项只用当局首终点回报。总分母固定为 200，零机会席贡献零，整批没有采样则拒收。独立和训练端各保留自己的原始向量摘要，逐分量核对梯度与全局范数裁剪。合成对照改变所有 multi 和 stall_clue 结局，四种组合覆盖裁剪与未裁剪。
4. [原生复核](native_review.py)先核独立登记、ZIP、脚本身份、安装来源、批准和消费，再在空目录执行原封只读全审。按局流式拆分两个连续日志，核每个进程的完整性、顺序、三个相邻启动间隔、角色、终局、清场、监护与退出。重判完整双流后只提取契约指定的六类 G1 事件，保留非采样决定。规范 UTF-8 JSON 按键排序、紧凑编码、末尾一个 LF。逐局生成，原生审核全部通过前不发布训练输入。
5. [更新复核](review_step.py)只读检查独占目录、批准范围、原始父件、训练器报告、逐局席抽数和候选 65 项变动。不执行优化器。采集、独立审查和一次更新分别授权，任一步失败都保留故障记录，不补局、不开第二批、不中途换父版、不自动晋级或部署。

## 离线复现

从 `research/guard-learning` 运行，H 和 L 分别为本批冻结的[工程](../g3_host/README.md)与[训练器](../g3_learning/README.md)离线包的绝对路径，摘要见 [audit_offline.py](audit_offline.py)。前两条检查登记区尚未占用，仅适用于首次启动前。第三条在登记后也可查历史封存。禁止把离线 kit 改为实装版本。

```sh
set -eo pipefail
python3 -I -B -S validation_g3/readiness.py --inventory
python3 -I -B -S validation_g3/test_review.py "$H" "$L" -v
python3 -I -B -S validation_g3/audit_offline.py "$H" "$L" | cmp - validation_g3/receipt.json
```

按工程说明在新目录生成禁用的 M 和 B 后，最后一条的两个包路径后可追加 `"$M" "$B"`，复核投影、双编、纯库原流及宿主检查结果。轮询数和耗时独立核算。合成包可以另行复建。

```sh
python3 -I -B -S validation_g3/export_batch.py "$B" 57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff | shasum -a 256
python3 -I -B -S g3_learning/test_preflight.py --bcl "$B"
```

## 外部登记与一次性审查

评审控制本机账户的长期登记根。文件为私有单链接常规文件。不能防御同一账户整体替换代码与外部登记。下列复核命令不签发许可。

```sh
D="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/g3-first-100-001"
python3 -I -B -S validation_g3/readiness.py --check-kit "$D/kit-review.json" "$KIT_SHA"
python3 -I -B -S validation_g3/readiness.py --check-request "$D/kit-review.json" "$KIT_SHA" "$T" "$REQUEST"
```

程序审查绑定新的八键 `patrol-g3-kit-review/1`。T 为新私有工作区。须查实际请求全部文件、映像、进程和模型、沙箱及资源。四槽至少错峰 4 秒，每局最多 5400 帧，加载 177 秒、父审含排队 420 秒、持锁核单局 180 秒、子进程等回执 421 秒、进程 5400 秒、运行整窗 6000 秒。四个进程全部收回后，末审、原树封包复核、独立解包复核各有单独的 5400 秒上限。保留原 macOS 压力、CPU 进程身份、禁网络、禁派生和清场要求。

采集批准与防重按工程入口执行。仅完整签收后登记 `capture-review.json`，schema 为 `intent-capture-review/1`，含 batch、run、contract、program、trainer、reader、graphModel、modulesModel、archive、kitReview、request、approval、receipt、verifier。末六项钉原始 ZIP、独立复核单、请求、采集批准、收据和 verify.py 的字节摘要。先独立对照未打包原件，禁止只读 ZIP 自报值。新目录独占发布，已有中断现场也拒绝覆盖。

```sh
python3 -I -B -S validation_g3/native_review.py "$ZIP" "$D/capture-review.json" "$REG_SHA" "$D/review"
```

审查后的 `review.json` 绑定 `batch.json`、独立 `gradient.json` 与 `comparison.json`。训练器复核后必须另获更新批准，且只允许一次 65 项读出更新。独立复核使用已提交结果。

```sh
python3 -I -B -S validation_g3/review_step.py "$ZIP" "$REVIEW_SHA" "$UPDATE_APPROVAL_SHA"
```

## 首批采集后的离线封包记录

采集和进程回收均已完成后，首次调用 `window.py pack` 在第 297 行报 `AttributeError`。该进程先找到了 `resident/pack.py`，其中没有 `make`。当时尚未写出 ZIP。两方按文件名排序核对 1,522 个原件，共 4,165,721,598 字节，清单 SHA-256 为 `797a84d38cee5784f25df1d8bc147d86d7613d414a900b9ba151a3c9bca15803`。

[本批离线分发脚本](dispatch_archive.py)核对首错、采集请求、消费记录、完整输入清单及原程序，按文件路径把冻结的 `kit/pack.py` 绑定为 `pack`，再按原参数进入 `window.py` 的主入口。原树全审、压缩与逐件读回只执行了一次。登记前另一次临时检查用 JSON 函数比较字节，写入前报类型错误，改按原始字节直接核对后通过。以上过程未改采集器、批准或任何原始记录。

在本机长期研究归档中保留以下两份证据。复核时读取已有 ZIP，勿重新分发或申请采集。

| 文件 | SHA-256 |
| --- | --- |
| `patrol-g3-ig390c14dab3f56.zip` | `9079013326a8b944b1df7d264597e7052a546f85fb91bdc3ab8769d91a608180` |
| `g3-100-control-20261216-bad4b14c.zip` | `bad4b14c1e198edc7dd5fb65ac45cb35e1714ced833c64fdd8ae7756be840455` |

第二份解到空目录后执行 `shasum -a 256 -c SHA256SUMS`。原异常、导入路径比对与最终结果分别见 `control/pack.log`、`control/diagnosis.txt`、`control/dispatch.log`。程序摘录仅用于核对。

## 采样后是否实际发出移动请求

[执行检查](sampled_execution.py)固定读取首批原始 ZIP。它按局、席、角色与提案事件关联采样、采纳和返回，再按任务与执行号找整段 `seek` 和 `end`，最后逐票对照 `runtime.jsonl` 的 `actions`。该诊断只解释本批已经采纳的决定，不改训练输入、回报、分母或梯度。

```sh
set -eo pipefail
ZIP="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-ig390c14dab3f56.zip"
python3 -I -B -S validation_g3/sampled_execution.py "$ZIP" | cmp - validation_g3/sampled_execution.json
```

3,482 次抽样中，231 次保持，3,251 次提交新任务。2,572 个新任务至少发过一次移动请求，尚不能由此推断移动距离或抵达。余下 679 个没有发出请求，两个来源都记录了其中 659 个在同帧因 `safety` 结束，另 19 个在后续帧因 `policy_change` 结束，1 个因 `reassigned` 结束。

659 次同帧结束集中于 14 局。单在 c12 的 h1（角色 6946）就有 231 次。查看 ZIP 的 `evidence/run/output/c/capture/`，第 1611 至 1719 帧连续 109 次选择目标 40。执行号 83 的提案、提交、返回、结束在 `graph12.jsonl` 第 4207、4210、4211、4212 行，对应 `runtime.jsonl` 第 234659 行。执行号 191 的对应行是 5146、5149、5150、5151 和 235767。该段每张票都没有发送帧且请求数为零。下一轮应在制定训练规则时区分任务被采纳与有机会执行，并保留原生安全优先权。
