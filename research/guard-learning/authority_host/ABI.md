# intent-authority/1 只读约定

`validation_authority/authority_reader.py` 平铺至核验目录。先过原 modules_reader，再调用
`review_authority(*, game, mode, actors, graph, modules, joint, runtime, events, records, authority) -> dict`。
actors 为两位追猎者 ID。所有流均为本人所在整局的原序 list[dict]，records 为 list。authority 不含封印行。独立的 `authseal{i}.jsonl` 一行，`{schema:"intent-authority-seal/1",game,index,job,actors,mode,name,rows,sha,joint}`，job 是 Trust.Job[index]，joint 是原 joint 文件 SHA-256，name 为 `authority{i}.jsonl`，sha 覆盖逐行 UTF8+LF，零行也封。原 intent_seal 及其他流不加字段。

共同键严格为 `schema,game,seat,actor,frame,ordinal,kind,taskId,seq,proposal,graphEvent,moduleOrdinal,seek,data`。ordinal 全局 1 起，seat 为 h0/h1，actor 为数值 ID。taskId/seq/proposal 是此时本人任务、执行、该任务最近已提交 proposal，无任务均 null。graphEvent 为本人已发 G1 序号，moduleOrdinal 为全局已发 G2 行号，未发为 null。每行 data.joint 为已发 joint 行数，可为 0。seek 是按席从 1 起的实际跨舱 Dispatch 回调号，非本次回调的交互为 null。G1 最后进舱微调不属于跨舱回调。所有空缺均为 null。无事件不补。

- pre / post 数据为 `{joint,goal,body,path}`。在 Mirror(callback) 之后、native() 之前，以及返回后、Mirror(callback_return) 之前。post 尚未执行 G2。body 为 `{hull,x,y,climbing,primary,secondary,person,canClimb,handsDisabled,inWater}`。x,y 为相对艇坐标，三项选择为 ID。path 无当前路径时为 null，否则为 `{count,unreachable,finished,current,next,lastHull,lastInMap,here,linked,same}`。current、next 缺失为 null，节点为 `{id,hull,x,y,inMap,gap,ladder}`。gap 为布尔。ladder 缺失为 null，否则为 `{id,x,y,sameSub,removed,inventory,positive}`。lastInMap 为末节点是否在图内，here 为当前节点与本人舱室引用相等。same 是前后 Ladder 组件引用相同，linked 是当前到下一有向边，任一端缺失时 null，缺梯时 same=null。坐标均相对人物所在艇。
- attempt / return 数据均为 `{joint,call,parent,source,item,type,current,next,body,path,ran,result,seen}`。call 按局从 1 起，parent 为登记中的上层调用号或 null，按栈配对。source 为 native（本人实际 native() 内的顶层调用）、g2（本人原 LadderOpportunity 主动调用）、outside（其他）、nested（登记栈内重入）。仅 native、g2 关联 seek。item 为实际物品 ID，type 为预制体 identifier。current/next 各为该物品和当时节点梯子物品的引用相等结果，缺梯为 null。attempt 两个返回字段均 null，return.ran 为 Harmony __runOriginal，未运行时 result=null，运行时为原调用返回布尔。未返回不补失败。
- gate 数据为 `{joint,goal,module,reason,eligible,flags,raw}`。紧随 G2 interaction.skip 或 ladder，module 为该行全局 ordinal，reason 为原 skip 原因字符串或 null，eligible 仅 ladder 为 true。flags 键为 `no_task,live,no_continuation,native_attempt,occupied,path,ladder,spent,range,status,observer`，true 表示阻断，false 表示已知不阻断，null 表示未知。live 指原 Live 返回非空。后段可安全算的独立条件也记录，绝不为补证多调一次游戏查询。raw 为 `{continuation,lastInteraction,attempted,geometry,live,currentMatch,nextMatch,interactable,canInteract,observer}`。continuation 为最近提交的 [X9,Scene15,Scene6,Scene7] 或 null，lastInteraction 是截至判定最近一次本人原 Observer 看到的帧或 null，attempted 表示当前任务已尝试当前梯子 ID，geometry 为原几何条件是否通过，live 为实际 Live 返回原因或 null。后三个是原调用的实测布尔，没执行为 null。原始节点和本人身体沿用 post。gate 后才可能有 g2 来源的物品交互。
- next 数据为 `{joint,from,reason,body}`，from 为 pre 帧。仅下一帧宿主原 life.Track 返回、仍同任务且本人可见时 reason=null、body 实测。截尾为 body=null，reason 为 dead、removed、task_end、round_end、lost、gap、unavailable 之一。截尾在旧任务清除之前发出，保留该任务关联。后续 G1 观察按 joint 位置和本人事件号查原件，不在此重做决定。

