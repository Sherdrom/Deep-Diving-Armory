# G1 独立离线复核

**结论为 PASS_OFFLINE_ONLY。** 只接受 [G1 第二份合成模型](../intent_graph/TRAINING.md) `2bec95e1…` 和架构 `1b2919e0…`。原始观察、本人历史、候选、实际绑定和回执在无引擎夹具中能对上。原生执行、任务成功率和持续学习仍未验证。没有签发开局、训练或部署许可。[联合验证预案](PLAN.md)仍待独立冻结。

## 复测

从仓库根运行。标准库复核只需 Python，完整复核还需要本机 .NET 11 SDK 和原有空间实验包。路径改动时用 `--archive` 指向原 ZIP。两条命令都不启动游戏，不导入训练器，不反序列化训练检查点，不回写任何模型。完整复核在临时目录编译两个纯 .NET 夹具。

```sh
set -eo pipefail
D=research/guard-learning/validation_graph
B="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/intent-graph-g1-20261215-2bec95e1-r2.zip"
P=8e5572a5a8497b82d49504b836dc6c31ba96605c813f3252021ab3145642a731
python3 -I -B -S "$D/recheck.py" "$B" "$P" --streams-only
python3 -I -B -S "$D/recheck.py" "$B" "$P" | shasum -a 256
```

完整输出 SHA-256 为 `3e635ea7169d6c93029696cda6c2b363d383e1bf1b4754bfcdbf0126b41ab24e`。调用入口会先核整个 ZIP、内部清单、17 份冻结来源、读者与预案。只核流时比对原收据的对应字段。完整复核要求同机输出逐字节一致。不同平台的数学库末位可能不同。

归档内 `evidence/` 保留工程原包 `g1-bcl.zip`、训练原包 `g1-2bec95e1-synthetic.zip`、双编清单 `image.json`、独立收据 `review.json` 与摘要清单。交付时已直接核对两个编译目录的 DLL 和清单，DLL 摘要 `39094d70…`。训练侧连续 960 步与从 317 步恢复的 model、checkpoint、fit 三件相同。独立复核校验训练包的摘要、来源与步数，未重新拟合、未重编游戏模组。旧空间包为 `patrol-spatial-20261215-70de7da2d539.zip`，固定摘要见 [legacy.py](legacy.py)。

## 覆盖和反例

- [reference.py](reference.py) 独立定义 62,482 个参数的矩阵形状和输入顺序。由舱图重建六跳域，域外逆跳数应为零。独立复算并行图分支、个人 GRU、融合、动作和只读价值。16 个向量和 13 个历史见证位置对冻结 C# 前向，最大绝对差 3.56×10⁻¹⁵ 以内。17 项模型与观测负例全部拒绝。
- [challenge.py](challenge.py) 只改两跳边，输入汇总和 GRU 相同，选择从 77 变为 74。另有 64 对从零记忆出发的合成轨迹，双方自主首选、此前五次均保持，只有此前路径受阻位不同。末拍观察与任务相同。第 34 号例一边保持 74，另一边改派 89。其余 63 对未改选。只证个人历史可以影响行动，不能估算改派收益。改变价值读出不改变选择。
- [stream.py](stream.py) 和 [review.py](review.py) 从工程原包的 runtime、graph、events、trace、point 记录重建 20 组过程。关闭和旁观的旧通道逐字节与原版相同，去除新增图日志后回调序列一致。主动与旁观各 73 次前向，最大绝对差 2.67×10⁻¹⁵ 以内。主动 44 次保持、29 次绑定，其中 28 次提交和 1 次空域，父版抽号消耗 0。11 次聆听中 6 次保持，78 次已发导航对应夹具回调，6 次可见本人前序。改写输入、记忆、绑定或回报等 15 项负例均被拒。夹具的排名域代表点可用，动态移除后的合法性需要原生独立证据。
- [host.py](host.py) 只用旧八局的 1,467 个调用、136 次排名和 13 次无排名恢复检验宿主协议。25 个正例、25 个拒绝例。先前两处负例的序号会提前触发另一项检查，已在正式复核前校正夹具。主动提交是合成替代值，不沿用旧局后缀推算战绩。[GraphReceiver.cs](GraphReceiver.cs) 只在独立夹具加载。正式宿主只用工程 [GraphBinding.cs](../intent_graph/GraphBinding.cs) 的单一响应链。

## 原始证据索引

进入工程内包的 `evidence/active/`。行号从 1 起。解析以事件身份和跨流绑定为准。

- `listen/graph.jsonl` 第 6、9–12、14、16 行可见任务提交、听声保留、继续导航与下次保持。
- `expire/graph.jsonl` 第 10、12、20 行可见本次观察尚无已收前序，之后才收件，下一观察才可用。不能把本次返回倒填。
- `entry/graph.jsonl` 里的跨舱执行闭合后，原任务仍可继续到舱内点。读者按任务首次实际发送核 issued。主动模式中 `invalid` 的已选点动态失效会结束任务。选点前回落和旁观保留父行为单独处理。两处时序均在读取原始流后修正了评审草案，未改动生产代码或来源。
