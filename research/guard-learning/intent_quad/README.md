# Quad 双链历史演示流

在 `research/guard-learning` 下运行，仅使用本地 Python 标准库和已有只读函数。输出目录必须尚不存在，且在仓库和长期库外。

```sh
python3 -I -B -S intent_quad/test_extract.py -v
python3 -I -B -S intent_quad/extract.py --out /private/tmp/quad-replay-new
```

只读 `quad/RESULT.md` 锁定的两个原包，分别为 `resident-quad-A-en2b1fd1fad719.zip` 和 `resident-quad-B-en8d52a510ae08.zip`。核原包及收据字节、请求和批准、已消费凭据、签收与部署、局键和档位。核包内第 348 批发布锚、原父状态和两条私有链的逐对摘要，不读取其他实验或外部发布文件。第 219 步为共同起点，实际行为版为各自第 219–243 步，最后的第 244 步没有用于本批选路。未运行包内代码，不复算成绩或更新，不签发许可。

- `events.jsonl` 每次 enter 一行，沿用 `intent_data.extract.calls`。只将 game、seat、frame、call、origin 作为当次拍前记录。按 (game, seat) 区分个人历史，换局重置，保留同帧原序。局键、席号和房号仅用于关联。
- ranked、goal、options、selected 属于本次返回后。ranked 标识新 route_inputs，含空排名。goal 取实际 return.target。options 为本次新排名合法数。selected 只取新排名非空且选中的六列。缓存返回无新排名，options 为 0，selected 为 null。无排名恢复执行不另加一行。
- `manifest.json` 根为 `intent-quad/1`，根和逐局 split 均为 `replay-only`。events 记录文件名、行数和 SHA256。games 按 A/a、A/b、B/a、B/b 各 0–24 顺序排列。每局 firstLine 从 1 开始，连续取 rows 行，seats 含 h0 和 h1，frameRange 为首末 enter 帧，零调用局记 null。source 的 firstLine、lastLine 则指原包 `evidence/run/output/<slot>/capture/runtime.jsonl` 的整局闭区间。清单中的模型、来源、行数和帧范围供核验，不能作为拍前输入。

| 组 | 局数 | enter | 新多选 | 缓存返回 | 无排名恢复执行 |
|---|---:|---:|---:|---:|---:|
| A | 50 | 12,681 | 1,163 | 11,518 | 2 |
| B | 50 | 11,490 | 1,215 | 10,275 | 0 |

逐行核回 24,171 次调用。两组均为已见 27255 场景，仅供冻结预测的历史外部对照，禁止合并训练、选模或当作独立地图留出。

- events.jsonl SHA256 `c1a0ccffb2808d015b9d5c8bb0b633404e47eb9b503823a07c671875a73c9880`
- manifest.json SHA256 `77588c75fd690dd55fea640be4d3d9eca9caaec6cbd3fb4b72ccd763494fd5a1`
