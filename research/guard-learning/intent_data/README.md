# 个人意图示范事件

在 `research/guard-learning` 下使用 Python 标准库。只读本机长期库中已发布的第 299–348 批。使用既有 `validation_series.summary` 的 ZIP、摘要及 JSON 校验函数，不运行包内代码。无需启动、授权或训练。

```sh
python3 -I -B -S intent_data/test_extract.py -v
python3 -I -B -S intent_data/extract.py --out /private/tmp/intent-data-new
```

输出目录须不存在，父目录须存在且在仓库和长期库之外。脚本从第 348 批发布文件沿 previous.pin 逆向核到本段初始锚，与已签百局审核包的 25 个 ZIP、收据、请求与进程身份交叉校验。按波升序、每波 a0、a1、b0、b1 顺序读原 runtime，核局键、岗位、顺序、签收前缀、旁表、候选顺序、选择下标、执行与返回。全段与原签收计数相符后才写文件。源不符或目录已存在即拒绝，不自动换源。

## 读取约定

`events.jsonl` 每次 enter 一行。按原流先后保留同帧跨席调用。以 (game, seat) 区分历史，开局清空。call 为该席 enter 序号，包含缓存调用，与新排名序号分开。

- 拍前仅可见 game、seat、frame、call、origin。局键和席位用于关联，房号为原始标识。没有加入本次 before、回执、分数、另一席私有信息、未来或终局标签。
- **须在本次 return 之后才可使用** ranked、goal、options、selected。消费方先取前五键作当前记录，再将后四键并入本席历史。不要将整行作为当拍输入。
- ranked 表示本次确有 route_inputs，空排名也为真。goal 原样取 return.target。options 是新排名的合法项数，缓存和空集均为 0。selected 仅在新排名非空且实际选中时取该项原序六个浮点数，其他情况为 null。无排名缓存恢复执行不添行、不复用旧六列。

`manifest.json` 为 `intent-data/1`。events 含文件名、行数和原字节 SHA-256。games 按文件顺序排列，每项有 wave、slot、index、batch、game、split、seats、rows、firstLine、frameRange、source。行号从 1 开始，按 firstLine 连取 rows 行。seats 始终含 h0 和 h1，frameRange 为首末 enter 帧的闭区间，零行局记 null 且 firstLine 指向下一行。source 中的 firstLine 和 lastLine 是该局在对应槽原始 `runtime.jsonl` 内从 starts 至 positions 的行号，含两端。source 同时给出波包文件名及 SHA、收据与槽流摘要。

## 固定划分和复现

| 波 | 用途 | 局 | enter | 新排名 | 缓存调用 |
|---|---|---:|---:|---:|---:|
| 1–20 | train，学习开发 | 80 | 19,178 | 1,718 | 17,460 |
| 21–25 | validation，仅按时间验证 | 20 | 4,140 | 397 | 3,743 |

固定来源另有 3 次无排名恢复执行。两段均为同一已见 27255 场景的历史示范，验证段不用来选模。这份提取物不提供独立地图泛化、胜率或真实回报更新依据。

- events.jsonl SHA-256 `bf76e51f9168b151ff6b963a34246638e0fad846a4fd1bd251740a1ce361afc5`
- manifest.json SHA-256 `1d9afb66a0dc6aa431e81604a5f0b7af33a73e216221bb34a778d88af4e56672`
