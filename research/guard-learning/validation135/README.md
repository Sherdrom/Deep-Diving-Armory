# 135-V · 连续执行一批

只读长期库中的 134 证明与已批准的当批参数。run.py 校验 134 的源码、证明包和 gate，在独占目录暂存同字节文件，仅替换 window.json。编译和原生运行仍走原 129。训练和解包仍走原 132 和 134。退出清除暂存入口。不得重新执行已消费窗口。

仅在评审同时另行核准新批采集和条件更新后，传入库外全新私有 OUT、W 与单独核定的参数 SHA。先运行 test，再用一次正式审批运行 run。后者顺序执行 prepare、native-window、finish，首错停止。原生边界、监护、资源门、双签、六锁和重入检查均保留。两条命令中间的间隔包含工具往返及审批，不计作引擎开销。

    python3 -I -B -S run.py test "$OUT" "$W" "$WINDOW"
    python3 -I -B -S run.py run "$OUT" "$W" "$WINDOW"

禁启动复核从仓库根执行，只需要三个同目录 ZIP、完成收据和其 fixedInputs 所列的长期库原件。clock.json 单列测试、授权外侧间隔、交接与处理耗时，原始分项见证明包内 metrics.json。

    python3 -I -B -S research/guard-learning/validation134/review.py "$OUT/finished.json" "$FINISHED_SHA256"

班次耗时从 inspect 至独立解包通过，另报至双签和纯采集。重用的是已审源码，未重用进程、样本、锁或批准。单批时长不能保证持续产能。
