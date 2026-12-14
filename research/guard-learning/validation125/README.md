# 125-V　双局共父的抽号与整局梯度对照

仅作工程验算。文件中的局键、整数目标、六列、动作时刻、发出标记和终点均为手写合成。唯一真实数值输入为已冻结的第 11 步前向模型与计数起点。四批均使用同一父摘要，批间仅推进合成账本。没有真实预约、授权、优化、权重导出或引擎运行。

## 读取

在解包根运行以下命令。默认查找长期库的 native-positive-120V-YpbbsEEG.zip，也可以把该包所在目录作为 independent.py 的唯一参数。该入口只读固定文件，阻止写入、进程调用和联网，标准输出为规范 JSON 收据。

    set -o pipefail
    python3 -I -B code/independent.py | cmp - receipt.json

inputs.json 是完整输入，vectors.json 是期望值，tests.json 是小例拒因。design.json 锁源文件、父链、输入、预算、预期计数与阈值，design.sha256 绑定原字节。分发时另核外部提供的压缩包 SHA-256。run.py 的 seal 与 once 仅供了解生成过程，不属于只读复核。一次性标记阻止包内原地重做。

## 接口

- 按 trials 数组顺序读取。每个 header 由 namespace、parent（state 和 model 的 SHA-256）、batch、start 和两个预登记 jobs 构成。jobs[0]、jobs[1] 直接确定槽号，不能按键名或到达顺序排序。streams[i] 是局内有序事件。各批 orders 中的每个数字表示从该槽取下一条事件，两个排列反转完局顺序。不得预读未来请求数量或另一局终点决定本次抽号。
- new 的 k 从 0 起，跨双席局内共用。同帧沿列表顺序。call 按席从 1 计每次新请求，seq 从 1 计非空选择和缓存恢复，空集不推进 seq。消耗后的 counter 为 start+2k+i。唯一抽数为 ASCII 字符串 sample/110/十进制抽号 的 SHA-256 前 52 位整数加 0.5 后除以 2^52。namespace 仅用于绑定与隔离，不加到抽数哈希。抽号与下一边界均须是 [0,2^63) 内的整数，预判完整一对的末端，溢出前锁止。布尔不是整数。
- 每条新票据为 [header,slot,fields] 的 SHA-256，fields 取 new 除 issued、consumed、ticket 之外的所有字段。按 Python json.dumps(sort_keys=True,separators=(',',':'),allow_nan=False) 加一个 LF 编码。冻结输入另锁整局及批次摘要，票据只用于验绑定，不能证明真实身份。模型只读 rows 与 mask，六列次序见 inputs.columns。合法 ID 仅映射目标，K≤64。空集下标 −1、目标 0、概率 0、issued 为 null。单合法项概率 1。未实发的多选仍计一次。cache 和 delivery 用同席原票据及 sourceSeq 关联，均无新抽号。每局唯一 end 的 reward 为 ±1，空局也须有终点。
- batches[j].episodes[i].samples[k] 与输入的第 k 个 new 对照。保留原序概率、精确抽数、从 0 计的下标与目标。links 给出关系，terminal 给出单次奖，signed 是乘奖后的 64 维和。隐藏单元依次各 6 个权重和 1 个偏置，最后 8 个读出。仅多选贡献 ln π 梯度，两局的 signed 相加除以 2。无有效项显式 SKIP，零决定不删除分母。没有后代或动量。
- 两局完整后 next=start+2×max(n0,n1)。used 和 skipped 互斥并覆盖 [start,next)，后批两类号均不得使用。双零时 next 原样，仍须消耗这个批次身份。完整重入只返回缓存的原值，不重做前向或累计。中断时 pending 保存已消费号和两局身份并锁死该合成账本，未定义恢复或归还。这里的锁止限同一验证账本，不提供真实多进程持久化或崩溃恢复。
- 两个读取顺序的规范输出须字节一致。异进程使用十进制 60 位、独立二进制摘要取位、减质量逆 CDF 和按动作差分解的解析雅可比。所有离散量和抽数精确比对，概率、分局和整批梯度逐项绝对误差 ≤2e−12。任何差异停批。runs 记录实际到号、完局次序、结果摘要和重入开销。

## 与旧读取器的边界

依据 120-V 固定依赖 119-E 内 policy110/head.py 第 55–57、86–139 行与 policy113/whole.py 第 31–32、64、85–134、162–188 行，以及 policy113/admission.py 第 174–192 行。旧版单局用 start+len(samples)，下一局串接前局 next，并核连续批次。两个独立副本各自从 229 起只需各一次请求就重号，见 vectors.collision。新格式有槽号步距、跳号、批次身份和不同票据结构，不能直接交给串行读取器，也不能补假请求、把缺局当零局或回退游标来凑连续。互不重号只证明编号分配，不能证明随机值一定不同、引擎同流、轨迹独立、多进程吞吐或真实训练安全。
