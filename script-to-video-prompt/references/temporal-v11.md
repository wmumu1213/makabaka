# V1.1 显式时序、动作和后期轨

本模块只核对冻结源事件、已结构化义务与计划的毫秒窗口/镜号/字段。**不是对自由提示词的语义判断、演员动作测量、实读、真实音色/画幅/跟踪能力或已执行生成的证明。** 源审须事先锁定该剧本实际要求的全部 temporal obligation ID；空数组或省略模块不得用来绕过必需义务。

## 字段

- 契约 `temporal:{"obligations":[...]}`，计划 `temporal:{"claims":[...]}`。每项义务有唯一 ASCII `id`、`kind`、已冻结的 `event_id`（c.events 的实际源事件）、显式布尔 `required`、绝对成片 `window_ms:[a,b]`。默认 `window_mode:"exact"`，如原稿只锁可用区间而未规定落点，用 `"within"` 和可选正整数 `min_ms`。源有规定时长则必须锁，未知时长勿假设精确毫秒。
- 可选 `shot_id`/有序 `shot_ids` 锁实际镜号。每个 claim 须有同 id/event_id、实际 `window_ms`、一个 `shot_id` 或相邻有序 `shot_ids`，以及 kind 专属锁字段；可写同 kind。不能增加孤立 claim。多镜仅允许 cue/silence；phase/action/overlay 限单一 editorial shot。
- 义务可选 `after_ids:["前义务ID", ...]`，只允许引用在同义务表已前置声明的不同ID，后项实际起点 ≥ 前项实际终点；缺/未知前项不能证明后项。无需在 claim 重复。未经冻结的动画与音轨允许并行，不能把整部影片强行线性串行。
- 绑定必须引用同场、且第一绑定镜确实含该 event_id。跨相邻镜的非对白声/静默可由第一镜源事件锚延续，不要求旧 schema 的非对白事件违规重复；若 legacy 已有显式事件时窗，单镜 claim 必须与其相等，多镜 cue/silence 必须保留源锚窗。精确源事件窗口与最低时长仍应满足。

| kind | 义务/claim 都必须精确相同的专属字段 | 约束 |
|---|---|---|
| phase | subject = actor / camera / image；motion = static / active / freeze；可选 subject_id（仅actor） | 源绑定 hold/action/reveal/setting，hold 的 motion 与原 hold_type 一致。freeze 仅 image。演员静止不等于机位静止；不同演员和机位可以另有active phase，但 image.freeze 与实际active冲突。 |
| action | actor_id、effector、verb、target_id（经源审的非空文本标签，不是厂商动作语法）；count 正整数；claim 另加 instances_ms:[[a,b],...] | 源 action 事件；实际规划次数恰为 count，每次窗口非空且按序不重叠、位于 claim 内。精确脚、对象、次数被锁，不自动解释动词或保证表演；同一actor的static或image.freeze与动作实例重叠拒。 |
| cue | track = dialogue / sound / ambience / music；source_id（同一原声源的计划ID）；可选 text | 源 sound 或 dialogue 事件，原音频策略 silent/no_dialogue 不得冲突；文本如有须源字面。dialogue 必须锁原话 text，与 legacy 每镜实际 spoken event、说话者、完整拼接字面及已计划时间包络相等。无时间→UNVERIFIED；source_id 重复仅证明计划要复用同源，不证明真实录音存在或音色已验。 |
| silence | tracks 段内禁声音轨数组，['all'] 或上列具体轨类型，不混 all 和单轨 | 源 sound/hold 事件。与实际已声明cue或已有spoken绝对时间相交拒；静默覆盖整镜且已有无时码对白拒，局部未知对白时码→UNVERIFIED。对白分段之间的真正空窗可静默。 |
| overlay | object_id（稳定画内对象/字卡ID），text 精确字面，overlay_type=diegetic/caption/title，target（净面/跟踪位的经锁描述） | 源字幕/视觉文字事件(subtitle)，不能改字或迁移到不同对象；同一 object 上不同字样不能时间重叠；变值次序用 after_ids 或固定窗。输出给后期轨，不能假设生成模型准确书写，也不证明净面已实际可跟踪。 |

多轨实测需另外看片。若最终音轨需要文字提示词，原话和音效计划按原文分轨，禁止在视觉模型块混入后期指令或未授权音乐；画面生成输入、素材、音频制作和后期合成的角色由编译层决定。此模块只拒已能结构化的冲突，不自动扫描/判断所有自由 prose 的意图和合法性。

## 最短源和计划示例（原创）

原稿：「她缓缓翻正杯子，固定的画面里停手两秒，再抬眼。」固定4秒连续镜，源契约至少三事件：put(action)、wait(hold,hold_type=static,min_ms=2000)、look(action)，各有真实 span/quote。legacy 同一镜的 motion=active，events=[put,wait,look]，event_windows 分别0–1000、1000–3000、3000–4000。**不用偷拆镜**。

```json
{"temporal":{"obligations":[{"id":"still","event_id":"wait","kind":"phase","required":true,"window_ms":[1000,3000],"subject":"actor","subject_id":"woman","motion":"static"}]}}
```

对应单一计划镜 S1：

```json
{"temporal":{"claims":[{"id":"still","event_id":"wait","shot_id":"S1","window_ms":[1000,3000],"subject":"actor","subject_id":"woman","motion":"static"}]}}
```

以上只是对既有完整合法 contract/plan 的额外字段，不是完整 JSON 合同。局部冻结也支持：改源 hold_type 与相位 motion 为 freeze、subject 为 image、不写 subject_id。局部 legacy hold 兼容补丁只接收显式非整镜窗口、whole-shot motion=active 且其他视觉事件均有不重叠的显式窗口、hold不改变状态；整镜hold旧规则仍保留。实际帧冻结或演员停留要通过相位意图和真实画面验证，legacy active 不证明冻结实际成功。

## 返回/复核

`validate_temporal(c,p)` 返回 status（PASS_STRUCTURED / BLOCKED / UNVERIFIED / NOT_REQUIRED）、checks（id、required、status、reason、evidence 规范化源事件/实际计划时间和镜号/字段）、counts(required,passed,blocked,unverified)。必需缺失、无源/错对象/错字/错时间/未批准claim/矛盾均BLOCKED；必需的局部未知语音时点为UNVERIFIED，不是通过。非必需未给claim逐项UNVERIFIED；明确零义务NOT_REQUIRED仍由独立源审判断是否合理。结构通过不等于实际视觉、声音、审核或观众理解通过。

实施验证：同目录 test_temporal.py 40个模块控制＋5个legacy局部hold控制；另用复制后的legacy修补版本执行原test_validator.py 9组回归。所有通过均为已运行结构测试，无真实音视频生成。
