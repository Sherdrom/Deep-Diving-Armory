# 配对开发评估的选路机会复核

只读已由评审核准的完整开发面板。六个几何各重复两次，第二次调换物理槽。三项比较分别保留各自的 24 局，A 始终为末版 L。B 按集合键后缀 n、l、f 分别为原生 N、训练前 L、原手写 Follow。没有跨比较复用对局，不输出胜率或修改主判。

## 运行

在本目录运行。评审提供冻结目录、其 index.json 外部摘要、已审的 18 份同名 ZIP/JSON 对所在目录、开局前的设计摘要，以及 [reconcile.py](../eval_campaign/reconcile.py) 不带 `--run` 的完整标准输出和该报告的外部摘要。一条命令同时处理三套，报告与原包允许整体搬迁。不要用部分技术报告、单独计分表或临时自签摘要替代完整核准材料。

```sh
python3 -I -B -S test_opportunity.py -v
python3 -I -B -S analyze.py "$FREEZE" "$INDEX_SHA" "$ARCHIVES" "$REPORT" "$REPORT_SHA" --design-pin "$DESIGN_SHA" > "$OUT/opportunity.json"
```

默认沿用 [eval_review](../eval_review/README.md) 的构建见证路径，可加 `--build-witness /绝对路径/原见证.zip` 指向迁移后的同一文件。该见证只读取钉住的 source.json。命令不查找结果，不读取训练档、不执行包中程序、不启动引擎、不写输入文件。只在退出码 0 时取用标准输出。

用开局前独立存下的 DESIGN_SHA 锁定设计、读者代码、已审索引、两端发布身份、槽位映射及评分计划。沿用本地只读读者从每个 ZIP 复核清单、签收、进程、两席、实装、原始流、清场和首终局，再核对完整报告的投影、归属、终点和计数。仅检查逐局事实和面板完整性，不复算报告中的汇总胜负，不导出战绩。外部谱系签审是前提，此处只核冻结链及实载端点。错版、缺臂、重复、错抽号、未观察到首终点或任何断链均失败，未生成部分分数。

## 读数

- `contrasts.<系列>.games` 逐局列物理 slot、逻辑 arm、seed、repeat、首终点 ticks、死亡帧 deaths。未证死亡为 null。ZIP 内行号相对 `evidence/run/output/<slot>/capture/`，endpointLine 对应 events.jsonl，runtimeLine、requestLine、closeLine 对应 runtime.jsonl，均从 1 开始。offset 是两流各自的零基偏移。
- L/N 的 `seats.h0/h1` 与 `team` 分开列 requests（含空集、强制）、ranked（非空）、multi（至少两项）及各自首末帧。无票保留整局，首末帧为 null。calls 含缓存，cache 不产生新票。issued 按有首次原生回调的执行序号计，含恢复；freshIssued 排除恢复，multiIssued 再排除强制。callbacks 统计返回已核实的回调次数，callbackTicks 统计去重帧。windows 保留每笔闭合和回调，未发的 issued 为空。终点截尾不删票。
- intervals 是所有已发执行的半开区间 [首次回调, 闭合) 的并集，含无排名恢复，队伍口径两席重叠只计一次。同帧发闭记实发、在途时长零。inFlight 为并集帧数，fraction 除以本局 ticks；freshInFlight 只含新选。窗口说明有在途执行，不保证每帧都在驱动。
- 60 帧/秒。末 10 秒请求点为 (T−600,T]，时长为 [T−600,T)，分别列 noRequest、noMulti 和 noFlight。liveFrames 按个人死亡帧截断，队伍为至少一席存活；空档未必意味着还有可操作的人员。短局仅显示实测片段，满窗汇总排除。tail.neither 表示无新请求且无在途。无票不等于没有别的控制行为。
- F 单列 `follow.seats` 的累计计数、最后采样帧、首次观测到正数的帧，observed 为两席末次可见累计值之和。死亡后不补采，末次采样至死亡之间不外推，无法恢复精确回调和在途。F 没有选路分母。
- 仅 L 的每张新多选（含未发及截尾）进入 shadow。对原顺序六列和合法掩码，复用已校验的原抽数一次，比较 parent（冻结起点）、terminal（冻结末版）和 base（模型固定底分单独 softmax）。base 不等于原生 route-v6 排序。nativeRank 是原生 N 的候选下标，N 实际局没有 L 抽数。parentToTerminal、baseToTerminal、baseToParent 均按后者减前者。changed 计同抽不同选，changedIssued 限实际行为已发票；tv 是概率绝对差和的一半，chosenDelta 是实际行为所选项概率差，absChosenDelta 是其绝对值。first 标出首次分歧，后续仅是实际经历条件下的逐票比较，不能沿用实际后果。
- `contrasts.<系列>.arms.A/B` 先按局计算，再在几何内平均两次，最后 equalGeometry 等权平均；byGeometry 保留分组和各项分母。计数与布尔量另列 total。无多选局改选次数为零、比例及概率差为 null；条件均值只纳入实际有值的局和几何，并列 games、geometries。不把票、帧或重复局当独立几何。这里能核实机会与条件选择差异，不能归因胜负或外推实力。

旧 wk15 的训练计划曾中断，未生成原定末版。其设计仅保留为格式测试。独立设计必须指定父版、完整计划号、训练步数和目标文件名，不能按胜负替换训练端点。
