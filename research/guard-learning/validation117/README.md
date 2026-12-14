# 117-V　共同抽数对照

本工具只读两套冻结模型和一份明确指定的原始流。只输出行为对照。无采集、环境、优化器或权限入口。独立复核需本机长期库中的 110、115-E、116-V 三个原包，整包及模型、状态、来源收据摘要已锁。113 的同号合成版本不在允许集合内。

## 已封版本

在本轮包内层根执行 `sh verify.sh | cmp - receipt.json`。它重读原始票据、按不同的端点分段法复算并核收据。主结果在 primary.json，计划在 plan.json，程序与计划摘要见 design.json。tests.json 包含 20 个纯夹具判定。checks.py 只作开发自检，batch.py 为本次封存的批次来源。封存后不要再执行主批。

## 未来流的只读入口

由评审另行固定外部清单字节及 SHA-256，保留 plan.json 的完整字段。调用者显式给出证据包路径和评审摘要。不要从未审输入自签摘要。以下命令只向标准输出写 JSON。

```sh
python3 -I -B code/shadow.py --plan "$REVIEW_PLAN" --pin "$REVIEW_PLAN_SHA256" --archive "$REVIEWED_ZIP"
```

- archive 是指定 ZIP 的 SHA-256，root 为内层根名，journal 为局目录名。files 固定 events、runtime、route_inputs、ranks 四个 JSONL 成员的原始字节摘要。根下须有本次实际行为版的 policy.json 和 state.json。清单同时绑定 entry 启动镜像摘要、episode、opening、geometry、behavior、model、state、seed 和 start。工具不遍历工作区或执行流中代码。
- behavior 可为 8 或 9，须匹配冻结字节。seed 固定 110。使用真实第九步的下一局应固定 start=204，按实载 binding 和 done.cursor 核首尾。起始号是外部清单和事件共同声明的抽数起点，不另造模型状态。无固定请求数。新请求包括空集、单项，逐请求递增。缓存恢复只推进执行序号。
- 支持本版双席事件格式，包括 boot、binding、load、stage、life_start、life_request→neural→choice、done 与对应个人流、原 N 排名和消费票据。旧 Session111 只交付无填充合法列表，掩码为全真，核 maskHash。若新版本提供明确的逐项 mask，则需在 route_inputs 和旁表中相同并匹配 maskHash。缺原排名、缺结束游标、字段或时钟不兼容即拒收。原 N 取原始 scores 最大同分首项，并与 original 和 nIndex 核回，区别于线性 legacy。真实新流及其引擎版本尚未验过，调用者仍需独立核来源和采集资格。
- 无需终局、死活、胜负、回报或更新授权。时间、身份与绑定只用于核对。评分只看有序六列与合法掩码。仅核请求消费与顺序，不做整局裁判、回执送达验收或原生身份授信。

## 统计定义

所有多选等权，另列双席。没有多选时比率为 null。使用原 C# 的双精度累加、严格小于、末合法项兜底。共同抽数改选率为 1 减每个相同下标的两段逆 CDF 区间交长之和，按实际二进制边界用有理数精确积分。独立复核分割两列所有端点后在每段取中点，另以 46 位十进制核分布。计算不换序、不蒙特卡洛。

TV 为半个 L1 距离，是最优耦合的最小不一致率。另抽两次独立均匀数时，跨版改选概率为 1−Σpᵢqᵢ，同版为 1−Σpᵢ²。都与模型共用一次抽数的主量分列。entropyGap 为 ln K−H，单位 nat。excess 为最高概率减 1/K。greedyN 和 drawN 记次数，massN 为原 N 所指项平均概率。

first 记录两席共用全局时钟下的首次分歧。shared 是此前相同选择数，conditional 是其后只在行为版输入上比较的请求数，同帧也按调用先后保守划分。实际旧抽数改选数是同输入反事实计算，不是另一版真实走出的后续。该局已用于第九步学习，不可推断未见胜率、晋级或实服效果。
