# 让改派后的目标有机会执行

[开发结果](RESULT.md)记录原生调用和整局统计。[首批计划](PLAN.md)与[独立 W1 计划](W1.md)分别判定。两批使用与上次相同的两份模型，未更新任何权重。

## 行为

每人每局独立存上次排名的来源。高层仍在原来的缓存分支、同样的 60 帧门槛和同样的非负阈值下提出建议。

* `open` 复现原主动组。新排名即使出自高层也可再次重排。
* `guarded` 对高层上次主动产生的整张票据禁止再主动改派。原目标仍继续执行，重选同舱也受保护。到达、到期、无原目标等原生分支仍可产生新排名。高层不更改这些分支，不在被拦时提前消耗低层抽数。
* `protectedRank` 仅说明上次排名来源。`veto` 还要求当拍有资格、有建议并受限。每次调用都照常更新本人的记忆。本次的选择与返回只能进入后续调用。

[policy.py](policy.py) 从已钉住的 [离线候选](../intent_commitment/project.py) 生成私有宿主源码，使用独立槽位 `dda.patrol.intent.stability/1`。正式模组和原实验读者不变。[frozen.py](frozen.py) 与 [checks.py](checks.py) 分别生成运行入口和预检、独立验收入口。[layout.py](layout.py) 将 W1 的具体名单、顺序、布局与来源校验共用于开局前和最终签收。全部实局计划均已消费或取消。

## 只读复核

从交接所列归档解压，进入 `evidence`。无需启动游戏、编译或重新训练。

```sh
sh verify.sh
python3 -I -B -S code/intent_stability/test_audit.py . -v
```

[合包读者](verify_bundle.py) 核对两版源码投影、上游摘要、预检和各子包。只在临时目录解包四份签收和一份拒收记录，逐份按原入口重现。四份签收包才进入 [第二读者](audit.py)，按局、席与本人行号重算高层前向、建议和执行，核到原目标、新派发、物理后继、实际到舱与首终局。第一读者按候选输入摘要检查来源，第二读者按当局本人实际排名及执行号检查来源，两者都依赖同一批原生观测。再由 [switches.py](switches.py) 连接引擎切换与下一次本人调用。它只在事后取后续行，不把后续结果送进网络。

`report.json` 的 `windows[].games[].choices` 包含全部可选时点。`row` 指本局 `intent{index}.jsonl`，执行、闭合及送达行号指同槽两局共用的 `runtime.jsonl`，物理后继与首终点指 `events.jsonl`。均从 1 起算。`switches.json` 的 `actions` 给主动改派去向和被拦时原动作的后续，`turnover` 给同一人连续两张实发票在前票未完成时换舱的索引。没有下一次请求时保留缺失，不跨局或跳过未发票。

仓库内可以独立核对归档与 14 个测试。从 `research/guard-learning` 执行以下命令，`EVIDENCE` 指向解包的绝对目录。

```sh
set -eo pipefail
python3 -I -B -S intent_stability/verify_bundle.py "$EVIDENCE" | cmp - "$EVIDENCE/lifecycle.json"
python3 -I -B -S intent_stability/test_audit.py "$EVIDENCE" -v
```

`policy.py` 可在本机以旧合包和新建的私有临时目录独立双构建。`frozen.py`、`layout.py` 各接受这个临时目录下的一个不同输出目录，只生成源码。新原生实验需要新的计划、模型绑定、预算和隔离核验。
