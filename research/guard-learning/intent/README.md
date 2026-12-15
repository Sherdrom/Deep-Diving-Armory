# 双人巡查的高层意图网络

这是一条独立研究支线。角色进入选路入口时，本人可用的历史先变成一份观测。所有输出头共用同一次编码和一次 GRU 更新。高层给出是否重新排名的建议，下一层仍由原六列选路器对合法候选评分。当前只在离线实验中允许意图建议影响分支。游戏源码投影默认关闭，启用后也只旁观。见[本次结果与证据](RESULT.md)。

## 角色知道什么

- `Observation(game, seat, frame, call, origin)` 在 enter 可用。局键和角色只定位状态，舱号只比较是否相同，抽号、绝对时间、原生隐藏状态及另一席观测都不会进入网络。
- `Outcome(ranked, goal, options, selected)` 在 return 后提交。新排名时复制本次实际所选的六列。没有选项就清空已选行。缓存只更新时钟、目标和缓存次数。团队信息限于上一张已选行中已收到的访问、预留等数值。网络不读取队友当前记忆。
- 每局一个 `Session`，同一份权重服务 h0 和 h1。首次调用全零。每席一次只允许一个未闭合请求。提交时校验票据身份，死亡后调用 `retire`，局终调用 `end`，新局构建新会话。没有将倒地当成死亡。九字段历史回放本身不能独立判断死亡。

| 感知维度（从 0 起） | 内容 |
|---|---|
| 0–3 | 有前序、已换舱、有上次目标、进入了上次目标舱 |
| 4–6 | 距上次请求、在当前舱连续被观察、距上次新排名的帧数。各上限 360 再除以 360，首次或未出现给零 |
| 7–9 | 之前连续缓存次数截于 32 后除以 32、有上次所选行、上次候选数除以 64 |
| 10–15 | 上次新排名的本人访问时龄、已收访问时龄、已收预留时龄、跳数倒数、邻舱访问时龄均值、归一化度数。无行时给零 |

共享层为 16 → tanh(16) → GRU(16)。三个门矩阵的最后一列和编码器、各输出头的最后一列均为偏置。更新为 `h=(1-z)*old+z*tanh(W[encoded,r*old,1])`。一个二元头只新增 17 个参数。双头版总计 1,890 个，独立于原 64 参数的选路修正。

| 头 | 输出含义 | 接入范围 |
|---|---|---|
| renew | 本次是否会重新排名，含空排名 | 离线候选意图。概率至少 0.5 时建议重选 |
| move | 下次本人选路调用时是否已换舱，个人末条无此标签 | 仅训练辅助和诊断，即便预测为真也不发移动命令 |
| stall | 在途且长时间未换舱时，接下来的 120 帧内是否始终观察到同一舱 | 单独加训的可选预警头。只作离线评分，当前权重无法触发 0.8 阈值 |

`renew` 学的是历史调度行为。原先发起新排名也可能只是到期等强制事件，不能据此断言提前改道能提高任务成功率。

## 运行边界

`session.dispatch(None, ...)` 直达原逻辑。会话默认 `control=False`，旁观结果只能在本次执行后进入记忆。即使在独立实验中显式开启控制，宿主仍须确认目标有效、可沿用、可重新排名、没有中断。缺所选行、未启用主头、已到达等情况交还原逻辑。只会调用一个执行器，不自行消耗六列选路器的抽数。失败或丢失票据应中止该段实验，不能用后续帧补成已执行结果。

在 `research/guard-learning` 下用 Python 标准库调用。模型文件需从外部核定摘要。

```python
from pathlib import Path
from intent.model import load
from intent.perception import Observation, Outcome
from intent.session import Access, Session

model = load(Path("model-8.json").read_bytes(), expected_sha)
s = Session("demo", model)
t = s.begin(Observation("demo", "h0", 2, 1, 71))
probability = t.probability("renew")
assert s.action(t, Access(False, True)) == "legacy"
s.complete(t, Outcome(True, 40, 34, (1., 1., 1., 1., 2/3, .6)))
s.end()
```

## 如何加头

`Head(parent, "arrival")` 只为新增头创建一行零权重。每条 `Sample` 只传入已知标签，缺标签与负例分开。调用 `head.train(sequences)` 仅更新新头及其独立 Adam 时钟。用 `head.save()` 保存与父模型绑定的增量，`Head.restore(parent, data, sha)` 恢复，`head.export()` 供 C# 读完整模型，`head.detach()` 复原父版并核摘要。文件只能登记数值，无法安装执行代码。名称以小写字母开头，可含小写字母、数字和下划线，最多 31 字符，全模型 1–32 个头。新增头默认无执行权。

[独立训练示例](try_head.py)只取前四个训练波。针对本人之前已有且未到达的目标，学习下次本人调用时是否到达旧目标。掩去无后继项。比较连续和中间恢复两条路径，逐值检查旧头及记忆，再拆除新增头。此例不改变主实验。若有意调整共享层，可用 `train_batch` 明确指定损失和可更新的矩阵名。那时即使旧头参数不变，其输出也可能改变。

