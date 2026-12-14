# 128-E　同一真实父版的原生双槽采集

仅限已批准的开发批 p128-27255-pair-01。P1-L 为槽 0，P2-L 为槽 1，均按第 11 步的同一只读权重采样。一次批锁先于进程派发，局锁先于准备。每份一局。至少错峰 4 秒，新派发复查 P1 存活与同批归属。沿用 127 原始保护、门控、单命、107 首终点、退出握手、wait4 和删树复核。任何异常锁止全批，不补局或重派。每份冷启 177 秒、监护 565 秒、总计 600 秒，全批 900 秒，其他更紧限制不变。预检最多 96 组、20 个无引擎受测进程。无真实训练、优化器运行、训练授权或真实抽号写回。

## 供独立审核和训练读者使用

在同一 HOME 解包的 evidence 根下先核 ZIP 外部 SHA-256，再只读执行。

    set -o pipefail
    sh verify.sh | cmp - receipt.json

验收脚本只调用启用审计钩子的读者及校验工具。可单独运行 python3 -I -B source/check128.py native P1 或将末项换为 P2，对照 native 相应子目录的 receipt.json。source/offline.py 是独立无引擎压力回归，使用合成时间和临时目录。若停批，仅按交付报告进行拒收复核。

- native/bindings.json 按槽绑定计划、冻结、父状态、谱系、两个完整来源及共同批收据。native/signed.json 绑定独立复读和整批签收时刻。chain/ 保留根、三条来源与更新边、六份原收据、父模型和完整状态。先比对外部核准的包、父状态、计划、冻结和签收摘要。不能只信文件内的布尔字段。
- 两个子目录内的 episode.json 是 ordered-six-striped/1。每条 requests[k] 有 ticket、本人六列 rows、合法目标 legal、mask、index、draw、counter、probability、consumed、issued、执行及回执。座位为 h0 或 h1。两席共用槽内 k，0 起。先由 life_request 核准存活，reservation 以同步刷盘完成后才进 119 DecisionPort，不跨席、跨槽或从训练结局取输入。空集、强制和未实发的选择各占一号。缓存、重复回调和本人收件不耗号。有效决定只作旧口径诊断。
- lines 中 reservation、proposal、choice 是 events.jsonl 全局一基行号，input、rank、returned 是 runtime.jsonl 一基行号。执行 open、callbacks、close、received 及 source 指向 runtime。动作后继、verdict 和死亡线索内的局部事件行号需加 eventOffset。terminalLine 已加偏移。round1.json 保留完整独立解码和时钟，events.jsonl 与 runtime.jsonl 为原始流。事件和旧履历仅供重判。
- 对每个新请求验证 counter 等于 229+2k+slot。样本种子 110。retirement.next 为两局完整后候选边界，等于 229+2max(n0,n1)。skipped 永久退役。committed=false 表示工程没有写回。仅在后续审核和授权后，以局末唯一 reward 乘该局所有已消费的多选对数概率梯度之和，两局之和除以二，零决定仍占分母。整批无多选不走动量步。不能按席复制奖励或把另一槽的跳号填入本局。

## 运行边界

assemble.py 仅为本批构建。私有根的 old/evidence、from119 和 parent 放各自核过的历史原件。prepare 组装 127 监护和 119 的策略源，offline 检查独立生成 offline.json，build 离线编译。dry 走同一决策、双进程、门控、导出和签收路径，native 须在全部预检通过后持新批锁执行一次。根和两局的锁不得清除再启动。将来另获授权后，须独立固定新批、两局、父链、游标及计划，再以相同模板组装。已有三条单局边的验证器不能自行批准一条双局更新边。本轮保留两份来源供后续独立审核，不自动接续或放行。
