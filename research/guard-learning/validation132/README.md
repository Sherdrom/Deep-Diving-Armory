# 132-V 双槽单次更新

本次只用已签的 p131-27255-pair-01。旧 131 的采集 PASS 和训练 STOP 不变。新授权仅一次，已消耗。更新 ZIP 含四件套。证据 ZIP 含其完整副本、原始输入的外部摘要、两种算法、意图、消费和复载凭据。

## 禁训练复核

核外部 SHA-256，解开证据 ZIP，在 evidence 内运行。依赖同机长期库的原始 130-V 父包、131 采集包与 131 STOP 包。文件名及所有钉值见 request.json。复核不需要真实更新锁或运行目录，不导入写入器，不调用优化或引擎。

```sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
```

该入口核成员哈希，并通过 129 的 source 和 edge 复载新 ZIP。它在独立只读进程重建原始双流、资格、动作、首终点、分母和梯度，再对照预期和落盘四件套。它核对存证的历史防重结果，不重放有副作用的试验。原件只读入口另在 131 采集根运行 sh verify.sh，在 131 失败包根运行 sh verify-stop.sh，分别与 receipt.json、STOP.json 比较。

## 结论与界限

槽 0 为 +1，4830 帧，40 多选、1385 候选，含已消费且终局截尾的 357。槽 1 为 −1，5400 帧，4 多选、136 候选。逐票事件与本人流行号见 optimizer-proof.json 的 terms.choice 和 terms.input，均从 1 起。各自先累加未乘回报的 64 项梯度，每局只乘一次团队符号，最后除以 2。缓存 222、回执 40 不增加抽号。两局均有信号。279 起按 2k+i 取号，36 个偶数 288 到 358 永久退役，下一号 359。预期梯度 SHA 与 131 设计一致。

保留 110 的六列底分、seed 110、动量 0.5 和步长 0.24。64 维权重和速度均变，异进程读取的最大绝对误差分别为 5.83e-16 和 2.45e-15 以内。复载后重入 0 前向、0 消费、0 更新。真实更新一次，训练工作进程约 0.069 秒，独立复载 0.074 秒，防重 0.066 秒，含原流核验的事务约 1.290 秒。以 receipt.json 的 timings 为准。没有新开局、发版或留出结论，也未实测第 13 步对抗。

## 拆分与防重

pair_tx.py 不从 ZIP 或宿主搜索路径加载模块。控制器、写入器和专用子进程共用同一绝对脚本，使用隔离 Python。read_pair.py 在禁止写入和派生的独立进程加载已钉住的历史读者，仅允许从固定 130-V ZIP 解析所需四个模块并核来源，随后恢复搜索路径。recheck.py 复核双槽和承诺、独立预期及复载。故障路径先保留原异常，再尝试写 STOP，第二处错误仅附加记录。一次性父锁仍在 /private/tmp/dda-pair-update- 加父状态完整摘要，禁止清理、替换或绕过。claim.json 是锁内原始承诺。spent.json 只有四件套中的模型和状态均落盘后才写。部分承诺锁止，不回收号码。五个采集锁摘要见 locks.json。

合成首个开发夹具缺独立分母，预期核算拒收。仅补全夹具后通过。最后 11 项含 3/1 不等长、同名 step 与 protocol、无信号跳过、错源、写入和日志双错、错父、重复、部分承诺等。测试锁和检查点均在独立临时目录，测试不触真实锁。在仓库目录可单独运行 python3 -I -B -S tests.py，只测合成。

## 未来接续

评审保全四件套原 ZIP 后，将 pair.json 原样追加到既有 request.pairs，证据目录内 pairs.json 已包含这次追加及原有历史，不含待批准开局。下方仅供另获派题后使用，需先在仓库根指定解包目录 E 和新身份 B、P1、P2。草案不构成授权，输出目录必须为空。

```sh
set -eo pipefail
Z="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
R="$PWD/research/guard-learning/probe129"
T=$(mktemp -d /private/tmp/resume-intake.XXXXXXXX)
python3 -I -B - "$E/pairs.json" "$B" "$P1" "$P2" > "$T/request.json" <<'PY'
import json, sys
path, batch, first, second = sys.argv[1:]
with open(path) as f:
    x = dict(scope='native', batch=batch, episodes=[first,second], pairs=json.load(f))
print(json.dumps(x, sort_keys=True, separators=(',',':')))
PY
python3 -I -B "$R/resume.py" draft "$Z" "$T/request.json" "$T/review.json"
```

对后续**另行获批**的同契约双槽原件，用新目录及外部审核的规范 request.json。替换 scope、capture、grant、expected。previousStop 只用于核绑定过的失败前身，无此情况应省略。父 ZIP 的 root 是四件套的共同目录名。先用独立 tests.py 在新目录生成 fixtures.json，代码放 code/。pair_tx.py 的 seal 接受外部请求摘要，run 接受封印摘要，repeat 只读既有完整承诺。新授权须从评审取得，校验摘要本身不产生权限。全批无多选仅可 SKIP，不得把游标前移当作可追加的优化边。不得在这份证据包上使用写入入口。
