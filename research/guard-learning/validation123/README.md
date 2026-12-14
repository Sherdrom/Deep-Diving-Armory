# 123-V 单进程双局只读取证

仅适配 122-E 的同场景 N 组。外部原包名和锚在 `origin.py`，默认只读本机长期库 ResearchArchives。先核原 ZIP 摘要；原包解压后的 evidence 目录在启用 pipefail 的 shell 中执行 `sh verify.sh | cmp - receipt.json`。本审计包解压进入 resident-life-123V-* 根，在同类 shell 中执行

```sh
set -eo pipefail
shasum -a 256 -c SHA256SUMS
sh code/verify.sh | cmp - receipt.json
```

只读进程禁建文件、启动子进程及网络，不执行原包代码。核外部 ZIP、归档内封印、主核输出与反查结果。若保存的是 STOP，仅核首差材料，不再尝试原计算。原始证据仍在原包，报告行号按 native/batch 下各 JSONL **全文件一基**。没有附带游戏、密钥、控制日志或训练样本。

## 接口与证据边界

- `origin.envelope` 先核模板替换实装构建与局键后的规范 JSON、全部部署、单局绑定、content、gate 原字节和两条原始前缀。派生 round 文件只查摘要。另核进程观察与退出。现场进程身份依赖冻结监护证据。
- `boundary.inspect(b, external_pin)` 输入独立固定的双局资料及摘要。结构见 `cases.pair`。新来源需重新核定外部锚、实装和归属，不能靠自算摘要取得任何资格。`life.forward` 按原始顺序查格，`trace.join` 从本人 enter 建账，只有完整闭合出现在同席下一次 before 并逐字段相符才计可见。enter 内到期先闭合再可见，缓存返回沿用最近决定，不视作新执行。cache 四列为运行行、帧、源序号、当时是否仍有活动执行。当前仅支持有排名的执行及非空合法域，遇无排名重启执行或未知类型拒收。合法顺序按六跳图重建，核六列形状、距离与度数、原生最高分和返回，未独立还原全部记忆特征。
- `cross.compare(b,report)` 无主读者依赖，按局键分桶，从闭合行反查回调、首次可见与票据，再按人物反向核每格实态或死亡引用，按原始 DDARAID 重判首次终局。死亡生效点使用同一对象确认的 life_end，移除另核。死亡前末帧为位置，最近的完整裁判状态取上一采样点。不能由倒地、缺行或移除推定死亡。续行统计严格在切点之后。两流同帧无共同的全序号，局键、票据、局部时钟与各流内部顺序是跨流证据上限。
- 活动清空查 isolated、clear_check 及 between_check 或 final_check。pending 在事件表清空前。弱引用按会话、物理世界、主艇、h0、h1、入场者顺序累计，每次 clear 仍活任一项即挡住回收门。有限根扫描无命中不证明无根。内存以字节计，gen2 为累计次数。冷启只算一次。loadReported 含布置，advance 为推进到末次轮询前。clearGC 和 teardownElapsedAtRecheck 同起点，父核验证和应答等待重叠，不相加。
- `run.py` 在独立库外目录先 precheck，seal 后排他 main 一次。四组手写正例、二十八组重算外层摘要的变异，各例独立标明预期原因。验收只看可证项和反查一致，资源阴性单列。原 PARTIAL 保持，不测性能提升或训练资格。
