# N8 个人决策与执行回执

本页针对隔离的 N8 原生函数合成调用。只读接收器位于 `harness.decision_link`。它复用第 89 轮候选描述和第 88 轮个人投影，使用单独的 `n8-linked-observations/1` 封套。所有实证均标为合成，训练资格始终为假。

## 如何接入

在 `research/guard-learning/duties` 下使用封存包。先核包哈希，执行 `bash "$archive/verify.sh"`，再从个人流和有序原始旁表共同读取。复核不启动 .NET。两处路径都应指向同一已核档案。

```python
import json
from pathlib import Path
from harness.decision_link import readback

def observations(archive):
    root = Path(archive)
    games = json.loads((root / "plan.json").read_bytes())["episodes"]
    with (root / "events.jsonl").open("rb") as tape, (root / "observed.jsonl").open("rb") as raw:
        for event in readback(tape, games, raw):
            if event["kind"] == "input" and event["model"]["candidates"]["usable"]:
                yield event["model"]
```

对单局有序原始事件，`events(metadata, rows)` 会在读入当次排名标签前产出 input。只取前缀时 metadata 仅需 game、opening、geometry。完整验收还需独立 end、lost 和 endpoint，实验按 ops 核脚本。应消费到流末并核总收据后再授权后续用途。前缀可见不等于材料合格。

## 关联约定

- 先按局和席位隔离。每次 HunterPatrol.Choose 有 outer。真正调用 PatrolRoute 并进入 Rank 才有 call。Rank 的 seq 只是下一潜在执行号。空排名消耗 call，不消耗执行号。缓存返回消耗 outer，无新排名。Seek 恢复时可以新建 legal 为空值的执行，不能给它伪造候选和选择。新执行由 ActionExecutor 递增 seq。
- 原始有序镜像按实际写入顺序消费。before 是 BeforeDecision 的真实返回。只有与同席已闭合回执逐字段一致、排名 previousSeq 对齐、执行记录也对齐时，才验收为已送达。时钟相同不等于已经送达。缓存恢复无本次排名输入，恢复执行自己的闭合可以被下次决定看到。内容摘要核回执，时间和原始标识只留在对账侧。
- input 绑定原始封包 SHA、身份上下文和观察摘要。select 的 ticket 是完整 input 的摘要，index 只指向有序合法列表的一项。空调用写 empty。start 承接 ticket 或明确无排名，request 逐次记录进入回调，close 核对首次发出帧、回调总数、原因和结果。发出须有回调正常返回和执行器的 issued 记录。重发不会创建新选择。未发没有发出标签，未选项没有执行结果。
- 仅把 model 交给个人消费者。personal 保留上次选项关系与前序回执的缺失掩码，candidates 独立保留合法掩码和 route-descriptor/1 六列，见同目录 route-input.md。身份、绝对帧、盐、排序、分数、其他席位私有信息、动作标签和裁判均不能进入模型。旧的六格占位不可替代新描述。
- verdict 每局一次。有证据时以原 90 秒独立终点为准，缺失时记 null。动作截止和整局截断分开计数。既有有效决定口径要求至少两个合法选项、发出且动作未被截断。它不保证有完整团队终点。合成胜负不评价策略。

## 实际覆盖及缺口

`patrol.link_study.code` 以已核定的 N8 临时文本和 `route_capture.wire` 生成两组源码。两版同用外部镜像、真实执行器和研究桥，差别是第 89 轮拍前旁表。临时编译使用本机 Roslyn 和 .NET 11 引用包，原有文件写入对照镜像。合成世界只提供地图对象、两席角色、计时、消息输入、回调和独立终点。未运行 GuardController 调度、引擎导航、真实感知或任务。重新接实采需经授权在采集侧提供有序调用边界、消息及身份、真实回调记录、同局闭合和可核 at90 裁判，核对版本与漏行，再另行建立原生资格。现有接收器对缺少必要边界、未知回退或无规划环境拒收。不能用本轮脚本顶替真实世界。
