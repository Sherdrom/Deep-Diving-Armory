# wk17 W1 冻结预测演示流

只读已签的 36 局 L219。仅供冻结预测对照，禁止训练、调参、选模或作为正式留出。无引擎、模型前向、优化、授权或联网操作。不会执行 ZIP 中的代码。

在 research/guard-learning 下运行，输出目录须尚不存在。

```sh
python3 -I -B -S intent_transfer/test_extract.py -v
python3 -I -B -S intent_transfer/extract.py --out /private/tmp/wk17-l219-replay
```

输入固定在本机 ResearchArchives 的 native-eval-wk17-59af987a085a.zip，SHA256 为
`59af987a085a073f3a327efd8a6566bdf9e840416982ff036b5280a246bb2177`。
外包、completed.json 和 panel/index.json 分别钉摘要。按面板 jobs 原序遍历，每包仅打开物理目标槽的个人流，局序为 0、1。三组各六个开局、两次轮换。第一次取 a，第二次取 b。每次均要求逻辑 A、发布步 219、模型和状态齐符。部署模板的 mode=N 不识别策略，实际采用 worker job 的 arm=L、frozen-six/1、封存模型字节、外部选择票与返回目标。六个种子各出现六次，不能视作 36 张独立地图。

- events.jsonl 每个 enter 一行，顺序保持原始双席交错。game、seat、frame、call、origin 在 enter 固定。game、seat 供划界与分席，不据身份构造特征。个人历史按 (game, seat) 隔离，跨局清空。
- 当次 ranked、goal、options、selected 只能在本次调用返回后读入历史。ranked 表明新 route_inputs，含空排名。goal 严格用 return.target，options 只数本次合法项，selected 只取合法序列中实际返回目标对应的六列浮点数。无新排名返回保留 goal，options 为 0，selected 为 null。seek 恢复不另发一行。请求号、执行序号和 enter 次数独立核对。
- manifest.json 的 schema 为 intent-transfer/1。根和每局 split 均为 replay-only。events 给出 file、rows、sha256。games 每项列 game、opening 整数、series、repeat、slot、index、rows、seats、firstLine、frameRange、source。firstLine 为输出首行，从 1 计。帧范围是首末 enter 帧，零调用局记 null，保留双席计数。source 的 firstLine 和 lastLine 是内层 evidence/run/output/<slot>/capture/runtime.jsonl 原局区间，含两端。source 还保留 ZIP、收据、请求、个人流及局段摘要，供追溯。
- 复用现有九字段约定和 JSON 严格读者。对照原收据、面板投影、两流前缀、注册、身份、旁表、逐票和逐席计数，任何不一致拒绝导出。没有胜负、终点或回报字段。清单计数、来源及分组是审计数据，不应进入拍前预测。

本机复核共 4,343 行，h0 为 2,121 行，h1 为 2,222 行。774 行新排名全部为多选，另外 3,569 行无新排名。无整局零调用或无排名恢复执行，空排名、零调用与缓存恢复由手写夹具覆盖。
