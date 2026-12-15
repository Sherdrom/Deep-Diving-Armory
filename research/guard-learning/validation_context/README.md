# 双 L 第七列独立核对

仅用于外部评审已核回的 W107 观察诊断包。槽 a、b 各按 27255、27262 顺序两局。项目根运行，四个参数由评审独立提供，后三项是小写 SHA-256。

```sh
python3 -I -B -S research/guard-learning/validation_context/audit.py "$ZIP" "$SHA256" "$REQUEST" "$APPROVAL"
python3 -I -B -S research/guard-learning/validation_context/test_audit.py -v
```

第一条成功仅向 stdout 输出一份 `validation-context/1` JSON。缺件、摘要不符、版本不符、票据或数值冲突时非零退出，不输出部分统计。只用标准库和本目录纯函数，按原路径直接读 ZIP，不解包、不导入包内代码、不执行工程读者、不加载其他档案。第二条是独立的内存手写测试，替换的合成来源锚只在测试期间存在。无运行数据或原生通过声明。

## 证据链

- 核 ZIP、evidence/SHA256SUMS、run/pending/request.json、发布清单、观察 API、部署与两臂冻结、外钉 APPROVAL 对应的历史范围及已消费记录。仅收 DIAGNOSTIC_ONLY，禁混用夹具或训练授权。接口锚取自 route_context_trial 的 README 和 openings.py。沿用外部原审的发布谱系、资源回收、引擎实装和角色终点资格，本工具不签发、不重新裁决这些项目。
- 按每局 binding 至 round_end 和 starts 至 positions 对齐。独立从两席 enter、before、route_inputs、ranks、execution、return 与 closure 恢复执行序号。局内新排名按席计 call，执行按席计 seq，按全局两席合并到达顺序从零计抽号。核原文 wire、角色、同帧 life_request、proposal、choice、掩码、实际目标和返回。逐行重算 reach6-join/1 关联摘要（含原始 sample 与实际行号），同时与 result 和 receipt 比对。
- 逐局核对权重包及作业中的抽数域和起始序号，按[原生端算法](../policy110/Residual.cs)独立重算。取 UTF-8 文本 `native-eval/1/{局键}/110/{十进制抽号}` 的 SHA-256 高 52 位，加 0.5 后除以 2 的 52 次方。原抽值必须逐个精确匹配，包含空集和强制选择。再核样本摘要，按原六列和已绑定 L 权重复算逆累计分布下标。若 sample 带 scores、probabilities 或 probs，亦逐项比对，容差 2e-12。输出 prngRegenerated=true 仅指模型选路抽数，未重建引擎随机过程。
- 第七列用局初登记的无向图重建，逐票核与当拍完整图摘要一致，保留候选顺序。全对最短路截到六跳，排除自身与不可达项。对候选 i 计算 Σ(60 整除 d(i,j)) / (60 × (房间数−1))，同时检查原点至各候选的倒距离和候选度列。逐值精确比较，核旁表原字节、顺序、逐行票据及 life_endpoint 与 before_clear 之间的封口。日志没有每拍重存完整图，无法从摘要证明真实对象或隐藏状态。

## 读数

`lanes.a/b.rounds[]` 按局给出两席 seats 和 totals。槽 totals、按开局合并 openings 和全体 totals 都先累加分子分母再算率，分母为零时用 null。跨局从不混组。

- requests = empty + forced + multi。前两类照核抽号，不参与冲突率。noRankReturns 为没有新排名的调用返回，resumed 为无排名恢复执行，二者都不消耗抽号。candidates 包含单项，multiCandidates 仅多选位置。
- six 和 seven 分别以同一票内数值精确相同的六元组、追加原位第七列后的七元组分组。Distinct 为各票类别数之和。WithDuplicates 为出现任一同值组的票数，ChosenTied 为实际所选仍有同值替身的票数，分母均为 multi。
- TiedItems 为非单例组内候选总数，分母 multiCandidates。TiedPairs 为各组大小 m 的 m(m−1)/2 之和，分母 possiblePairs。resolved 为对应六列计数减七列计数。同分异向量不算同类。第七列不进入选择，不推断改选、胜率、因果或使用资格。

[独立核验真实观察包](../route_context_trial/RESULT.md)通过。手写覆盖内存整包、分母、精度、六跳、部分拆分、错票、错抽值、串局、缺行、错角色、重排和改列等。实测四局中一局没有新请求，仍计入整局观察。
