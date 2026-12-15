# 原生第七列观察和扩展兼容性

2026-12-15，作业 `ctx8b6f3b8af5ec`。原生观察结果为 `DIAGNOSTIC_ONLY`，独立读者与离线回放通过。53 次新请求均为多选，涉及 1,631 个候选。六列完全相同导致所选房间无法单独区分的情况从 13 次降至 1 次。游戏中的选择全程由原六列模型产生，新增列只记入同一时刻的旁表。没有把这四局用于训练、计分、留出或晋级。

## 观察的内容

对每个候选房间，在当拍用于枚举合法选项的原图上算最短距离。把一至六跳范围内其他房间的距离倒数求和，再除以图内除自身外的房间总数。该数值描述周边的连通程度，不含未来状态、目标实际位置或任务结局，也不保证可实际通行。详见[提取接口](../route_context_port/README.md)和[独立计数口径](../validation_context/README.md)。

两进程错峰，各在原生引擎内依次完整执行两个已见的开发开局。按当次请求原顺序逐项核对，统计所选候选在同一票中是否至少有一个特征完全相同的其他候选。分母不含没有新排名的返回。没有请求的整局仍留在来源表中。

| 槽和发布步号 | 开局 | 新多选 | 候选总数 | 所选有同值候选，六列 → 七列 |
|---|---:|---:|---:|---:|
| a · 217 | 27255 | 27 | 878 | 6 → 1 |
| a · 217 | 27262 | 0 | 0 | 无分母 |
| b · 219 | 27255 | 20 | 693 | 6 → 0 |
| b · 219 | 27262 | 6 | 60 | 1 → 0 |
| 合计 | 4 局 | 53 | 1,631 | 13 → 1 |

同一票内所有无序候选对合计 25,914 对，同值对从 592 降到 48。仍有任意同值候选的请求从 49 次降至 36 次。761 次无新排名返回、0 次恢复不增抽号。绝大多数输入来自 27255，结论只描述实际观察到的输入，不能按候选或票夸大为独立局数。

**可核对的例子。** 两槽首局第 2 帧，h0 的下标 8 和 13 对应房间 97 和 124。原向量同为 `[1,1,1,1,0.8,1]`，新增列分别约为 0.404825、0.396930。核 `evidence/run/output/{a,b}/capture/runtime.jsonl` 第 4 行和同目录 `reach0.jsonl` 第 1 行。a 选 124、b 选 97，各自使用独立评价抽数。旧网络给同值候选相同分数，随机采样仍能选中不同下标。

**仍未区分的例子。** a 槽首局第 1941 帧，h0 选择下标 23 的房间 336。下标 25 的房间 338 与它六列都相同，第七列也同为约 0.137281。核该槽 `runtime.jsonl` 第 16099 行、`reach0.jsonl` 第 13 行。仅增加网络宽度也无法区分完全相同的向量。

## 回放兼容性

- 两份已发布的父版分别为第 346 批和第 348 批，训练游标 12317 和 12441。局内只用评价抽数，独立复算与落盘值相同。父版权重、动量、训练游标和正式加载路径不变。
- [回放入口](../route_context_replay/README.md)给原 6 → 8 → 1 残差头挂一个 7 → 8 → 1 并行修正分支，新增 72 个参数，读出初始化为零。将新增分支显式加宽至 16，并分别复载两种宽度。每版又各核一次有列和缺列回退，53 × 8 = 424 次比较。Python 内分数、概率、所选概率逐位相等，首选和原抽样下标全同。实际列缺行、错位、损坏仍会拒收。
- 复算原生六列的分数和概率，最大绝对误差分别为 8.89e−16 与 1.12e−16 以内。掩码、抽号、抽值与抽样下标逐项一致。原生没有另存贪心下标，按原分数取首个最大值重建。53 次实际抽选中 36 次和贪心选择不同。
- 本次只在原生旁路取数、离线扩展回放。尚未用训练后的七列分支控制游戏，没有新增梯度、优化、胜率证据或正式模型发布。

## 复核

原生包 `ctx-ctx8b6f3b8af5ec.zip`，收据 `091e89a2255101c1c431406677b2acd6a4cf8eded63718c1efa05cfce23fcd36`，观察清单 `869b2914ee4c2a23137c9c13789168964900abd22bed0c00973e21cb859c75b6`。独立报告包 `context-replay-ctx8b6f3b8af5ec.zip`，其中 `replay.json` 的 SHA-256 为 `a810c8a74f08469daf45735ecbb2a6e0423363b9e8528f2f119329fbfa7ed9c9`。

仓库 `research/guard-learning` 下运行。依赖本机长期库两份已发布检查点及各自的波次包。复核不开引擎，不调用更新器，不执行包内代码。

```sh
set -eo pipefail
lib="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
z="$lib/ctx-ctx8b6f3b8af5ec.zip"
proof="$lib/context-replay-ctx8b6f3b8af5ec.zip"
pin=aa633ecad87deebf93f3271154bc8819a1970e41398a85865ecca82af10e65eb
request=e330656dc7b6379aa61c5a106bb125f1ebef94cf21980b634106af204d858ce9
approval=085da1f526faf6fa59cc4bcf063db95d9cc742fd771c0b594b4006c357beeb03
audit=189a3bbd1cff0bed8f1b8227fbde9d4df01c2749696d804ee0bd5dbd5d16df0b
test "$(shasum -a 256 "$z" | cut -d' ' -f1)" = "$pin"
test "$(shasum -a 256 "$proof" | cut -d' ' -f1)" = "1e95cb3660dd2f0b2c1684cfd5e79bed54df10cc586ae2d69140e281676851ed"
d=$(mktemp -d)
unzip -q "$proof" -d "$d"
(cd "$d" && shasum -a 256 -c SHA256SUMS)
python3 -I -B -S validation_context/audit.py "$z" "$pin" "$request" "$approval" | cmp - "$d/independent.json"
python3 -I -B -S route_context_replay/replay.py "$z" "$pin" "$request" "$approval" "$d/independent.json" "$audit" | cmp - "$d/replay.json"
```
