# 114-V 单局训练前对账

版本 `single-life-pretraining-audit/114-V.1`。只读基准 `f2bc8a1a998b90941a5e358ab12324ec15fbefe0`。不扫描工作树。只有手写数据经过本轮核验。111 STOP、112 PARTIAL 保持排除，未读 114-E。任何输出都没有授权效力。

## 指定一份已冻结证据

在本目录或解压后的 code 目录使用 Python 3.9+。从评审独立渠道取得清单文件和其 SHA-256。不要把临时自算的摘要当外部证明。

```sh
python3 -I -B check.py --folder "$EVIDENCE" --manifest "$MANIFEST" --sha256 "$MANIFEST_SHA" --policy110 "$POLICY110_ZIP"
```

省略最后一项时取长期库的原版 policy110 ZIP。标准输出只有对账结果或拒绝位置与原因。输入清单例见包内 `cases/joined/manifest.json`。字段为 schema、origin、episode、pid、actors（两席后接入侵者）、seed（开局）、opening、geometry、journal（纯字母数字单目录名）、files（仅下列七个相对文件的原字节 SHA-256）。入口只读 jobs.json 单项、source.json、freeze.json、episode.json、receipt.json 及指定 journal 的 events.jsonl、runtime.jsonl。要求 v2、单生命、N、种子 110 的第八步、起始游标 160。来源与冻结的 base、freeze.files 中计划及来源、身份与原始证据摘要必须相合。原生只支持外部事先钉住的 native-development / PASS 且两个训练标志均 false 的证据审计。手写必须是 handwritten / fixture-only / FIXTURE_ONLY。接口不核引擎二进制、系统身份或外部签收链，摘要不能单独证明真实出处。遇不兼容的字段、阶段或身份须保留首差，交工程确认。

## 如何读结果

* events 依行号核每帧有效角色、首次真实死亡及后续引用。只有 life_end 关闭该席。按 0、30、…、5400 的原始状态重算首终局，入侵者倒地或死亡且归因追猎席则胜，另遇入侵者死亡、双猎死亡或时限则终止。死亡前同帧已消费项保留，死亡后拒绝该席新请求。先独算再对照 verdict。
* runtime 依本席 call、执行 seq、原始 wire 摘要、生命事件行和全局 counter 交叉对齐。按原序输入六列，原始合法列表上的掩码全真。空集与单项各耗一抽，梯度为零。缓存恢复另记执行序号。callbacks、returns、close、receivedAt 分开，只有本人后续 before 的相同回执及 previousSeq 可证明送达。可追溯性与学习项分开，未对动作因果、路径改善或六列产生前的感知真实性做推断。
* requests 中给出每次消费的票据、位置、六列、分布所选概率和未乘奖励的 64 项导数。顶层仅一次 teamReward，gradient 为该符号乘所有消费导数之和。分母恒为一，零决定或零总导数标 SKIP_NO_SIGNAL。无优化、无权重导出。日志行号从 1 开始，数组下标从 0 开始。
* fixtures.py 的 joined 与 parallel 是同一虚构身份的两种完整替代输入，不能并成两局。loss 检负号与死前贡献，quiet 检完整空局。suite.py 先固定样例、错误分类、脚本及预算再执行一次主核。review.py 独立从两条原始流按固定选择做中心差分，再只对 loss 使用 113 原解码及单步导数对照，不调用更新。数值误差界分别为 1e-8 与 2e-12。design.expected 数组依次为新请求、多选、实发新选、收到、缓存、奖励、终局帧。
* 只读验包在解压根执行 `sh verify.sh`。它检查封存字节、主核、异进程独算及首差状态，不重跑样例，不读取外部工作目录或启动任何程序服务。逐例见 main、independent、cases。核验工具不代替下一轮对实际接口和独立来源的授权审查。
