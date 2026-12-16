# G1、G2 与 G3 离线管线

从仓库根目录运行：

```sh
dotnet build research/ai-trainer/csharp
python3 research/ai-trainer/python/verify.py
```

- `models/` 保存 G1 图网络和 G2 四个决策头的原始权重与架构，以及 G3 行为契约。
- `csharp/` 是独立的 net8.0 BCL 推理项目。CLI 接受模型目录参数，从标准输入逐行读取 JSON。图输入包含 `x, links, scene, extra, local, reset`，同一进程内连续传递 GRU 状态。传入 `{"sampling": ...}` 可运行 G3 契约采样样例。
- `csharp/bridge/` 保存原投影的游戏源码和宿主侧 GateHost、Resident 快照。它们依赖游戏或采集宿主，独立推理项目编译时排除此目录。
- `python/` 包含标准库参考前向、G3 回放与梯度计算。自测使用合成轨迹、16 组行为样例和 65 维中心差分。另有 PyTorch 实现 `graph_torch.py` 和 `module_model.py`，使用这两个模块需要安装 torch。

完整历史可在干净工作区运行 `git checkout archive/guard-learning-20261216` 查看，或用 `git show archive/guard-learning-20261216:research/guard-learning/README.md` 直接阅读旧入口。
