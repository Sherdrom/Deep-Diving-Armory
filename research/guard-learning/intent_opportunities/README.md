# 停滞复核的首个缓存机会

在 `research/guard-learning` 运行。仅依赖 Python 标准库、仓库只读函数与本机已签档案，不启动引擎或执行 ZIP 代码，不拟合、不申请许可。

```sh
python3 -I -B -S intent_opportunities/test_extract.py -v
python3 -I -B -S intent_opportunities/extract.py --out /private/tmp/intent-opportunities-new
```

输出目录必须尚不存在，位于仓库与长期库外。所有来源和记录核齐后才写两个文件。

## 输入与顺序

- 固定 `patrol-intent-20261215-8b16d16080d3.zip`，SHA256 为 `fd2cc4035cc966aca6ecd128691c1817d3249514d0f46534f81bbf7727a9f36f`。只打开其中 data、transfer 的 manifest 与九字段事件。main 按原序 80 局 train、20 局 validation，W1 为 36 局 replay-only，后者只供冻结对照。
- 按各局已钉来源打开原生包，核 ZIP、收据、开局登记、槽与局键、runtime 整流和逐局 gate 前缀。逐次核 enter、合法序、本人选择、执行、return 和九字段行。核 callback → callback_return → seek_return 与同执行 actions，逐条匹配 actions.jsonl 旁表。原始控制流和旁表均只读，不重新判整局任务。
- 按 main 后 W1、各库游戏顺序、局内 enter 原序输出。去重键为 (game, seat, seq)，同目标重试必须是另一张实际新排名执行票。历史按 (game, seat) 隔离，不能继承上一局的同号票。

## 机会与标签

1. enter 时只取本人的 game、seat、frame、call、origin 及此前已知的执行事实。要求原新排名非空且有本人实际所选行、原票尚在途、已有成功返回的原生实发、当前舱大于 0 且不同于原目标、frame − start ≥ 60。按排名帧计时，绝不以 60 帧推断原生期限。legal=null 的恢复执行不具新票资格。
2. 在对应 return 后才确认本次无新排名且沿用同一原目标，原执行未在调用中关闭。每张票只保留首个合格机会。以原始行先后判同帧边界。enter 后到期并重排即使选回同一目标也排除。已返回后同帧才闭合则保留机会。
3. 同执行后续终态 `completed/entered` 记 0，`failed/native_deadline` 记 1，其他中断、截尾或未知记 null。若完整签收流确实没有终态，保留空终态和空标签。哈希不符、断流、错票或旁表不符直接拒绝。本标签只描述原行为的后续状态，不能证明主动改选的效果。

## 消费接口

`manifest.json` 的 schema 为 `intent-opportunities/1`。opportunities 给出文件名、行数和 SHA256。games 保留全部局，firstLine 和 rows 界定本局机会切片，eventFirstLine 和 eventRows 界定原九字段切片。source 记录原始档案与流摘要。所有行号从 1 起。

`opportunities.jsonl` 每行一票。以 bank 映射原包路径，main 对应 data、W1 对应 transfer。

- **拍前**可用本人 frame、call、origin 与该历史票的 start、issued、goal、rankCall。game、seat、seq、bank、split 供关联和隔离。rankEventLine 是原新排名在本库 events.jsonl 的行号，取该行 selected 可得本人先前所选六列。eventLine 是当前 enter 对应行，重建个人历史必须严格早于该行；当前行只允许前五键。
- **审计专用**的 enterLine、returnLine、rankLine、executionLine、issuedLine、actionLine 分别指本槽 runtime.jsonl 的本次进入、返回、原排名、原执行、首次实发确认 seek_return 和后续闭合。actionsLine 单独指同槽 actions.jsonl。行号、是否入选、当次 before、当次排名或 return、其他席状态及后缀均不可作为拍前特征。
- **事后**的 end、outcome、reason、label 只供标签与审核。null 不作负例。验证与回放只报告数量，不参与拟合或选模。

## 本次核回

27,661 次 enter 得到 1,821 条首机会。按执行票回查原始起止行与旁表逐项相同。

| split | 局 | 首机会 | 有标签 | 有标签局 | 空标签 |
|---|---:|---:|---:|---:|---:|
| train | 80 | 1,187 | 446 | 66 | 741 |
| validation | 20 | 261 | 106 | 16 | 155 |
| replay-only | 36 | 373 | 110 | 27 | 263 |

训练段正例 101、负例 345。空标签为 policy_change 656、contact 54、episode_end 31。

- opportunities.jsonl SHA256 `5a7dea6fc7bf73b36e6096d786709204877f73dd3a4201d078f8c57a61d8ac39`
- manifest.json SHA256 `4fe4d5dc246abf5ec2724f591d84e12f10eac6410039909323c5ce1979f984a7`
