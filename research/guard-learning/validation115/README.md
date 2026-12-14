# 115-V 单局签收适配器

基准 `24d1545a8e0203e3566de185bb03d55b00d77f17`。范围限于冻结 114-E 的单局 v2 格式与 113 的质量契约。实际训练、授权、优化和权重输出恒为零。脚本不启动引擎，不扫描工作区，不执行送检包中的程序。

## 未来独立核验

在本目录或解包后的 code 内使用 Python 3.9+。归档必须已冻结，由评审另行给出 ZIP 的完整 SHA-256 与准确内层目录名。原件必须保留 114 布局和受检依赖。入口仅读 ZIP，不解压目标文件。

```sh
python3 -I -B validate.py --case candidate --archive "$FINAL_ZIP" --sha256 "$REVIEWER_SHA256" --root "$INNER_NAME"
```

标准输出为单份 JSON。拒绝时退出非零并给出原因及位置。候选模式没有自动升级入口。即使临时自算的摘要能证明字节相符，也不构成评审签发。成功仅表示该输入与所给摘要及固定证据契约一致，`authorized=false`、`release=false`、`updates=0`。原生应用前仍需对真实包、实际版本和监护器做独立审阅。未测 115-E。

固定依赖在 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/`。仅从 whole-audit-114V-C7g4GB8Y.zip 提取已双重钉住的独立 check.py 为代码依赖，使用其中的快照、行为、生命时序与十进制梯度函数。行为只取 policy110-20261214-8FdRtjJx.zip 的 finish.final、primary/state-8 和 model-8，seed 110，起始游标 160。送检包的同名程序只校验字节。

## 逐层判据

* 启动证据仅作静态核验。核单 jobs、source、freeze 列出的原件、参考场景、构建、隔离标识、intent、监护、清理、PID、双席与入侵者、场景与时钟。原生需要唯一 bindings 项精确绑定目录、起始状态、模型、清单、收据和裁判摘要。拒收旧 STOP / PARTIAL 的身份及旧旁证复用。boot 中没有 fixture 仅在其余证据齐全时可接受。实际夹具必须有显式标记，原件摘要锁定，永远不进入候选通道。
* assembled 的 trainable 必须为假。原生 PASS 派生记录只许改该位，receipt.trainingEligible 必须同时为真。两项质量位与 authorized、updates 分开核。校验只接受一个与首终局同号的整数 receipt.reward 副本，只有重建的整局结果参与一次求和。
* 逐帧验证 eligibility 后在内存投影到单生命读取器，再把样本、死亡和请求引用还原至原行号。loss 为字符串时先要求与原始裁判行十进制文本相同。每 30 帧核首次停止，死亡仅在真实 life_end 之后持续有效，未送达的死前消费不丢。用原始 route_inputs、候选顺序、合法掩码和抽号核分布、选择与消费。区分外层缓存返回、恢复执行、实发、回调、闭合、后继与本人收到。decoded.delivered 只指冻结解码流中的专门事件，实际收到量另按 before、previousSeq、前次闭合和 stats.deliveries 核算。
* 结果含每次消费的 64 项非奖励导数、一次带符号整局梯度和零信号标志。多选数仅为结构覆盖。零决定局的整局分母仍为一。不能从本轮夹具判断非零梯度、策略强度或真实训练资格。

## 只读验包

在交付包的内层根执行 `sh verify.sh | cmp - receipt.json`。该命令只复核封存结果、摘要和两个独立数值产物，不重做主批，无需源包。已固定的旧 E 包可按相同命令行格式将 case 指为 testflow、testzero 或 stop，根为 probe114-stop-20261214-oggExltJ，摘要见 design.json。stop 仅检查拒收与无奖励边界，不计算该局梯度。

suite.py 分离封存和一次主核。cases.py 的唯一合成合同只在内存中构造，保留 fixture-only 身份，不写出 PASS 记录或绑定文件。proof.py 独立从冻结夹具原始流按双精度链式法则复算，验包分支只读比较存证。遇不兼容或首差保留原包与位置，禁止改判重跑。
