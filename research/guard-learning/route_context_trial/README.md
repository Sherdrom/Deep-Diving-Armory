# W107 双 L 第七列观察诊断

**[原生观察与扩展回放](RESULT.md)已完成，限诊断。** 四局确认 53 次请求、1,631 个候选。零读出扩展及加宽后，回放保留全部选择。该次许可已消费。

以下为当时的设计及离线预检。仅用于一次独立开发诊断。a 是已发布父版，b 是它的直接发布子版。两个进程错峰至少 4 秒，每个进程依次执行 27255、27262，各一个独立局键。最多 2 次 Boot、4 局、0 重试。任一门失败按原流程停批。四局不得计入训练、留出、任何 wk 系列对照、晋级或胜率。

## 离线预检

项目根运行。只需既有静态依赖、封存源码和编译器。没有安装许可或启动游戏的步骤。

```sh
s=research/guard-learning/route_context_trial
python3 -I -B -S "$s/test_trial.py"
shasum -a 256 "$s"/*.py
```

本轮输出为 14 次新请求，按 a0、a1、b0、b1 依次是 18、12、18、12 个候选，41 个拒收检查通过。两臂每臂抽号 0,1,2 和 0,1,2,3。第二局含空集，逐局有缓存恢复、个人死亡、同拍期限和后继。数字来自手写图和合成角色。测试在临时目录用手写权重和隔离发布记录形状走原 load_parent。仅在组装夹具期间替换发布资格、模板实物、原机基线和锁，完整 C# 宿主仅单核编译。独立解释器以原门拒收合成发布、合成树、缺失批准、混入其他用途或已消费请求，未调用真实调度器。另走两个串行的 BCL 双局进程和远端边变化拒收例，用真实选路及旁表读者复核，实测无消费记录时拒绝打包。临时树自动删除。未验证真实发布对、引擎对象和实际开局、并发、ACK、清场、成功原生 ZIP 或耗时。

| 复核对象 | SHA-256 |
|---|---|
| 三件入口源码名到摘要映射的规范摘要 | `1ceaaae1147e756c81d02183bbecbae2d8c5021132e652ddd8af7024a6d471a4` |
| 观察接口及源码 | `1dbe93f48e10f490189894ef274195a27afd39e5c4b28ebdd727941daec71595` |
| 两开局登记 allow | `71e266081adf4b885551a35fe909a6368bae89ec1f06adbfdb09c0cf200e3825` |
| 私有 evalspec.py | `f58eb1e198d73d102bd75967969abcde576e31762491bcacaec9c342ebb4f417` |
| 私有 evalguard.py | `1d420d05a4d4501053d0c0eadb241cf66d45476b9abfbed3c7963382774bf6ca` |

## 两份已见登记

只取原 107 包的两份 dispatch.json 中的 job。openings.py 锁整包、两条原声明以及只置换部署版本、单命标记与局键后的两条内容。起点对应两个不同布局，不能把 W 解读为两张 Wreck。两者都是 mode N、tier 8，双 deep_ghost_hunter_elite、猎手套装 0、对方 ddacrew。N 是原 N8 舞台协议，两臂实际选项均由冻结 L 返回。

| 顺序 | 布局及舱号 | 入侵者套装 | 角色位移 | 静态 Path 边示例 |
|---|---|---|---|---|
| 27255 | Wreck deep_meet_on_the_battleground，71→40 | 1，deep_grizzlies_leader_elite | +70、+30、−100 | 1259→1570 |
| 27262 | BeaconStation deep_close_combat_4，114→142 | 2，deep_grizzlies_political_commissar | −70、−30、+100 | 309→20 |

原 native_eval 登记和出生读者固定套装 1，且用首图资料核两局。本投影把完整 job 分别绑定到两份原 profile、载图摘要、开局、角色及命令，继续核实际 roster、stage 和单命。旧 BeaconStation 的 WayPoint 省略 IsDisabled，按原 Load 默认 false 核静态一跳，动态通行仍须实测。启动时的 Binding.Graph 与每次本人排序时实际 Map 的 Rooms 和 Links 全量对照。任何矛盾拒收。每个新请求在原 HotPolicy.Choose 之前截取，Life.Request 后用原票据确认。仅六列和掩码进入原选择头，抽数域为 native-eval/1/独立局键，逐局从 0 起，缓存与回执不耗号。两臂引擎随机性未锁。

