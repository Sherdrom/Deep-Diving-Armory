# 双角色网络的模块与检查点

在 `research/guard-learning/duties` 运行，Python 3 标准库。入口是 `harness.crew_modules`、`harness.crew_train` 和独立扩展示例 `harness.crew_example`。全部离线，不读取任何任务样本。R86 只提供已验收的模型工程，原历史预测未过。R87 标签为手写接口夹具，不代表游戏反馈。

## 最小示例

从同机 R86 归档取得原模型。示例单独演示 API，使用临时目录，不修改任何旧检查点。R87 已有存证时直接使用下文的只读检查，无需再次训练。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from harness import crew_modules as cm, crew_example as ex, module_study as source
from harness.crew_train import update

v1 = source.source(fixture=False)
base = cm.Model.import_v1(v1)
catalog = cm.Registry().add("stay_fraction", "feature").add("next_change", "binary")
model = base.adapt(catalog)
print(model.status("head.next_change"))  # 已存在，未启用，未选择训练

# 新输入用自己的连续未换舱间隔数除以 5，最多 1。每局首点为零。
# 初始输入投影与新头全零。示例先让投影获得非零梯度，再单训新头。
model.enable(ex.FEATURE).enable(ex.HEAD)
model.select("head.value", [ex.FEATURE])
update(model, ex.batch("head.value"))
model.select(ex.HEAD, [ex.HEAD])
update(model, ex.batch(ex.HEAD))
model = model.widen(96)
with TemporaryDirectory() as folder:
    path = Path(folder) / "example.json"
    trusted = model.save(path)
    restored = cm.Model.load(path, trusted, ex.plugins(reverse=True))

session = cm.Session(restored)
session.start()  # 每局一次。两角色以各自的个人帧交错调用。
for frame in ex.frames(0, 1, 0, (0, 1, 0, 0, 1)):
    raw = session.observe(0, frame, ex.options(2))
print(session.output(raw, "next_change", None), raw["candidate"])
restored.select().enable(ex.HEAD, False).enable(ex.FEATURE, False)
without_plugins = restored.adapt(cm.Registry())
```

第一个参数为命名损失来源，第二个是明确要更新的模块集合。`select()` 清空训练选择，已有动量保留。调用 `enable(name, False)` 只改变推理开关，不删除权重，也不撤销已显式选择的训练。`adapt` 和 `widen` 返回独立副本，`enable` 与 `select` 修改当前模型。结构增删清空训练选择。会话持有创建时的快照，训练或切换配置之后须新建会话。卸载删除对应权重及动量，需要恢复时从保留的旧检查点回读。

## 接口契约

* 输入按名提供 role、own_bit、executed_duty、changed_room 四个 0/1 值。顺序无关，身份仍绑定个人槽位。首点 changed_room 必须为 0，角色、目视位和已执行分工在局内固定。职责选择前只用 `Session.duty(本人两位旧表, 角色, 本人目视位)`，不提供执行后的分工。训练关闭或缺扩展时不改变旧职责。
* 核心输入注册名以 feature. 开头。原始位没有独立可训练参数，四位对应的旧列属于 encoder1。停用原始位会把网络输入置 0，调用方仍须提供有效原始身份。旧第 5 至 24 列始终屏蔽。新特征组通过 `registry.add("name", "feature", width=2, version=1)` 注册，在帧中传 `{"name": [x, y]}`。只能使用当时可得的特征。其矩阵单独归属 feature.name，拼在旧 24 列之后、偏置之前。缺失时全零，未知字段或错宽报错。卸载后调用方须停止发送对应字段。
* 可扩展二元头通过 `registry.add("flag", "binary", version=1)` 注册，接 16 维读出，使用 sigmoid 和二元交叉熵。初始关闭。原 head.value 也是此类型。名字不含前缀传给 `Session.output`，关闭或卸载时返回调用方的 fallback。原始数值供检查使用。不要直接按未启用的原始数值作决定。分工回落路径独立于网络输出。
* 原 head.correction 为单个实数，head.coordination 为四个实数，训练时 target 分别为长度 1 和 4 的向量。head.candidate 对每个候选共享 16+6→16→1，输入为六维向量与布尔合法位，非法项原位返回 None。训练时每条样本另传一个合法 option 和标量 target。三者用半平方和，未在正式实验中启用或训练。
* 训练样本为 `dict(frames=[...], target=...)`，每条序列单独清零、末点计算损失，整批等权。可选单个目标头、任意已注册输入投影及 encoder1、encoder2、gru、readout 的组合。禁止选非目标头。可只训练中间模块并经冻结的目标头反传。只有选择集合内的参数建梯度和推进各自的 Adam 时钟。冻结头在共享输入改变后可能变分，冻结权重不保证冻结输出。
* 注册表在加载前由调用方独立声明。名字在各命名空间内唯一，按名字排序，注册顺序不影响存储布局。只支持有界定宽数值输入和二元扩展头。改变语义须换版本，旧声明与新版本不自动转换。64→96 为唯一加宽路径，新行确定性初始化，原第二层在偏置前插入 32 个零，已有动量同位补零。未支持其他结构转换。
* 旧模型按批准的完整摘要导入，旧文件没有 Adam 状态，新格式按需从零建槽，不能声称从第 86 轮的旧动量续训。文件以独占创建方式保存。可信摘要应另存于上一级受核清单。不能以重新散列未知文件替代身份检查。旧版回退用原封存包和原接口；卸载扩展不会撤销其他共享层或头的训练。

## 命令

运行合成全链路回归可用 `python3 -B tests/test_crew_modules.py -v`，不读取真实父档。解包后从 duties 执行 `bash "$PACK/verify.sh"`，PACK 是复核包解压目录。只读查模型可用 `python3 -B -m harness.crew_example "$PACK/models/continuous.json" "$PIN" --plugins`，PIN 取自已核 `models/index.json` 的 continuous 项。查 imported 或 removed 时用对应摘要并去掉 --plugins。命令不触发拟合、开局或写回。
