# 133-V 单批接续

只编排冻结的 129 采集、132-V 事务及原读者。同一条已获批 review 和单独的更新授权只运行一次。四步依次在仓库的本目录进行，参数 OUT 和 W 均为新建的库外私有目录，WINDOW 是评审给定范围固化后的 window.json 文件 SHA-256。test 不启动引擎。native-window 是唯一重载阶段，只能在已有外部批准的本机环境执行。无授权不得运行。任何一步失败即停，禁止重试。

```sh
set -eu
OUT=$(mktemp -d /private/tmp/batchNNN.XXXXXXXX)
W=$(mktemp -d /private/tmp/dda-probe129.XXXXXXXX)
sh batch.sh test "$OUT" "$W" "$WINDOW"
sh batch.sh prepare "$OUT" "$W" "$WINDOW"
sh batch.sh native-window "$OUT" "$W" "$WINDOW"
sh batch.sh finish "$OUT" "$W" "$WINDOW"
```

新批只替换经批准的参数文件和外部摘要，父链从审核清单取得。准备期核历史原包及 132-V 生产文件字节，使用隔离合成锁做非对称批次、跳步、异常和防重回归。原签收对照只查读者和封包接口。真实采集按 129 的锁、资源门、4 秒错峰、两私有进程和无网无派生边界执行，打开 native 前不得重用 W。读者从新原件分别重建首终点、个人域和消费，整批签收后冻结采集 ZIP。只有封存成功且子进程预判与两份原始签收相符才调用原更新入口。整批无多选时留计数、跳过动量及更新，不生成可追加边。

## 禁启动、禁训练复核

先在外部核三份 ZIP 的摘要。采集包和证据包分目录解压，根均为 evidence。先到采集根执行第一条，再到证据根执行第二条。长期库须有 130-V、131 采集、当前父版及本轮采集 ZIP。未转存时可将这四个原 ZIP 按原文件名置入独立目录下的 Library/Application Support/Deep-Diving-Armory/ResearchArchives，将该独立目录作 verify_bundle.sh 的唯一参数。这个只读子进程视图不适用于真实采集。

```sh
sh verify.sh | cmp - receipt.json
sh verify_bundle.sh
```

训练证据中的 hop.json 只验证当前追加边，pairs.json 是原链加本次独立采集与四件套，不能用作批准。仅在另获新批键、两局键时，使用 pairs.json 为 request.pairs，scope 设为 native，补入 batch 和 episodes 两字段。按原 129 文档执行 draft，交独立评审。

```sh
python3 -I -B "$R/resume.py" draft "$Z" request.json review.json
```

metrics.json 按首份 inspect 至检查子版计时，外层 finished.json 另记至证据 ZIP 复核结束。采集时钟、独立审计、事务与封包分别列示。单批不能证明持续产能。建议在后续获准窗口再观察至少两批连续同配置的成功和失败耗时，形成三批初步基线，再跨不同负载和开局检验稳态。此处未授权后续采集。
