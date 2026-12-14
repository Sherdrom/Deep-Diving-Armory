# N8 拍前候选描述

第 89 轮提供离线采集接口。在 `research/guard-learning/duties` 下运行。原生 `PatrolRoute.Choose` 为每个合法房间计算分数。观察版在原分数表达式结束后、该项与当前最佳比较之前，把同一实例内的六项量复制进当次调用的私有缓冲区。不调用模型，不改变赢家。记录封包在 Choose 返回后生成，与原始选择标签分开。

## 输入与时钟

任务 `n8-route-options/1`，特征 `route-descriptor/1`。所有列无量纲，范围 [0,1]。用这次 Choose 的原生 now，记 A(t) 为 (now−t)/24 秒截到 [0,1]。原实现未写过的槽为负无穷，按公式得到 1。这是该记忆槽的真实编码。没有捕捉到字段时用 null 和 false，不能据此填 1 或 0。

| 列名 | 此刻在当前个人实例中读取的量 |
|---|---|
| own_age24 | A(本人最后一次 Visit 该舱的时刻)。HunterPatrol 观察所在舱及目标超时都会写入，不能当作实际到访证明。 |
| received_age24 | A(本人最后一次 Receive 该舱为消息来源的时刻)。发送、未送达和另一席的私有记忆均不写入。 |
| reservation_age5 | 本人最后收到将该舱作为目的地的消息距今秒数除 5 后截断。无目的地消息不写该槽。 |
| inverse_hops | 当前舱到候选的静态路径图最短跳数的倒数，跳数限 1 到 6。 |
| neighbor_age24 | 遍历候选的直接邻居，每个取本人 Visit 与已收来源时间较晚者的 A，再按原顺序求均值。 |
| degree5 | 候选的直接邻居数封顶 5 后除 5。 |

HunterPatrol 以舱 ID 排图并对称去重，Choose 按图索引递增跳过当前、不可达、超过六跳和无邻点的项。列表不按分数排序。六列保留双精度。原生第 4 项直接对 float 权重做单精度除法，第 6 项先单精度乘法再除 5.0，第 5 项先乘邻居总和再除度数。用六个描述直接点乘不能保证复现原分数。审计另核私有扰动和严格大于的先到决胜，原始分数不进模型。

## 研究接线

```sh
PYTHONPATH=. python3 -B tests/test_route_events.py -v
# 仅生成隔离接线用的四份源码。参数必须指向尚不存在的库外目录及预先固定的开局清单。
python3 -B -m patrol.route_capture /private/tmp/fresh-n8-capture /path/to/episode-map.json
```

清单形如 `{"scratch-run-1":["opening-a","layout:1:2"]}`。生成器对照固定源码摘要，从 action_smoke、patrol_choice、failure_timeline 的字面补丁还原 N8 临时源的相关部分，不导入启动脚本。若已有经这三步处理的隔离副本，可将其中 PatrolRoute、HunterPatrol、ChoiceBridge 三个文本以同名键交给 `patrol.route_capture.wire(files, bindings)`，返回这三份增补文本和新 RouteCapture。只用于下一次授权的隔离采集，不覆盖游戏文件。保留 N 臂的原选择断言。只记录实际进入 Choose 的调用，不把缓存沿用和恢复执行虚构为新排名。未登记开局直接报错。

在新的隔离副本中，`RouteInput` 与同一次 Rank 共用席位、原始帧、ex.Count+1 和合法顺序。每席另记 call，空集合仍占一次调用，不虚增决定。接收方按原文件顺序流式读取 `route_inputs` 与 `ranks`，不能仅按行号拼接。以下代码假定 opening 已由可信的第 88 轮 open 事件给出，envelopes 和 ranks 都是已解码迭代器。

```python
from harness import route_events as route

def collect(opening, envelopes, ranks, sink, consume):
    w = route.Recorder(sink)  # 二进制文件
    ranks = iter(ranks)
    for packet in envelopes:
        ticket, view = route.before_rank(w, packet, opening)
        if view["usable"]:
            consume(view)    # 仅值、字段掩码、合法性与契约，不回传动作
        route.after_rank(w, ticket, next(ranks))
    w.finish()
    if next(ranks, None) is not None:
        raise ValueError("unpaired rank")
```

`read(lines)` 校验规范 JSONL、时间、版本、次序与标签绑定，返回观察者事件及仅在观察时存在的模型投影。用 `prefix(lines, game, seat, call)` 只读截至该次观察。原生封包 SHA-256 绑定上下文和逐行描述；个人摘要另绑定选择下标和目标。`join(opening,before,obs)` 用第 88 轮 open 与 observe 的身份及观察摘要核对确有排名的决定。旧流没有新旁表，旧关系位保持原义。禁用为 disabled，缺项为 missing，空集为 empty，三者均不可送模。错版、原生摘要错误、重复或串位直接拒绝，整批未签收结果不可使用。序号允许跨过没有排名的恢复事件。

## 边界

合成夹具只编译无游戏依赖的真实 PatrolRoute 和临时观察副本。原版不输出枚举日志，使用其 Distances 和原循环谓词读取合法域，另核观察回调实际顺序及独立最短路径。未执行 HunterPatrol、原生桥、联机传递或整局。第 87 轮哨站候选头没有同义输入契约，禁止因宽度相同迁入。后续还需同任务个人观察与可用时刻、真实 previousSeq、选择与发出、闭合与送达、每局裁判，以及与本旁表对齐的接收记录。静态可达不证明行动成功。旧 1360 个位置没有完整六列，不能倒推。解包后从同一工作目录运行 `bash /path/to/unpacked/verify.sh`，不编译、不训练、不开局。
