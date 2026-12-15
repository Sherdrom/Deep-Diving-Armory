# 四进程原生吞吐试验

从同一个正式检查点启动两个私有训练分支。每个分支用两个进程，独立运行 25 对，双端清场、回放和签收后更新一次。两边使用不同的工作目录、训练标识和抽号区间。在一条模型谱系上每次能向前走 25 步。两条谱系不合并。预先约定的范围、资源门槛与计时口径见 [PRESET.md](PRESET.md)。

## 运行界面

工作目录为 `research/guard-learning`。使用同机 Python 3.11 和系统单调时钟。代码依赖 [endurance](../endurance/README.md) 的隔离预备与全量复核。下列离线回归不启动游戏。

```sh
python3 -I -B -S quad/test_quad.py -v
python3 -I -B -S validation_endurance/test_four.py -v
```

新波次需要新预算、两个空私有根和一个独立的 0700 总目录。总目录的 `A.location.json` 与 `B.location.json` 各包含一个工作根 `work` 和唯一 `tag`，格式为 `/private/tmp/dda-resident.XXXXXXXX` 和 `en` 加 12 位小写十六进制数。所有协调器 JSON 使用键排序、无额外空格和末尾一个 LF，umask 设为 077。

1. 在同一个总目录依次使用 `quad/trial.py draft`、`prepare`、`inspect`。每次调用的第二个参数是总目录。每阶段并行处理 A、B 两组，按全体完成时间计费。审阅两份检查结果、`quad.json` 总计划及其外部摘要。
2. 仅评审按本轮授权签发每组的限时许可和双向配对文件。规范见 [双槽接口](../endurance/README.md) 和 `coordinator.validate_grants`。仓库不生成许可。不得单独运行 25 局的底层入口。
3. 获批后才允许一次 `quad/trial.py execute "$J" "$PLAN" "$GRANT_A" "$GRANT_B"`。三项均为文件 SHA-256，J 为总目录。总锁和独占消费记录先于进程，首个控制器确认第二个引擎稳定运行满 4 秒后才放行另一组。外层监护记录两条资源日志各自已消费的行数，合计在用进程的最近内存读数，检查主机规则。异常时撤销两组，仍由原控制器按身份回收。保留失败记录和已用号，不续跑。
4. 整波成功后依次执行 `quad/trial.py pack "$J"` 和 `quad/trial.py unpack "$J"`。每组独立封存，原始读者从解包副本重新计算完整收据。阶段锁不允许重入。六段计时截止于两份收据逐字节一致。之后的交叉验证另列。

## 只读复核

复核包的 `trial` 目录提供总计划、时标、外层监护、两组签发摘要和原包索引。用外部已核摘要的两个独立原生 ZIP 作为 `ASSETS`，指定其所在目录。传入的 `PLAN` 从报告核对，不能用待核文件自行生成。原包全量复读仍是前提。

```sh
set -eo pipefail
python3 -I -B -S quad/proof.py "$J" "$ASSETS" "$PLAN" | cmp - "$PROOF"
python3 -I -B -S quad/detail.py "$J" "$ASSETS" "$BASELINE" "$PROOF" | cmp - "$DETAIL"
```

- `guardcheck.py` 核每组实际引擎与控制器 PID、原包和双向配对关系。按每个总监护时点消费两份资源记录，复算错峰、压力、合计采样峰值与最终回收。
- `proof.py` 先核外层时间和进程，再调用[独立读者](../validation_endurance/README.md)核各组原始流，并求实际同时推进的区间。只适用于本协调器同一主机启动周期录得的两组。输出中 `monitor.peakSampleBytes` 用最新读数，`result.nearTimeRSS` 限制四份读数相距至多 250 毫秒。各自的历史峰值之和不等于同时占用。
- `detail.py` 从两份签收记录计算各组每五对的分段时间，按[前次双进程基准](../validation_endurance/RESULT.md)的两份原 ZIP 核对比较量。`BASELINE` 是基准实局包与计时包所在目录。各组时间互有重叠，不可相加代替整机墙钟。检查结果和分段结果均为规范 JSON，分别用 `PROOF`、`DETAIL` 指向。