## 未来由评审执行

以下命令仅在另行许可并结束其他负载窗口后使用。取两个独立核定的已发布 resident-finished 文件名和外部 SHA。仅支持 b.previous 逐字段等于 a 完整发布引用，且 b 连续增加 1 或 2 个优化步。禁止跳过中间发布或退役记录；不接受散装权重、旧评估批准或任意路径。RUN 由评审选定，为 ctx 后接 12 个小写十六进制字符。DRAFT、REQUEST、APPROVAL 均由评审独立核准，勿从来件自行批准。

```sh
umask 077
s=research/guard-learning/route_context_trial
d=$(mktemp -d /private/tmp/ctx-review.XXXXXXXX)
python3 -I -B -S "$s/trial.py" draft "$RUN" "L:$PARENT_FILE:$PARENT_SHA" "L:$CHILD_FILE:$CHILD_SHA" "$d/draft.json"
w=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
t="$w/$RUN"
python3 -I -B -S "$s/trial.py" prepare "$w" "$d/draft.json" "$DRAFT"
python3 -I -B -S "$s/trial.py" inspect "$t" "$REQUEST"
```

prepare 只在空工作区取原 scheduler 全局互斥，拒绝未结训练和旧消耗。复用 resident 模板、native_eval 的真实宿主、发布源核验与两臂作业投影，以及 route_context_native 的观察接口。inspect 用已钉的请求审查文件和实装，独立重建投影对照 observation.json。评审还需独立核对 REQUEST、两份发布凭据、原始声明、实际编译件与源码、运行树、冻结、沙箱和读者。签发器不在本目录。

只准外部评审在 ResearchArchives/route-context-approvals/$RUN.json 放置本人私有、0600、非链接的规范 JSON。按 Python json.dumps(sort_keys=True,separators=(',',':'),allow_nan=False) 默认转义、UTF-8 和末尾单 LF 取 SHA。只允许下表字段，必须逐值同型。

| 字段 | 值 |
|---|---|
| schema | route-context-approval/1 |
| run、request | RUN、REQUEST |
| observation、evaluation | pending/request.json 中同名 SHA，分别钉 observation.json、eval.json |
| allow、seeds、lanes | pending/eval.json 同名原值，seeds 固定 [27255,27262] |
| engineStarts、games、delay、retries、updates | 2、4、4、0、0 |
| training、holdout | 均 false |
| expires | 有效期截止的 Unix 整秒 |

唯一正式入口为该私有树中经批准的 run.py。它保留原互斥、在途检查、全批及逐臂防重、实时撤销、压力及 RSS、原指纹、禁网禁派生、身份与退出回收。领取前再次核发布文件、ZIP 与成员。外侧 route-context-claims/$RUN.json 和内侧 context-claim.json 为一次性消费，另有原 spent.json。移除批准或在运行根置 revoked 可撤销，拒收后禁止复用。每次 ACK 前和整波重判都核 reach0/1.jsonl、events 和 runtime，含旁表封口、本人票据、完整清场和跨局释放。失败保留原始到错前缀及清场证据，不生成成功包。

```sh
python3 -I -B -S "$t/pending/source/run.py" "$REQUEST" "$APPROVAL"
```

只在四局成功并清场后进行以下操作。复用原脱敏白名单，排除外部批准、私有游戏树、编译件及个人日志。打包前和临时解包后用同一只读入口比对收据，输出 ZIP 和收据 SHA。收到包后应先按外部 SHA 核定 ZIP 和脚本，使用外部 REQUEST、APPROVAL 禁启动重判。

```sh
set -euo pipefail
python3 -I -B -S "$s/../route_context_native/verify.py" native "$t" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$s/trial.py" pack "$t" "$REQUEST" "$APPROVAL" "$d/ctx-$RUN.zip"
shasum -a 256 "$d/ctx-$RUN.zip"
unzip -q "$d/ctx-$RUN.zip" -d "$d/readback"
(cd "$d/readback/evidence" && shasum -a 256 -c SHA256SUMS && python3 -I -B -S verify.py native run "$REQUEST" "$APPROVAL" | cmp - receipt.json)
```

成功仅为 DIAGNOSTIC_ONLY，authorized、trainable、trainingEligible、holdout 均为 false，训练抽数与更新均为 0。原始资料和审批不得进入其他评估与训练账本。
