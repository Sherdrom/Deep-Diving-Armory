# 129-V · 双局读入和单步准备

基准 be34e292。只使用长期库中 frozen.py 固定的 120-V 第 11 步、125-V 向量、126 合成账本、119 与 127 静态契约。不启动引擎、采集或签发许可。合成子状态只经管道传给独立进程，不能用作原生父版。

## 复核交付

在解包后的内层目录执行。依赖本机五份冻结 ZIP，位置由 frozen.LIB 给出。复核只读证据和合成向量，不写模型、不调用更新。

```sh
set -eo pipefail
shasum -a 256 -c SHA256SUMS
sh code/verify.sh | cmp - receipt.json
```

主核由 run.py seal 固定源、夹具和判据，once 使用独占 claim，未完成或 STOP 不得重开。检查 helpers 分别在新进程 reenter 和 independent.py 运行。重入只核原 claim、结果和合成子摘要。独立读者从第 125 轮局流按票反查第 126 轮每个到达顺序，另算选项雅可比减概率均值，核动量与参数残差。离散字段完全一致，浮点绝对误差上限 2e−12。只有 126 的 0A 固定摘要能触发一次隔离合成算术。其余三批只检验票号和信号规则，共用同一冻结父版，不能解释为连续更新。

## 下一份签收原件

收到评审固定的原件及外部清单后，才可从本目录用下列只读命令。未读取在写工程，下面是接口约定，实际字段仍须对齐。未知结构、未签收、错父版或证据缺失均阻断，不能靠补字段通过。

```sh
python3 -I -B run.py review "$BATCH_ZIP" "$REVIEW_JSON" "$REVIEW_SHA256"
```

- 清单以原字节 SHA-256 锚定。schema 为 pair-review/129，zip 是原 ZIP 的 SHA-256，plan 取 design.json 的 target。receipt 和每槽 receipt、round、events、runtime、route_inputs、ranks、actions、closure 各为 {path,sha256}，路径为 ZIP 成员全名。slots 按 source.slot 归并，拒绝复用成员。
- 每槽 source 包含 scope（native-review/129-V）、slot、episode、pid、actors、batch、parent、exe（引擎 SHA-256）、graph（规范图摘要）、status、authorized、updates、at90（ticks 与 win）和 count。外部清单绑定原包及成员，不能代替原始事件。两局收据、清场与总收据沿用 127 的 units/episodes 关联，新增要求 L、完整 verdict、trainingEligible 真、未授权、更新数零。适配器只核训练相关事实，环境签收仍须评审独立核实。
- intake.py 要求从 boot 到 done，binding 带 batch、slot、episode、policy、state、cursor。按 127 单命时钟独立复算 107 首终点和原始角色行。每个 life_request 带 reservation 或紧随一条 reserve/reserved，字段 batch、slot、k、counter、ticket，后接 119 neural 或 proposal.sample 与 choice。显式前置留证不可从事后抽数反推。runtime 校对本席有序六列、可达域、送达、行动与闭合。若新归档把预约放在另一张表，需另核原时序并只在读入层对接，不可按动作结果反推。
- pair.py 的 merge(cp,h,bundles) 输入为按完局顺序到达的两槽，均需同一 header 和具名 job。每槽 items 为 (事件,响应) 列表。按 125/126 的 new、cache、delivery、end 校验。双席共享槽内 k，抽号 229+2k+i，空集、单项和未发也消耗，缓存、重试、送达不重计。边界为 229+2×max(n0,n1)，未用号退役。终点奖励各乘一次，局内多选梯度求和，双局等权除二。无多选时 SKIP，禁止仅靠旧动量推进。
- 输出含 batch、proofs、prepared、evidenceKey，全为未授权的审核输入。prepared.identity 钉住父版、批键、双槽局键与起点，ordered 依次绑定每局证据与首终点，feedback 绑定 64 项整批梯度。后续需在独立持久账中按 identity 排他消费，并核 evidenceKey 及向量。没有原生更新入口或真实写锁。本轮只在独立合成包验证重入和中断锁止，不提供跨机器授权或真实恢复。

## 预算

九种冻结次序、一个完全手写的双局归档、19 个定因反例、中断锁、完成重入、异进程复载，共 32 项。手写归档包括单席死亡、队友继续、未发、两种终点及一局零决定，使用独立 fixture-only 命名空间。合成计时不代表原生吞吐。