同一局内 body 缺失为 null，不把节点存在当成路径采用，不把 attempt/return 当成攀爬。原生尝试范围是委托动态作用域，不能据此推断具体内部调用点。外部记录仅覆盖已注册的两名本席人物，未登记对象不参与调用栈。

## 取值边界

* attempt/return.data 增加 seen。attempt 为 null，return 为本次 Prefix 是否刚实际执行了原 SawInteraction 写入的布尔，按本次调用 ID 配对，与 ran 分开。该观察器是无返回值前缀，原方法被跳过也可有 seen=true。无法看到观察器外的调用。旁表采用 Harmony Postfix 所见返回，不能保证第三方后续补丁不再改变它。
* next 使用宿主在原 life.Track(tick,PositionLife) 返回后紧随的只读通知，同一 tick=from+1，未插入任何世界更新。x,y 同 life_motion 相对主艇，限定本人在主艇时可对照，hull 缺失为 null 对应原 0。本人任务先结束时，截尾 next 在 G1 end 之前，graphEvent 仍为 end 之前的值。无任务的跨舱回调仍按本人等待下一次 Track；未到下一帧即清场会有 round_end。任务中途更换不借新任务的帧。
* gate.raw 增加 currentMatch,nextMatch 两项，均为原 GetCurrentLadder/GetNextLadder 返回与原组件 ReferenceEquals 的实际布尔。未运行的 getter 一律 null。path 在非空时加 lastInMap、here（当前节点与本人 CurrentHull 引用相同）。path、body、continuation、attempted、geometry 等是原回调处纯结构观测；raw.live / currentMatch / nextMatch / interactable / canInteract / observer 来自原函数实际短路求值。flags 允许对结构单独求值，不代表引擎执行了尾段查询。status 和 observer 未到时为 null。原 reason 和 module 对应第一次短路。dispatch 的 callback→pre→原委托→post→callback_return→seek_return→G1 seek→G2 interaction.skip/ladder→gate，原 G1/G2 另有原本的交错行时按 joint 游标定位。

## 首批纯库样例（不含真实物理）

保留 `/private/tmp/dda-auth-test.Uza9XAkd/{active,shadow}/案例名/`，每种 40 例。另 12 例在同根 `extra/{active,shadow}/` 下。每局有原始 `authority.jsonl`、`joint.jsonl`、`graph.jsonl`、`modules.jsonl`、`runtime.jsonl`、`events.jsonl`、`intent.jsonl`、`point.jsonl` 等，有记录才有文件，empty 与 zero 不发 authority。game 为 bcl_ 加案例名，actors 为 [31,52]。只有合成位置和每 tick 的 post() 后回调，**无原生 life_motion、life_end、life_removed 或原生签收**。独立读者仅在手写测试中处理缺失。请求组装参照 modules_host/check.py 的 records_for。

* active/ladder_native/authority.jsonl 第 1–6 行是 pre/attempt/return/post/gate/next，关联本人 proposal=3，seek=1，原行结果 ran=true,result=false,seen=true。active/ladder_climbed 与 shadow/ladder_climbed 可对照主动与旁观。
* extra/active/ladder_scope 第 1–12 行给出同帧更早外部调用（751）、原生同梯（750）、嵌套（752，ran=false）和事后（753）。只在 BCL 生成这些调用。ladder_dead、ladder_gone、ladder_cut、ladder_stop 第 4 行分别为 dead、removed、task_end、round_end，均在对应 G1 end 前，body=null。ladder_notask 的 G1 unbound_seek 为 sent=false，仅有无归属任务的 outside 交互，没有 pre/post/gate/next。
* ladder_missing 的 CharacterHealth 缺失，快照 canClimb=null。实际占用表达式若已执行，flags.occupied 记录其实际布尔，未执行且快照不全时未知。手写样例的 status 首因仍为 missing_status。ladder.removed=true 时坐标和 positive 留空。next 只对同主艇坐标给实值。

## 与独立评审的共同固定集

可直接供 validation_authority/bcl.py 使用的固定 88 例保留在 `/private/tmp/dda-auth-test.Lq9hxUtv/`，两模式各 44 例，含 scope、cut、dead、stop。ZIP 为同路径后缀 `-bcl.zip`，SHA-256 `ed73792d580bcb99819b5278c0d7c0417c59129b446ece638699949980bfd4a6`。解包根就是 active/ 和 shadow/。最新 check.py 复建这 88 例完全相同的 1388 个 JSONL，另把 notask 和 gone 置于 extra/{active,shadow}/，不改原 88 例分母。
