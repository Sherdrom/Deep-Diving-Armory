# DDA 玩家在交战中能获得什么信息

研究对象是有意识、正在操纵角色的玩家，主要场景是舱内和据点的人形敌人交战。DDA 基线为 `4530f859`，游戏机制按本机 `~/Projects/Barotrauma` 的 `master@7a1781da4` 核对，原版装备数值取本机游戏安装目录的 `Content/`。DDA 装备按内容包清单核对。下文是源码与配置研究，距离表示配置覆盖上限，实际辨认距离、混音和不同设备下的画面仍待游戏内测量。[DDA 内容清单](../filelist.xml)

## 裸眼、照明和身份

| 玩家能察觉什么 | 装备或环境如何改变它 |
| --- | --- |
| 屏幕内的舱室、开口、人物轮廓、举枪与移动方向 | 原版根据观察点、遮挡几何和视线设置合成画面，照明影响暗处的细节。DDA 普通持枪时，要按住瞄准且能瞄准才进入专用视野。镜头往远端偏移时，前向扇区的配置角从 160° 收到 30°，同时保留头部附近的小视区。这个角度描述遮罩几何，直接拿它作身体朝向的硬盲区会漏掉近身线索。[DDA 视野绘制](../.AssemblyCSharpSource/DDACsSource/ClientProject/ClientSource/DeepVisionPatch/Plugin.cs#L168) · [原版视线几何][sight] |
| 远处的门、角色和动静 | 光学瞄具与 1–8 倍望远镜通过镜头偏移延伸观察方向；暗处、遮挡和窄视野仍会影响辨认。倍率标签、镜头偏移、实际可辨认距离是三个量。[瞄具实现](../Lua/Scripts/BenzeneTechnology/zoom.lua#L22) · [望远镜](../jobgear/tac.xml#L69) |
| 暗处的物体和人物 | 聚光、泛光枪灯分别提供方向光和范围光，代表配置范围为 1500、1200 游戏单位。GPNVG-18 开启后在本机受控角色头部挂接专用光源，并绘制夜视画面。夜视光源参数 5000，实际观察仍经过游戏画面合成。枪灯照亮的门框、露出的激光或枪口闪光也可能先暴露射手活动。[枪灯](../weapon/sight/accessory.xml#L185) · [夜视](../.AssemblyCSharpSource/DDACsSource/ClientProject/ClientSource/DeepVisionPatch/NightVisionPatch.cs#L39) · [激光绘制](../.AssemblyCSharpSource/DDACsSource/ClientProject/ClientSource/DeepLaser/Plugin.cs#L444) |
| 面前与周边有多少画面 | 阿尔金面罩的视野标签是 45°，MASKA 是 30°。放下面罩和持遮挡盾都可触发视野收窄；单手盾、重型双手盾为 45°。打开面罩后仍需考虑手里的盾和武器瞄准。普通潜水服还给穿戴者设置 `ObstructVisionAmount=0.5` 和 `LowPassMultiplier=0.2`，同时影响视听。[阿尔金与 MASKA](../jobgear/helmet.xml#L1766) · [单手盾](../jobgear/single_handed_shield.xml#L3) · [原版潜水服][diving] |
| 看到一个人，进一步辨认他是谁、伤得怎样 | 角色名称和受伤血条有各自的 HUD 条件。允许伪装时，DDA 面巾、GP-5 等设置 `HideFace`，显示名取装备的身份卡或匿名名。本机客户端和服务端配置文件均为 `Transparent` 视线、`ShowAll` 敌方血条；血条绘制仍检查角色可见状态和受伤条件。给精英设计身份识别时，应保留“看见人，但暂时认不出”的状态。[面罩](../jobgear/mask.xml#L23) · [显示名][names] · [角色 HUD][hud] |

## 声音能透露多少

普通定向音效先按监听点与声源的距离裁剪，再决定是否使用闷音。头部浸水、使高频增益降到阈值以下的装备、舱内外分隔和舱室连接都可能使声音变闷；一扇关闭的门可能有另一条敞开的传播路径。玩家通常能利用音色、左右方向、强弱和连续节奏判断发生了什么。用于播放的精确世界坐标、声源角色 ID、阵营以及当前去向，均超出声音本身能确认的信息。[距离与闷音][audio] · [舱室路径][hull]

最新版的声音监听点优先取受控角色的 `ViewTarget`，平时回落到角色本身。闷音判定仍使用受控角色的入水和舱室状态。持镜远望时，应区分镜头偏移与真正切换观察实体；操作远程设备时，还应分别核对听距和闷音。[监听点][listener] · [闷音判定][audio]

| 人类脚步拾音装备 | 他人音量倍率 | 他人范围倍率 | 自己听到的自身音量倍率 | 隔门解除闷音的半径，占扩展后范围 |
| --- | ---: | ---: | ---: | ---: |
| 无专用装备 | 1 | 1 | 1 | 沿用原版 |
| GSSH-01 | 3 | 3.5 | 2 | 20% |
| M32 | 2 | 3 | 1 | 40% |
| Walker | 2 | 3 | 0.5 | 50% |
| GHOST 头盔的两个指定物品 ID | 2.2 | 3.2 | 1 | 40% |

同一个基础范围为 500 单位的金属脚步样本，对应裸耳 5 米、GSSH-01 17.5 米、M32 和 Walker 15 米、GHOST 16 米。隔门解除闷音的配置半径分别为 GSSH-01 3.5 米、M32 6 米、Walker 7.5 米、GHOST 6.4 米。超过清晰半径后仍可能听到闷声。多个匹配装备按表中配置顺序选用第一件。Walker 的自身音量减半只改变佩戴者听到的混音。倍率只用于穿戴者听到的人类脚步，枪声、门声和怪物脚步走各自路径。[耳机参数与识别](../Lua/Scripts/PeachTechnology/HeadsetFootstepAmplifier.lua#L32) · [装备音效定义][footsteps]

| 可听线索 | 会改变它的具体因素 |
| --- | --- |
| 脚步、装备响动、水声 | 新版落脚时可播放肢体音效，入水时替换为水声，并另播当前生效的穿戴精灵所指定的音效。普通潜水服和 DDA 海盗外骨骼的脚部带重甲音色，原版重甲样本范围 800 单位。相同路线上的两个角色可能暴露出不同节奏和音色。常规步态发声调用在客户端编译段内，专服侧重建脚步需要另有依据。[外骨骼](../jobgear/gear.xml#L35) · [落脚时机][gait] · [肢体和穿戴音效][ragdoll] |
| 枪声、开火方向线索、落点 | DDA M4 的普通枪声范围为 3000 单位，装消音器分支为 800，约 30 米和 8 米；同一物品另配 `AITarget.SoundRange=4000`。普通开火分支同时发射枪口焰粒子。弹着声、跳弹声或火花还可在别处产生，听到撞击最多能确定撞击的大致方位。[M4 普通与消音分支](../weapon/rifle/rifle_steel/m4.xml#L67) · [M4 的 AI 参数](../weapon/rifle/rifle_steel/m4.xml#L182) · [音源播放路径][effectsound] |
| 门响、破门、爆炸、设备声 | 原版普通门有 500 单位的开关声和 2000 单位的破坏声样本。DDA 头盔也有战术设备音效。这些都能提示附近发生了事件；一声门响本身无法确定操作者身份。[门音效][door] · [头盔设备声](../jobgear/helmet.xml#L112) |
| 爆震与烟雾造成的干扰 | DDA 震撼弹的爆炸配置包含闪光、屏幕着色、耳鸣声和致盲效果；听到耳鸣后还能辨认多少脚步需要实听。M18 发出烟雾粒子，给附近角色施加带 `SightRangeMultiplier=-1`、`SoundRangeMultiplier=-1` 的效果。引擎将这两个属性用于更新 AI 目标的可测范围。仅按它们模拟玩家会错判穿烟视野和实际声响。[震撼弹](../weapon/explosive/explosive.xml#L576) · [M18](../weapon/explosive/explosive.xml#L657) · [烟雾属性](../Afflictions/afflictions.xml#L83) · [引擎对目标范围的计算][aitarget] |

## 装备读数、队友情报和界面反馈

| 来源 | 玩家实际获得的信息与限制 |
| --- | --- |
| T7、热瞄、原版热成像仪 | T7 装在兼容头盔并开启时，代表配置为 30 米；以 M4 的安装槽核对，1 倍、6 倍热瞄为 12 米、20 米，瞄准状态控制启用。热成像绘制按范围、显热标记及是否显示尸体筛选，再以带偏移的肢体光斑呈现，能提供墙后热源线索。策略可记“墙后可能有人”；仅凭热斑还无法确认身份或取得无误差的瞄准点。[头盔开关](../jobgear/helmet.xml#L41) · [枪上热瞄](../weapon/rifle/rifle_steel/m4.xml#L167) · [热斑绘制][thermal] |
| 热源屏蔽 | 部分 GHOST 的 NPC 预制体带 `HideInThermalGoggles`。DDA 按此标签设置角色的热成像可见性。名为“热成像干扰器”的道具在物品 XML 内只有持取、拆解等配置；目前证据支持这些 NPC 隐热，玩家拾取道具后的隐热能力没有得到证实。[GHOST 预制体](../NPC/Ghost/Ghost.xml#L4) · [设定热源可见性](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/ThermalVisablePatch/Plugin.cs#L24) · [干扰器](../misc/item.xml#L74) |
| 原版健康扫描仪、DDA 头盔健康扫描模块 | 原版扫描仪采用组件默认 500 单位，DDA 6B47 使用 3000 单位的组件并可开启文本和尸体显示。扫描候选需通过距离、可检测性和实体视线检查；界面挑出最靠近鼠标的候选人，按显示阈值给出氧气、流血和伤势等资料。这条路径与热成像独立。[头盔扫描模式](../jobgear/helmet.xml#L80) · [候选目标][health] · [鼠标选择与显示][healthtext] |
| 潜望镜、摄像终端、手持声呐与信标 | 远程画面依赖正在操作的设备和接线；手持声呐显示回波，声呐信标提供标记。原版主动声呐的角色回波会跳过舱内角色，无法用它取得隔壁舱内每个人的位置。DDA 定位芯片使用声呐信号与电源、开关条件，是另一种可辨认的信息源。[手持声呐][sonaritem] · [角色回波过滤][sonar] · [DDA 定位芯片](../weapon/sight/accessory.xml#L459) |
| 无线电与队友报点 | 原版耳机的无线电范围 35000 单位，GSSH-01、M32 为 50000，Walker 为 60000。引擎检查发射端范围、频道、阵营限制、接收干扰等条件。队友说“刚在左舱见过人”，能传递带时间的信息；通信设备本身没有提供那人的后续移动轨迹。FFI302 可核实的是友军弹道处理，当前证据不足以认定它提供全队实时坐标。[DDA 耳机](../jobgear/headset.xml#L23) · [无线电收发条件][wifi] · [FFI302](../.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/ProjectileHits/FriendlyFireProjectile.cs#L25) |
| 自身状态和战斗 HUD | 玩家能看自己的健康、装备、弹药，部分命中和击杀还有单独提示。DDA 任务雷达在指定任务激活后，仅剩 1–2 名匹配敌人时显示方位和距离。研究精英公平性时应单独记录这种任务辅助，避免把它当成每名敌人的常驻感官。[弹药 HUD](../.AssemblyCSharpSource/DDACsSource/ClientProject/ClientSource/RemainedAmmo/Plugin.cs) · [命中提示](../Lua/Scripts/PeachTechnology/DeepHitmarker.lua) · [任务雷达](../.AssemblyCSharpSource/DDACsSource/ClientProject/ClientSource/MissionEnemyRadar/MissionEnemyRadar.cs#L74) |

## 对新 C# 精英的意义

普通视觉可提供短时间内的可见位置和动作。听觉适合提供声音类型、大致方向、清晰度与发生时间；热像适合提供带误差的热源区域；队友报点要保留报告时间。视野丢失后，应保留最后一次观测。角色编号、骨骼世界坐标和后台任务名单可以用于验证结果，不宜直接交给战术决策。

最值得进游戏对照三组场景：同一脚步在开门、关门和头部浸水时，用裸耳、GSSH-01 与 Walker 对听；让目标依次经过黑暗、实墙、烟雾，用裸眼、夜视、T7 与医疗扫描观察；在近身和视野边缘录像，分别记录举枪、变焦、放下面罩时玩家实际辨认目标的时刻。这样可以给感知误差和反应时间分别定标。

[sight]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Map/Lights/LightManager.cs#L721
[diving]: ../../../Content/Items/Diving/divinggear.xml#L138
[names]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaShared/SharedSource/Characters/CharacterInfo.cs#L360
[hud]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Characters/Character.cs#L1120
[audio]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Sounds/SoundPlayer.cs#L1026
[hull]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaShared/SharedSource/Map/Hull.cs#L1165
[listener]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Camera.cs#L239
[footsteps]: ../../../Content/Sounds/sounds.xml#L252
[gait]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaShared/SharedSource/Characters/Animation/HumanoidAnimController.cs#L771
[ragdoll]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Characters/Animation/Ragdoll.cs#L385
[effectsound]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/StatusEffects/StatusEffect.cs#L263
[door]: ../../../Content/Items/Door/doors.xml#L12
[aitarget]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaShared/SharedSource/Characters/Character.cs#L4399
[thermal]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Items/Components/StatusHUD.cs#L227
[health]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Items/Components/StatusHUD.cs#L143
[healthtext]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Items/Components/StatusHUD.cs#L193
[sonaritem]: ../../../Content/Items/Tools/tools.xml#L669
[sonar]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaClient/ClientSource/Items/Components/Machines/Sonar.cs#L1635
[wifi]: https://github.com/FakeFishGames/Barotrauma/blob/7a1781da463d2cb955f56aa212e5ae047459745f/Barotrauma/BarotraumaShared/SharedSource/Items/Components/Signal/WifiComponent.cs#L162
