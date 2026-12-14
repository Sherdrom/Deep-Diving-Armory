# 第 113 轮 · 变长整局更新

**PASS_SYNTHETIC_ONLY**。一次 CPU 合成更新、一次相同输入复核和一次无信号分支。新模型仅供隔离工程验算。原生授权表为空，原生启动和实局训练均为 0。112 仍为 PARTIAL，111 仍为 STOP。个人死亡适配的边界见同级 probe113 说明。

## 禁启动复核

解压库外包 `policy113-synthetic-20261214-gGK2vhJt.zip` 后进入内层根。以下命令不调用优化器、C#、引擎或网络。第一条脚本检查分发清单，重算收据，对比已落盘的独立分量、动量分解、两份输出、断点、跳步和 C# 回执，并读取个人死亡夹具。原数值比对器可单独使用。

```sh
set -eo pipefail
sh verify.sh | cmp - receipt.json
python3 -I -B oracle/inspect112.py --candidate "$PWD/candidate.json"
shasum -a 256 freeze.json receipt.json primary/model.json primary/state.json
```

- 冻结 `b9a439cfc96b02f3d4e89fe1363d82502cfbb167edd779029b9dd4c2fb91844d`
- 收据 `b877b2a94185f343efb4b2f99b56f5f15fc0c07f7b2d413cc89df1326744ae91`
- 112-V 同构候选 `8ab8783e857bd88e8f66a79f09234138a2712a69221f5818d6d6cbdaa1728fa6`
- 第 9 步模型 `a578ed5d5fcee05285f698c74e6321e98572834bf18565162191010fb8b56349`
- 第 9 步状态 `c65b5abff5bb2a4407d0953804be1292bed5006fd18100fbe39633a6bbb31aaf`

## 入口和授权

在本目录导入 `whole`。调用 `whole.update(cp, whole.Anchor(state_sha, model_sha, cursor), batch, source=source, expected=manifest_sha)`。返回 state、terms、perEpisode 和 full，`whole.export(result, new_directory)` 独占写新目录，额外导出可由 110 Residual 读取的 model.json。所有样本和结算先核完，再求梯度。模型和动量遵循 110，初值可用 `whole.h.start()`，后续按调用方指定摘要和游标验证。空信号保留模型、动量和步数，在新状态记录下一游标和 previous。第 0 步若仅推进时钟，用 Anchor.restore 复载，旧 110 对第 0 步仅接受原始零游标。使用方必须持久化返回的状态和使用过的批号，防止主动回滚旧文件产生重复更新。

命令接口如下，参数须由可信调度方提供。此处仅列接口，本轮更新额度已用完。不要再次运行 execute.py 或将合成模型传入原生局。

```sh
python3 -I -B whole.py STATE.json PLAN.json NEW_DIR \
  --source native --state-sha STATE_SHA --model-sha MODEL_SHA \
  --cursor NEXT --plan-sha PLAN_SHA
```

- `native` 要求外部预先登记完整批计划的 SHA-256，调用方给出的自哈希不足以授权。受评审控制的 `admission.AUTHORIZED` 本版为空。后续批准版本才可登记精确计划。计划为 `native-grant/1`，字段为 schema、state、policy、start、按顺序的 entries。每项有 folder、journal、episode，以及 plan、source、freeze、record、receipt、verdict 六个摘要。前五个分别绑定 jobs.json、source.json、freeze.json、episode.json、receipt.json 的原字节，末项绑定独立裁判确认的规范化 verdict。规范 JSON 为 UTF-8、键排序、紧凑分隔符、禁止重复键与非有限数、末尾换行。批计划应在外部先锁定局号和来源，再由评审核齐独立收据和终局后授权。原生记录还需 PASS、双授权标志、完整终局和同源明细。没有自助授权或改标路径。当前尚无通过这一授权链的真实样本。
- `synthetic` 只接受冻结的 112-V 输入或指定尾段测试上下文，不能切进原生分支。原 112 的 testflow、testzero 只走 `admission.fixture` 各一次，分别得到 10/0 请求、各一次结算，均无参数更新。v1 核原始顺序、选择、实发、回调、闭合、个人送达、时点和终局。v2 在同一入口复用行为校验，通过 `probe113/life.py` 区分个人死亡与整局终点。未对实局执行 v2 训练。
- 双席全局按真实新请求递增，空集和强制项占号、梯度为零。缓存执行占本席执行序号，送达与缓存不重复抽数。每个已消费的多选保留，包括未实发的 166、169、172。每局只对所有 log 概率梯度之和乘一次团队回报，按局平均，包括零请求局。没有调用旧版限制六步的 update。旧版 head 的 forward、pick、log_gradient、校验、初始化和优化器参数直接复用。

## 数值与额度

| 局 | 抽数 | 多选 | 强制 | 空 | 团队反馈 |
|---|---:|---:|---:|---:|---:|
| long | 12 | 9 | 2 | 1 | +1 |
| short | 3 | 2 | 0 | 1 | −1 |
| forced | 4 | 0 | 3 | 1 | +1 |
| quiet | 0 | 0 | 0 | 0 | −1 |

- 110 原包 finish.final 第 8 步，state-8 为 `46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9`，model-8 为 `845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6`。112-V input 为 `ad9a80a5063fa102c4b4b21b7b73893a5f59014ccbb6256e21cc29e76bbf42fe`。训练进程的读权限限定在四个输入与原线性策略，复核另读已落盘主结果。独立答案在执行目录外，两个计算进程均退出后才将对照副本加入分发包。
- 4 局分母，19 个抽号 160–178，下一号 179。原比对器通过，逐请求 64 维分量误差 0，对独立批梯度最大绝对误差 4.86e−17。contributions.json 分列旧动量贡献 0.24×0.5×v 和本批贡献 0.24×g，L2 分别为 0.0827347572、0.0361426668。64 维均超过仅动量变化的 2e−12 比对阈值，实际增量误差至多 1.12e−16。基础线性项冻结，模型和状态父链均核对，复核输出逐字节相同。
- 独立 fork.json 从游标 175 起，摘要 `3d73f9a80a5b340c75ad89b6b9122948a94e02affbdfa206e87f48509157c6e9`。尾两局走相同入口得 SKIP_NO_SIGNAL，游标 179，step 8、模型和全部动量不变。skip/state.json 为 `f83f68db502700041fbc3edf8519a62805f7f2bdee0676094d322b7d25784589`。复载后再次提交旧尾段在批起点处被拒。
- 新进程按外部摘要复载第 9 步，用原 C# DecisionPort 一次验证 10 个公开矩阵。选项全部一致，分数误差 0，概率误差至多 1.12e−16。训练游标不受验算抽号影响。
- 32 个纯负例均被拒，无错例候选。测试进程按两次 C# 离线编译、一次准入自测、主核与复核各一、一次独立数值分解、一次复载和一个真实 C# 调用进程计 8。存证验签和文件操作不计小进程。独立死亡适配预算另列。

## 文件

本目录 8 件。whole.py 为接口和更新，admission.py 为准入与整局解码，checks.py 为负例和格式演练，execute.py 为隔离验算，reload.py 为跨进程核对，verify.py 为只读核验，CONTRACT.md 为冻结规则，README.md 为交付说明。模型与证据只在库外。
