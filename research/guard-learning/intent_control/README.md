# 让高层在途中作一次选择

[实局结果及归档](RESULT.md) · [学习与开发验证计划](PLAN.md) · [发布身份核验](RELEASE.md) · [完整接线计划](INTEGRATION.md) · [模块契约](../intent_contract/README.md)

## 哪一层决定什么

1. 两名角色各自按进入选路函数时的信息生成 16 维输入。共享 tanh 编码器和 GRU(16) 权重，按局、按人分别保存隐状态。第一次输入全零。当前调用返回后，才允许把选择和目标并入本人的下次输入。
2. 高层计算三个读出。原有的 `move` 和 `renew` 只预测。新增的 `reconsider` 允许在原本会沿用目标的情况下，提议提前选一次。资格要求见[事前约定](PLAN.md)。每张已实发的有效跨舱票，距排名至少 60 帧才有一次机会。
3. 旁观组照常执行原分支。主动组分数非负时跳过缓存，调用冻结的第 219 步六列选舱器。它从当拍的可达候选集中选一个目标，允许选回原目标。原生系统负责移动、回调、中断、完成和任务裁判。高层没有接管任意坐标、个人动作或战斗。
4. [原生接入](../intent_gate/README.md)只在[隔离宿主](GateHost.cs)中生效。入口每局只消费一次绑定，结束时验证回调与个人状态已解除。默认模组、调度器、发布版与训练游标不变。

## 数据和权重

[训练样本](../intent_opportunities/README.md)取自已经记录的 136 局。父模型为原第 8 轮双头版，增加 17 个新头参数后，按原计划联合微调共享层与三个头。前 80 局的明确到期与抵达共 446 个标签，741 个未知不充当负样本。中断或截尾前已经发生的个人观察仍保留。原始模型估计原票到期风险。只在推理副本的新增头偏置中减去训练机会分数的中位数，让两种指令都能在工程测试中出现。输出正负不表示改道胜率。

在 `research/guard-learning` 下使用 Python 3.11。以下是训练复现命令，输出必须是新的库外目录。只读复查见下节。

```sh
P="$HOME/.local/bin/python3.11"
LIB="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
BASE="$LIB/patrol-intent-20261215-8b16d16080d3.zip"
WORK="$(mktemp -d /private/tmp/reconsider.XXXXXXXX)"
"$P" -I -B -S intent_opportunities/extract.py --out "$WORK/opportunities"
"$P" -I -B -S intent_control/learn.py "$BASE" "$WORK/opportunities" \
  4fe4d5dc246abf5ec2724f591d84e12f10eac6410039909323c5ce1979f984a7 "$WORK/fit"
"$P" -I -B -S intent_control/evaluate.py "$BASE" "$WORK"
```

* 续训只使用 `fit/raw.json` 和其配套的 `fit/state.json`，按张量核对 Adam 时钟、父版、来源表和 160 步历史。禁止把已减去中位数的 `model.json` 与原动量拼接，也不得重复扣减偏置。
* 运行只读 `fit/model.json`。低层和新的高层分别绑定，禁止借新头改变低层权重。回退时关闭高层执行权或恢复原冻结模型，不能用全零头代替停用，零值会达到非负门槛。
* [构建脚本](image.py)固定隔离投影，[静态检查](fieldmeta.py)从实际模块提取字段，[准备入口](window.py)只负责草拟、准备、核验和归档。不存在从本目录直接复用两次已耗凭据的入口。

## 两层只读复查

解包后进入 `evidence`，本机需保留父模型原包。运行 `sh verify.sh`，入口会先核完整清单，随后复载权重和旧数据，在临时目录解包四份原始存证，逐份调用封存读者。两份早期失败必须仍为 STOP。两份签收包需要与原回执逐字节一致。全程不编译、不启动游戏、不训练。完整包摘要与报告见 [RESULT.md](RESULT.md)。

第二读者也能单独运行，以下在归档的 `evidence` 目录执行。

```sh
set -eo pipefail
A=patrol-intent-ict7ef5ca8448f8.zip
B=patrol-intent-ict2a9cffec7492.zip
HA=e62a20c930bb211be01179cc6ce30ea7db38b449084ac09122192bde34a6b7eb
HB=1baf7cce9dbe1e63da4b653e695b8b0fda5a17c7b32957d452f0605a09e3f29c
python3 -I -B -S code/intent_control/report.py "$A" "$HA" "$B" "$HB" | cmp - report.json
python3 -I -B -S code/intent_control/test_report.py "$A" "$HA" "$B" "$HB"
```

[第一读者](verify_gate.py)核对资格、实际部署清单、网络、低层选项和原生执行。第二读者用[单独的前向与历史重建](intent_trace.py)核对每次调用，按本人、局和执行序号连接原始流，核对重排前后动作、回调、物理后继、位置变化、闭合及下一次真正收到的回执。[汇总](report.py)从原始 30 帧采样和确证死亡引用复算每局首终点，核对清场结果。两读者分工不同。引擎内部的可见性与有效性条件依赖原生日志，复核无法观察未记录的内部行为。

`report.json` 中的 `row` 是当局 `intent{index}.jsonl` 一基行号。其余行为行号指同槽位合并的 `runtime.jsonl`，位置的 `moved.line` 与终点的 `endpoint` 指 `events.jsonl`。签收包原回执中的行号按单局从 1 起计，两套索引已经逐项换算。位移为实发前一帧至实发后某帧移动超过一个坐标单位，只用于核实后继。抵达还须动作闭合为 entered，并在同帧从实体位置核对目标舱。
