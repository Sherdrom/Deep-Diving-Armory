# G3 首批独立验收

**OFFLINE_READY_ONLY，停在启动前。** 工程禁用版、合成行为、独立审查、训练器零步恢复和数值判据通过。未调用真实准备、采集、签发或更新入口，没有训练抽号、占位锁、新权重或游标变动。本页的程序清单与离线收据均无授权效力。

首批键为 `g3-first-001`，采集键为 `ig31b44721aadff`。使用原 G1 和 G2、原空间头、第 219 步零抽数。固定两个隔离进程各两局，开发开局均为 27255，顺序 a0、a1、b0、b1。地点记忆、取证旁表和旧训练器不参与。实际游戏表现、训练增益、原生批准与回收、更新发布及中断后落盘均未实测。

## 现在可复核

从 `research/guard-learning` 执行。两份输入包存于本机长期研究归档，原字节摘要在 [audit_offline.py](audit_offline.py) 和 [收据](receipt.json)。默认复核在临时目录解包，只走无更新的合成入口。

```sh
set -eo pipefail
R="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
H="$R/g3-offline-20261216-69c55458.zip"
L="$R/g3-learning-zero-20261216-b06add0d.zip"
python3 -I -B -S validation_g3/readiness.py --inventory
python3 -I -B -S validation_g3/test_review.py "$H" "$L" -v
python3 -I -B -S validation_g3/audit_offline.py "$H" "$L" | cmp - validation_g3/receipt.json
```

前两条 Python 命令都会查登记区未占用，只适用于首次启动前。第三条 audit_offline.py 可复核旧封存版本。工程若按[离线复建](../g3_host/README.md)在空目录生成默认禁用的 M、B，可给最后一条的两个包路径后面追加 `"$M" "$B"`，额外核 8 份投影、双编结果、36 组 BCL 文件及审查输出。轮询数和耗时独立记录，不要求耗时相同。若仅复建合成输入，B 也可取工程包的 evidence/bcl 目录。

```sh
python3 -I -B -S validation_g3/export_batch.py "$B" 8122346219f3d172660a4b13530c7e4f8a735dc19b90c0e09837ed0058bbd39a | shasum -a 256
python3 -I -B -S g3_learning/test_preflight.py --bcl "$B"
```

独立复核收据 SHA-256 为 `00f89e50e48016258595ef08e4506b0a440da22de5228171480eda3ccb54bc39`。主包为 `53a1a6e2110557927b72ff5ad98fa0e0615cba7fcf389b72ab9f37d05e5c9054`。两个新解释器分别执行零步预检与恢复，报告字节均为 `d99c15e929d0930c74dfb600d7698e2914d8c4e2fa8a851a4272e7489caece9f`。

## 核到哪一层

- 两份整包各验 349、17 个成员摘要，7 件工程和 8 件训练源码、父模型、48 项程序依赖与原件相符。空目录重建了两份字节一致的 DDA。托管宿主仅编译，无游戏进程。
- 16 个公开例由第三种实现和 C# 交叉核对。36 组共 152 次决定、24 次采样、51 张排名、47 项闭合。原始 7 流按位置重建票据，四主组另用完整 journal 重过。只在 open 和每张有效旧票首次符合条件的 cue 抽数，即使抽到保持也耗去这次机会。保持不延长到期点。空域有真实排名返回空，无新任务。反馈计数为零，未覆盖真实运动或后继收件。
- 合成主包只取四主组。29 次决定中有 4 项采样，分布为 2、2、0、0。终点人为指定为 600、1200、1800、2400 帧，依次为胜、负、胜、负。两席四局仍固定除以 8，整批零采样拒绝。不得将手制世界、时间或结果重标为原生。
- [calculus.py](calculus.py) 复用已冻结的标量主干和个人观测重建，另以 48 位十进制按组重算概率，用所选项与各替代项的激活差计算 65 项导数。先核独立值，后对照训练端原值。首两局的四种标签组合分别覆盖两次裁剪和两次不裁剪，逐维最大差 6.18e-17，裁后最大差 5.56e-17。保留训练端原向量摘要与独立摘要，禁止用浮点字节相同替代数值比较。测试对裁前、裁后每一维分别注错。
- 旧开发归档仅作读取格式检查。四份生命周期和票据定位分别读到 27、6、21、8 次排名，未产生 G3 样本。封存前排除了测试导入重名、Python 3.9 不支持 zip 的 strict 参数、用 JSON 比较二进制文件等复核器问题。未修改原始证据或冻结模型。

## 将来才允许的交接

以下是接口边界，不含任何批准文件或签发工具。必须另有用户明确启动指令。以下三个阶段的凭据互不替代。所有外部摘要经独立来源核准，登记根由本机账户的主目录解析，设为 `D="$R/g3-first-001"`。登记文件使用单链接常规文件、0600、排序紧凑 UTF-8 JSON 和一个 LF。评审控制登记根，不能防御同一系统账户任意篡改全部程序和登记根。

1. **程序与启动前复核。** [工程接口](../g3_host/README.md)中的 8 键程序复核单置于 `$D/kit-review.json`，其 program 为 [program.json](program.json) 的字节摘要。未来的启动前只读复核命令为 `python3 -I -B -S validation_g3/readiness.py --check-kit "$D/kit-review.json" "$KIT_SHA"`。默认离线 kit 不能转正。届时须使用带外审清单的全新目录重建，独立核草案、工程 inspect 后，再运行 `python3 -I -B -S validation_g3/readiness.py --check-request "$D/kit-review.json" "$KIT_SHA" "$T" "$REQUEST"`。T 为未启动的独立工作区。核请求全清单、实装 PE、读者、四局次序、防重路径、沙箱和资源上限。此时仍不得有本批采集批准或消费记录。
2. **独立采集批准与原包签收。** 后续只按工程说明另行审批一次。启动间隔至少 4 秒，单局 5400 帧、父审 180 秒、总窗 600 秒，保留全程监督、首错停批、清场退出、不补局。仅四局全收并封包后，评审将外部来源记录登记到 `$D/capture-review.json`。其 schema 为 `intent-capture-review/1`，含 batch、run、contract、program、trainer、reader、graphModel、modulesModel、archive、kitReview、request、approval、receipt、verifier。program 与 trainer 分别钉采集、训练两套程序，末六项依次钉已核 ZIP、程序复核单、原请求、采集批准、原收据及 ZIP 中 evidence/verify.py 的原字节 SHA-256。须独立对照未打包前的请求和批准，不能只读包内自报值。
3. **审查与独立更新批准。** 未来运行 `python3 -I -B -S validation_g3/native_review.py "$ZIP" "$D/capture-review.json" "$REG_SHA" "$D/review"`。只在批次、批准、消费和脚本外钉均成立后才允许在全新解包目录运行原只读核验，随后复算角色与时点、双流采纳、首终点、回收和梯度。只允许新建固定的 review 目录，最后输出 review.json。额外的 comparison.json 绑定两种计算的原始摘要。已有目录含中断现场一律拒绝重写。之后按[训练接口](../g3_learning/README.md)以 native.py check 复读，仍无更新权。另行独立批准时只允许该批一次 65 项读出更新，固定 step-0001 目录防重，需独立复载验收。任何故障保留现场，不补签、不换名启动。
