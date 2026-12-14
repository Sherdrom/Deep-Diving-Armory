# 原生双局批次的评审接续

评审端用一份已保全的完批文件和**独立取得的 SHA-256**，还原前一批的两个收据、模型和抽号，再计算紧接着的一批。只支持当前 27255 开发场景、原 129 双槽采集和 132-V 更新规则。只从可信长期库读取已审原包。原 134 验证器会在临时目录执行包内只读核验脚本，禁止把未知来源的包及其自报摘要作为输入。

在仓库根目录复核第 139 批如何得到第 140 批的计划。

```sh
archive="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
python3 -I -B -S research/guard-learning/batch_review/propose.py \
  "$archive/finished-139V-W8TcVDr5.json" \
  4df37fc1c963ec2f3baebb2b7c95fe97cec665f835f73193b3f626408cb91832 --replay
```

`--replay` 要求后继评审内容与原登记逐字节一致，原采集批准也须匹配。只返回 `REPLAY_ONLY`、窗口及摘要。上例的 `windowSHA` 为 `dd331bc52dcec8acf7be936ee5cb3ee5b3a2fffd8b6df6e7b7ff1eced1f18fa9`。

**新批草案**使用最新已签收的完批文件和对应外部摘要，省去 `--replay`。已有同父状态、批号、局键、批准或防重标记均拒绝。通过时标准输出包含 `UNAPPROVED`、待审 `proposal` 和 `window`。窗口内的批准值仅是预期摘要。未写入登记、批准文件或防重标记，不开局、不更新、不派发。历史回放不清除占用。

每次都调用原 134 验证器，复核三份主包及重入，再由原 129 读者从第 11 步起重建全部双局谱系。缺件、STOP、SKIP、复载或消费异常都终止，不能递补同一批。签发时仍需重查占用并独占创建文件，启动时仍由原入口检查独立许可和锁。并发安全与跨进程恢复由实际执行端负责。

```sh
python3 -I -B -S research/guard-learning/batch_review/test_propose.py -v
# 需要本机第 136–139 批长期库原件、第 137–140 批原登记和批准
DDA_REPLAY_PAIRS=1 python3 -I -B -S research/guard-learning/batch_review/test_propose.py -v
```
