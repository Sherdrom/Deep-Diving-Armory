# 134-V · 一次双槽采集与条件更新

本入口复用原 129 的四个核心文件、131 的离线审计器和 132-V 的事务。批参数集中在 window.json。外部评审须独立固定文件摘要、两槽和两种权限。每代使用新目录。已消费的窗口不可再次运行。无采集和条件更新双授权时仅可执行下节复核。

## 禁启动、禁训练复核

把三个原名 ZIP 与 finished.json 放在同一私有目录。核对外部提供的四项 SHA-256。将下列参数指向目录内的完成收据及其外部摘要，运行本目录的 review.py。依赖仅需长期库中由完成收据 fixedInputs 绑定的三份既有归档。核验进程解包至新临时目录，检查内外摘要、所有成员、原始两流、终点、双签、预期梯度、更新结果、四件套和证明。结束即清除本次解包。不会调用采集或更新入口。

    python3 -I -B -S review.py "$OUTPUT/finished.json" "$SHA256"

原生采集目录、更新四件套及外层证明分别打包。证明里的 pairs.json 含全部已审父边及本次待评审边，只作下一次 request.pairs 的候选。另需新批和新局键、独立审核及授权。无信号仅交游标与 SKIP 证据，不创建追加边。

## 仅已授权的新批次

    set -eu
    OUT=$(mktemp -d /private/tmp/batchNNN.XXXXXXXX)
    W=$(mktemp -d /private/tmp/dda-probe129.XXXXXXXX)
    sh batch.sh test "$OUT" "$W" "$WINDOW"
    sh batch.sh prepare "$OUT" "$W" "$WINDOW"
    sh batch.sh native-window "$OUT" "$W" "$WINDOW"
    sh batch.sh finish "$OUT" "$W" "$WINDOW"

仅 native-window 使用私有编译与受限原生监护。保持每槽一进程一局、错峰四秒、资源门和隔离。任何首错停止，严禁补跑、改用新锁或复用开局。test 使用独立合成锁、历史只读对照，以及包含本目录全部源码的整树制包与异进程解包。所有代码、材料和内嵌包保留相同隐私规则。验证通过的准备和清场证据包含在两个 evidence 根中。采集锁与父状态更新锁永久保留。

计时从 inspect 到独立解包核验，夹具另列。避免以单批吞吐估计长期速率。静态归档依赖和固定源文件可考虑只读缓存并逐次核哈希。生产监护、私有副本、双槽签收、独立核验及独占锁均不可复用。
