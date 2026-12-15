# 第七列零读出过桥

[真实观察包复核](../route_context_trial/RESULT.md)已完成。53 次请求共 424 次比较全部保留原结果。

仅复核已通过独立审计的 W107 双 L 观察包。两槽均按 27255、27262 原顺序。a 限第 346 批第 217 步，b 限第 348 批第 219 步。只读 ZIP 与已发布检查点，不解包、不导入包内代码、不生成许可或策略文件。

## 调用

在仓库根执行。前四项参数与 `validation_context/audit.py` 一致。后两项为评审提供的独立审计 stdout 原文件和外部 SHA-256，保留原有末尾换行。各摘要均为 64 位小写十六进制。不要对来件现算摘要充当独立凭据。

```sh
d=research/guard-learning/route_context_replay
python3 -I -B -S "$d/test_replay.py" -v
python3 -I -B -S "$d/replay.py" "$ZIP" "$ZIP_SHA" "$REQUEST" "$APPROVAL" "$VALIDATION_JSON" "$VALIDATION_SHA"
```

默认从 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives` 取两份已发布 resident-finished JSON 及其 resident-wave ZIP。可用 `--publications DIR` 指向拥有相同四个文件的只读副本。观察包只带选路模型和发布引用，缺少父状态原件时拒收，不从权重猜动量或游标。文件名、摘要和直接发布关系均由已核观察包及原 diagnostic.chain 约束。

退出 0 输出 MATCH。退出 1 将首错写到 stderr，无成功报告。若某槽两局合计没有候选，退出 2 并输出 INSUFFICIENT_COVERAGE。报告按槽和局保留空、单项、多选、无排名返回和恢复数。仅有单项时不能推断多选表现。

## 口径

- 先用原 audit.review 重算独立验证，逐字节比对外部报告。再按原顺序读取两个流和旁表，核整图、有序六列、同拍第七列、票据关联摘要和实际目标。每张新票用原评价域 `native-eval/1/{episode}` 从零计数，空集和单项都计，缓存与恢复不重计。整图只有局初全量和逐票摘要，无法由日志重新观察运行时对象。
- 分别 attach 宽 8、显式 widen 到 16，两者再按摘要在内存序列化复载。四个版本各核实列和人为缺列回退，共八次。任何实际旁表缺行、错位均拒收。模型只接收六列、掩码和可选标量。Python 对分数、概率、选择概率逐位核 binary64，贪心和同抽下标精确一致。父状态及内嵌副本均比原始规范字节，含权重、动量、优化器、谱系与训练游标。
- 原生记录分数、概率绝对误差至多 2e-12。掩码、原抽号、抽值和实际下标精确。HotPolicy 没有记录 L 的 greedy 字段，按 Residual.Evaluate 从原分数和掩码取首个最大项，单独核下标。N 的建议不参与核算。采样偏离贪心本身不算漂移。缺少原生分数或概率向量时拒收。
- tickets 中 input 指本局 runtime 行，proposal、choice 从本局 binding 行起算，line 指本局旁表行，均从 1 起。pythonBits 绑定数组长度、贪心及采样下标、原分数、概率及所选概率。报告不含可发布模型，无训练、留出或晋级资格。

小例复用 validation_context 的手写流，独立临时目录放合成检查点和测试包，仅测试上下文替换合成来源锚。原门拒绝合成包。四条固定多选抽值均落在首个并列最大项，另以非全真掩码小例核非贪心抽数。手写测试本身不读取真实诊断包。
