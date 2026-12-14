# 离线个人决策记录

在 `research/guard-learning/duties` 下用 Python 3 和标准库运行。第 88 轮接口仅支持原生 N8 双席追猎记录，哨站前缀有单独的输入契约。两个任务不拼表。程序不采集新局。

## 边收到边写入

下面的例子使用手写数据。调用方在事件发生时分次调用，不必预知局长、选择或结果。

```python
from io import BytesIO
from harness.experience import Stream, Feedback, personal_prefix, replay, decisions

sink = BytesIO()                 # 实用时可换成 open(path, "xb")
w = Stream(sink)
w.begin("example-1", "opening", "geometry", "synthetic", 0)
seen = w.observe(9, "h0", 1, 10, [8, 6])
# 此处可把 seen["view"] 给本人，或把 seen["tensor"] 给接受缺失掩码的下游。
w.choose(9, "h0", 1, seen["ticket"], 1, 6)
w.issue(14, "h0", 1, 6)
w.close(20, "h0", 1, 6, "completed", "entered")
# 只有第二次决定明确携带 previousSeq=1 时才记录送达，否则跳过这一行。
w.deliver(20, "h0", 2, 1, Feedback(6, True, "completed", "entered", 11))
seen = w.observe(20, "h0", 2, 6, [7, 10, 3])
w.choose(20, "h0", 2, seen["ticket"], 2, 3)
w.close(30, "h0", 2, 3, "interrupted", "contact")  # 未实发，不补 issue
w.finish(60, True, False, {"h0": 2, "h1": 0})
w.eof()
lines = sink.getvalue().splitlines(keepends=True)
assert personal_prefix(lines, "h0", 2) == seen
assert len(list(decisions(lines))) == 2
assert len(list(replay(lines, {"h0": lambda v: v.obs.legal[-1]}))) > 0
```

- `personal-events/1` 是按帧非递减的规范 UTF-8 JSONL。开局包含任务、来源摘要、来源轮次、原生相对帧时钟、局、开局、几何组和席位。关联键是局、席位、个人序号，开局和几何组保留给去重与分组。关联标识不入网络。几何重复两次的样本应放在同一数据分组。
- `observe` 只接本人当前舱和有序合法列表，返回原 `action_replay.View`、带掩码的投影及此次观察的摘要。选择单独绑定摘要、零基下标和目标。实际请求按首次发出记一次，未发留空。闭合帧和原因单记，不能从闭合推断本人已收到。只有明确引用本席紧邻闭合动作、内容相符且在下一决定同帧的 `deliver` 才加入该次 View。这是最迟已可用的决定时点，无法反推更早的通信时点。原始证明由源适配器负责，不允许根据帧距生成证明。
- `personal-view/1` 只提供上次自选与当前位置的关系、明确送达的本人反馈及可用性。候选保持原合法顺序，行全合法，六列的 mask 只代表字段可用性。第 0 列在有前次选择时才可判断是否与之相同，其余未定义，缺失存 null。关系位是新接口的局部描述，尚无证据表明与旧头任何列同义。标识、绝对时间、另一席、感知审计、老师打分和裁判不作特征。
- `personal_prefix` 接单局事件迭代器，读到指定观察就停。`replay` 的本人回调只拿自己的 View，返回原合法目标标识。首个分歧抛出 `NoCounterfactual`，该帧及之后的事件和终点不释放。仅观察者能看返回的帧。不要把全事件文件交给角色。跨局重建调用者自己的记忆。
- `read_events` 供观察者完整读到 EOF 以检查顺序和封口。`decisions` 是离线配对接口，保留个人投影、选择下标、发出与闭合时刻，原定义有效须至少两项合法、已发且未截止。截止动作的 outcome_label 留空。每局只有一条独立 verdict，整局截断则 won 为空。中途失败丢弃未签收的派生结果。全局裁判只能在离线按局关联，不能复制为动作因果标签。未选候选没有结果。

## 网络适配边界

| 分支 | 追猎个人记录 | 哨站六点阳性对照 |
|---|---|---|
| 职责修正 | 无哨站角色语义、分工前本人目视位及对应纠正监督 | 可核对旧职责输入，执行过的分工不是修正标签 |
| 候选评分 | 有合法列表、实际下标与部分关系量，缺同义的六维描述和哨站个人编码 | 无对应的逐候选列表与标签 |
| 协作 | 没有四项同义可用信号或监督 | 未取此类监督 |
| 价值 | 追猎任务终点可按局关联，不能使用哨站的角色、目视、职责、等间隔换舱四位 | 唯一启用头。只核输入、记忆和预测，不评分 |

`experience_study.station_input(task, role, frames)` 只接受 `wing-duty-prefix/1`、outpost 或 hunter、六点合法本人位。按 0 至 300 每 60 帧取当时最近一次已记录状态，不插入未来变动。接收端须从已核任务与身份生成这四位，形状相同不构成语义凭据。后续若采追猎，至少要定义本任务本人的编码契约和头，逐项保存拍前实见的候选描述、含义、缺失掩码和合法顺序。若需协调监督须另记双方确实发出与实际送达的本人事件，不能借另一席日志。若要沿用哨站价值头则仍须同任务同角色和等间隔本人观测。

## 核验

```sh
PYTHONPATH=. python3 -B tests/test_experience.py -v
bash /path/to/unpacked/verify.sh
```

第二条要求本机保留原归档与对应源码。它检查清单和封印，在禁写、禁拟合、禁开局下异进程逐条核验，成功打印收据摘要。库外事件文件含真实本地关联标识，仅本机使用。