## 复现

在 `research/guard-learning` 下运行。需要原本机长期库的已签档案，工作目录必须新建在库外。训练用本机 CPython 3.11.15。固定设计见 [PLAN.md](PLAN.md)。C# 构建依赖见 [intent_port](../intent_port/README.md)。

```sh
set -eo pipefail
work=$(mktemp -d /private/tmp/intent-check.XXXXXXXX)
py="$HOME/.local/bin/python3.11"
manifest=1d9afb66a0dc6aa431e81604a5f0b7af33a73e216221bb34a778d88af4e56672
model=8b16d16080d354834cb10cc9b8fffa353e7f7d11093eba863945cbf1894f3f95
state4=b12db1a33f9e6bfc3c795ce55c6e5ad0b571a0851130a832101c61e3f0397b19
"$py" -I -B -S intent/test_intent.py -v
"$py" -I -B -S intent_data/test_extract.py
"$py" -I -B -S intent_data/extract.py --out "$work/data"
"$py" -I -B -S intent/fit.py "$work/data" "$manifest" "$work/fit"
"$py" -I -B -S intent/fit.py "$work/data" "$manifest" "$work/resume" --resume "$work/fit" --state-sha "$state4"
cmp "$work/fit/model-8.json" "$work/resume/model-8.json"
cmp "$work/fit/state-8.json" "$work/resume/state-8.json"
tail -n 80 "$work/fit/steps.jsonl" | cmp - "$work/resume/steps.jsonl"
"$py" -I -B -S intent/assess.py "$work/data" "$manifest" "$work/fit/model-8.json" "$model" > "$work/scores.json"
"$py" -I -B -S intent/try_head.py "$work/data" "$manifest" "$work/fit/model-8.json" "$model"
dll=$(python3 -I -B -S intent_port/build.py | cut -d ' ' -f 1)
DOTNET_EnableDiagnostics=0 dotnet "$dll" "$work/fit/model-8.json" "$model" "$work/data/events.jsonl" "$work/port.jsonl"
"$py" -I -B -S intent/crosscheck.py "$work/data" "$manifest" "$work/fit/model-8.json" "$model" "$work/port.jsonl"
python3 -I -B -S intent_port/check.py
python3 -I -B -S intent_port/compile_dda.py
```

这组命令不会开服、启动引擎、写回选路模型或把开发局用作最终留出。跨平台浮点重训不承诺文件摘要一致。使用已冻结模型做回放时以文件摘要、感知逐值相同、隐状态和两个 logit 误差以及阈值判断为准。

## 新布局、附加头与控制试验

下列命令沿用上节设置。两个额外数据集都只回放。第三头训练只用原前 80 局，冻结主干与原有两头，详见[事前约定](STALL.md)。已选头的线性输出落在偏置加减权重绝对值之和内，因为初始隐状态是零，此后每个分量都是前态和 tanh 的加权平均。`head_bounds` 能据此排除不可达门限。落在范围内仍需行为检验。

```sh
transfer=21a8780a8536060e7b27cf7b2d02240c7280b82fcbc0b2e30269d478ce3d3bbf
quad=77588c75fd690dd55fea640be4d3d9eca9caaec6cbd3fb4b72ccd763494fd5a1
expanded=3992f7b3bf0ee24c570ab83fc4431ca665af46adb1563ba8c931e80a8725dde8
base="$work/fit/model-8.json"
"$py" -I -B -S intent/test_stall.py -v
"$py" -I -B -S intent_transfer/extract.py --out "$work/transfer"
"$py" -I -B -S intent/transfer.py "$work/data" "$work/transfer" "$transfer" "$base" > "$work/replay.json"
"$py" -I -B -S intent/fit_stall.py "$work/data" "$base" "$work/stall"
"$py" -I -B -S intent_quad/extract.py --out "$work/quad"
"$py" -I -B -S intent/check_stall.py "$base" "$work/stall" "$work/quad"
DOTNET_EnableDiagnostics=0 dotnet "$dll" "$base" "$model" "$work/transfer/events.jsonl" "$work/replay-port.jsonl"
"$py" -I -B -S intent/crosscheck.py --transfer "$work/transfer" "$transfer" "$base" "$model" "$work/replay-port.jsonl"
DOTNET_EnableDiagnostics=0 dotnet "$dll" "$work/stall/expanded.json" "$expanded" "$work/quad/events.jsonl" "$work/quad-port.jsonl"
"$py" -I -B -S intent/crosscheck.py --quad "$work/quad" "$quad" "$work/stall/expanded.json" "$expanded" "$work/quad-port.jsonl"
```

[缓存分支试验](../intent_sandbox/README.md)另有独立入口。其显式控制分支只编入无引擎夹具。复核包内的 `sandbox.zip` 可在有原低层权重的本机用 `sandbox.py verify` 检查。日常只读复核使用 [verify.py](verify.py)，无需编译或重训。
