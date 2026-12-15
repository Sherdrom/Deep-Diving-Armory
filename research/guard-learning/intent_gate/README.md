# 从缓存命中进入原排名

本目录只生成隔离副本所需的源码，执行测试时只加载 BCL 夹具。没有实局启动、训练、授权或部署入口。

## 宿主接入

在仓库根可核对十份投影文本的总摘要。字典键均无 `.cs` 后缀，外部冻结应绑定这些实际投影和宿主、模型、模式、局键及输出。八个输入逐份验 SHA，原字典保持不变。

```sh
python3 -I -B -S - <<'PY'
import sys, json
sys.path[:0] = ['research/guard-learning/intent_gate', 'research/guard-learning/intent_port']
from project_intent import original
from gate_project import project, sha
units = project(original())
pins = {name: sha(text.encode()) for name,text in units.items()}
print(sha((json.dumps(pins, sort_keys=True, separators=(',',':'))+'\n').encode()))
PY
```

只投影 HunterPatrol、PatrolBridge、RuntimeTap、ChoiceBridge，加入原版 Intent 和本目录 IntentGate。ActionExecutor、PatrolRoute、RouteCapture、PatrolChoice 原封保留。不要再叠加旧 IntentHooks、OfflineChoice、沙箱或夹具。

每局在 `PatrolBridge.Start` 前设置一次。output 是宿主自有的 `Action<string>`，每次写一个独立 JSON 对象并另加 LF。回调不得重入、向游戏返回内容或修改状态。

```cs
AppDomain.CurrentDomain.SetData("dda.patrol.intent.live/1",
    Tuple.Create(modelBytes, expectedSha, mode, (Action<string>)output));
```

仅接受 `shadow` 和 `active`。Start 取走并清空槽，Stop 释放会话，核对无重绑和未配对的请求。两席分别保存值副本，未把角色、地图、执行器存入意图历史。确证死亡后拒绝新请求。跨局要求重新安装，宿主应检查槽与静态 `PatrolBridge.intent` 均为 null。错误抛出，宿主须保全异常、拒收并清场。零请求的局没有旁表行，宿主须保留空文件，并用 starts、closure 和完整两席原流证明分母。

高层模型沿用 `intent_port/Intent.cs` 的 SHA 校验、紧凑排序 JSON 加 LF、`patrol-intent/1`、`enter-prefix/1`、宽 16 和 1–32 个按名头。必须含 `reconsider`，只有它决定是否放弃缓存。其他头均可记入 logits。路线标签固定为 `a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e`。宿主还须核对实际底层权重和外部指定的高层 SHA，投影本身没有权限选择权重或换版。

## 决策与对账

每次 Choose 在原 enter 前使用本人已完成的历史预测一次，原 return 记录之后才提交本次目标、实际选择的六列和隐状态，随后输出一行。原始 runtime、events 写法不变。

- 只有 ChooseCore 原本会直接返回的缓存可被放弃。本人须存活、可行动、跨舱，当前执行序号和目标均与本人最后一张新排名票相同，且原 Dispatch 已成功返回。资格按新排名帧起算，满 60 帧含当帧。无排名恢复即使目标相同也不可用。最近一次派发被拒后需先有成功派发。
- 当前同艇的真实图按原 PatrolRoute 的 1–6 跳和非空邻接条件检查可选域。无可达项、异常房间或超过 64 项均不触发。此检查不调用排名器，不耗选路抽数。每张票仅第一个合格时点可用，Keep 和 shadow 也耗掉这次机会。
- `suggested = eligible && logits.reconsider >= 0`，`applied = suggested && mode == "active"`。只有 applied 才跳过缓存返回并继续执行原排名。新排名可能仍选相同目标。原 BeforeDecision、抽样、Decide、旧票闭合、Seek、实发及回调仍各自生效，不能把 applied 或 ranked 当作实发。
- 旁表 schema 为 `patrol-intent-gate/1`。用 `game,seat,actor,frame,call,origin` 关联原 enter/return 和 starts.ids。call 是本人所有 Choose 的序号，从 1 开始。`mode,branch,reason,oldGoal` 描述原路径。branch 为 no_room、no_goal、arrived、expired 或 cache，原 deadline 已到按 expired 记录。非缓存 reason 同 branch。缓存 reason 按判断顺序为 inactive、same_room、invalid_room、interrupted、unranked_resume、ticket_mismatch、dispatch_rejected、not_issued、used、too_soon、invalid_room/over_capacity、unreachable 或 eligible。
- `activeSeq,activeGoal,issued` 是 enter 前的执行序号、目标与首次成功派发帧，无执行为 0/null/null。`rankFrame,rankCall,rankSeq,rankGoal,rankBinding` 指本人最近一次已完成的新排名，未有均为 null。rankCall 仅计新排名，rankBinding 为原 route_inputs.wire 的 UTF-8 SHA-256。空集也有排名票，rankSeq 可能重复，不能用序号代替 binding 或执行证明。
- `eligible,suggested,applied,ranked,goal,options,selected,x,h,logits` 含实际是否重新排名、返回目标、本次 K 和所选六列，以及 enter 时的输入、隐状态和所有头。缓存为 0/null。重排导致的旧票闭合在本次 before 之后，不能倒填给该次决策。同帧到期则可在 enter 后、before 前先闭合旧票。

## 无引擎复核

```sh
python3 -I -B -S research/guard-learning/intent_gate/check.py --full
```

省略 `--full` 只跑 BCL。需要本机 intent_port 原离线 Roslyn、.NET 8 引用包与第 348 批已发布父检查点。复用 intent_sandbox.lower 仅取钉住的第 219 步六列权重，无训练数据回放。临时输出随测试清除。完整编译复用原离线隔离配方，仅替换投影函数和新增文件白名单，产物不加载。

15 组手写场景用原 Choose、原 HotPolicy、原执行器和模拟世界，比较未投影版与所有无采纳场景的原输出字节。独立从 runtime、proposal、choice、实发回调与闭合核对调用、历史、票据和抽样。覆盖阈值、同票耗尽、延后实发、重复派发拒绝、中断恢复、空集、强制、无舱、不可达、到达、同帧过期、死亡和跨局重用角色号。错误配置、缺头、错误摘要和输入源码漂移均拒绝。

合成高层头包括正负分对照、零阈值以及按本人换舱信号产生相反决策的循环网络。手写 hand_duo 第 61 帧的原 runtime 第 18–28 行同时包含新票、旧票 reassigned、返回及成功回调。测试不证明真实高层模型效果、实际物理位移或实局清场。
