# V1.4：实际末帧定位图与逐段交接（本地、非生成）

V1.3 的容器探测和 `origin:accepted_observed_frame` 声明本身不证明素材来自某个实际视频的最后一帧。V1.4 拆开三种参考：**（1）导演设计布局/俯视图**、**（2）真实人物/场景/道具母图**、**（3）已接受上段视频 EOF 最后一幅完整解码画面的定位图**。前三者用途不同；不得改名冒充。相同场景、实际要求续接的独立生成段需要第三种，首次生成/独立审核批准的场景转切或明确硬切不带它；同场内有刻意硬切、跳时、改变机位、隐匿揭示等，不让另一张错误定位图污染新段。

## 0. 锁真实逐边转场决定（文字预制作）
新正式V14合同/审核报告带 quality_profile:v14。源审/导演审核逐边看分镜，独立审查同场续拍、明确切断、信息揭示及资产用途；绑定完整 contract 与 plan 原始字节。机器不能判断一句理由的电影逻辑。
策略原始JSON（所有相邻生成段，按顺序，不能漏边）：

```json
{"schema":"production-transition-policy/1",
 "contract_sha256":"<实际原始字节SHA256>","plan_sha256":"<实际原始字节SHA256>",
 "author":"实际项目撰稿者","reviewer":"独立转场审查者",
 "transitions":[
  {"from_clip_id":"A","to_clip_id":"B","mode":"carry","reason":"同一场同一动作末态连续接起",
   "source_event_ids":["B首镜实际源事件ID"]},
  {"from_clip_id":"B","to_clip_id":"C","mode":"hard_cut","reason":"原稿换场/明确审核的跳时或切断；不应沿用前场参考",
   "source_event_ids":["C首镜实际源事件ID"]}
 ]}
```
给定冻结 policy 的外部摘要（不得随手重签以通过门），`route` 返回 FIRST_CLIP_NO_PREDECESSOR / ACTUAL_PRIOR_LAST_FRAME_REQUIRED / REVIEWED_CUT_NO_CARRIED_FRAME。场景不同不能 carry；同场切断仍需独立审过的逐边理由及源锚。实际生成平台是否支持定位/首帧控制为 UNKNOWN，缺支持时不能擅自把这份图当普通风格参考或宣称已生效。

## 1. 先出实际上一段，再提取（不是先造截图）
请从真正核验的最终文本报告、已批准素材、契约、计划组装逐段包，用 `asset_handoff_v14.py pack`（旧 V13 pack 阻断带 v14 标记的合同/报告）。只有用户明确授权的实际平台、费用、上传范围才可另行发送；各命令本地运行、不联网。

上段回片必须是实际本地 MP4/MOV/WebM/MKV 的媒体字节（≤128MiB），独立评审看过实际末态及需要匹配的源义务；如末帧黑、遮挡、返修未完成、淡出中的残片、动作错误、目标下一段不是同样位置、可能泄露身份或无法辨认，拒绝接受。不要拿计划中的截图、首帧、最后一秒附近截图、修图后的 PNG 或未验证声称代替。

先使用 `asset_handoff_v14.py observe --packet ... --packet-sha256 ... --media actual.mp4 --out observation.json`，独立审片后保存实际原生 `local-scoped-assessment/1`（同旧媒体审片结构；verdict 为 accept_scope、所有列举项 outcome=met，实际末端区间必须有一项 end_ms 等于视频时长）。必须绑定**实际上一段 packet/2**（包含该段自己的定位附件，如适用）、真实媒体及本地观察的精确SHA。

用 `asset_handoff_v14.py base` 得到下一段的内部精确基底包（仅对照目的，明确 NOT_SEND_READY；不是可交付生成模型的完整包）。完整示例参数请以各命令 --help 为准：

```text
python -B scripts/continuity.py route --contract contract.json --plan plan.json --policy transitions.json --policy-sha256 PIN --next B
python -B scripts/continuity.py extract --contract contract.json --plan plan.json --policy transitions.json --policy-sha256 PIN --next B --prior-packet A.zip --prior-packet-sha256 PIN --prior-media A.mp4 --prior-media-sha256 PIN --prior-observation A-observation.json --prior-assessment A-assessment.json --prior-assessment-sha256 PIN --next-packet B-base.zip --next-packet-sha256 PIN --verified-report verified.json --verified-report-sha256 PIN --candidate candidate.md --manifest manifest.json --manifest-sha256 PIN --out-frame A-final.png --out-receipt A-to-B-receipt.json
```

若有正式图像文件，每项另传 `--file ID=PATH` 与旧CLI一致。实际解码 FFmpeg 走完整视频流 EOF，不靠秒数 seek 近似；FFprobe 独立读取完整已解码帧的 PTS/best_effort_timestamp/duration/timebase；起点和视频显示结束时刻/视频时长与容器及冻结上一段时长严格1ms容差（舍入容差，非平台误差）。音频尾巴不能补视频。不能确定真实 PTS/末帧时长、时间单调性、视频方向或像素宽高比、帧头动态分辨率、帧数与EOF完整读取时阻断。仅单一无封面的真实视频轨、至少2解码帧、60s/≤3840×2160像素/3600帧/8GiB总解码字节限额、每解码过程100秒超时，FFmpeg/FFprobe缺失直接 BLOCKED。PNG为真实最后解码画面的RGB24 PNG无损编码（视频色彩转换后RGB，不是原压缩帧编码数据）。实际像素未做自动美学判定，无人独审仍不准下一段。

## 2. 独立审定位图和新段实际输入
实际打开上段媒体末尾、提取PNG、下一段基底包画面、素材、源稿/场景决定。独立审阅确认作用域和可见内容，若黑、糊、遮住目标、发生淡入淡出/错误动作/泄露后续信息、实际比例/光色/机位不成立，则拒绝或改前段，保留失败；严禁用任意可看的图兜底。
审查声明精确结构：

```json
{"schema":"actual-last-frame-alignment-review/1","receipt_sha256":"<真实回执SHA>","frame_sha256":"<实际PNG SHA>",
 "prior_media_sha256":"<上段真实视频SHA>","next_packet_sha256":"<下一段真实基底包SHA>",
 "from_clip_id":"A","to_clip_id":"B","author":"项目撰稿人（与策略 author 一致）",
 "reviewer":"独立实际看过末帧/目标输入的审阅人","verdict":"accepted",
 "checks":["actual_last_frame_viewed","previous_accepted_endpoint","next_entry_alignment","no_premature_reveal","reference_scope_appropriate"],
 "unresolved":[],"scope_note":"具体看片见到的、下一段应保留的对象/空间/光线与相机状态；说明仅定位并未生成下一段"}
```

拒绝即不允许交接。声明不能认证真实审阅者身份；不得由撰稿者代签，也不等于用户确认视频好看。随后 `continuity.py verify` 使用 extract 的相同全部输入（不传 --out-*），另传 `--frame A-final.png --receipt A-to-B-receipt.json --receipt-sha256 PIN --frame-review frame-review.json --frame-review-sha256 PIN`。重新解码同一实际视频、逐字节重建PNG与回执（伪造“末帧” + 重算自己哈希也不行），检验全部审核绑定。成功仅为 POSITIONING_REFERENCE_READY_NOT_SENT。

## 3. 下一段的真正本地包（不只是独立回执）
`asset_handoff_v14.py pack` 与旧 pack 参数相同，另需 --policy、--policy-sha256；carry 须再给实际 prior_packet、prior_media、prior_observation、prior_assessment、frame、receipt、frame_review及对应外锁摘要（见 --help）。
生成 packet/2，首段/切断 positioning:null；carry 中明确新增 `positioning/previous-last-frame.png`，保留原精确 `visual.txt` 及基底 `refs/001.png` 等。附件顺序在返回的 ordered_members 中：**定位图先、已批准普通图按原顺序**。定位图需选择实际生成界面的首帧定位/参考控制槽；不能擅自假定已收到或把整个包/后期轨发送模型。普通地图仍是设计布局参照，绝不是末帧。没有实际回片、独立接受、可用实际末帧或兼容界面时暂停受影响的续段；文字稿和计划图可继续预制、不得宣称可正式投喂。

下一段生产级门须从实际冻结 source/plan/report/candidate/manifest 和全部连续性证据重建完整包并逐字节校验 (`asset_handoff_v14.validate_packet_against_inputs(..., policy=...,policy_sha256=...,continuity_inputs=...)`)。仅 parse/check 外部锁定包不是来源认证；各累积边在各自使用时要独立校验。包装层记录的 prior 实际包摘要与当前评片/回片绑定，但不将第三方生成来源/真实平台提交、个人身份或视频美学伪称已验证。真实平台回读时 `receipt` 校验精确正文及实际附件字节顺序；相同本地文件也能匹配，故不证明发送。

无外部模型生成、媒体文件仅本地合成色块测试时，真实商业成片状态 NOT_RUN。完全通过文本及接续训练不证明模型遵从、逐帧电影效果、光影/人物身份一致或服务平台实际收到。连续出现同一对象的后续终态仍需实际下一段看片。

## API
- route(contract,plan,policy,policy_sha256,next_clip_id) → transition dict.
- extract_reference(**keyword inputs) → exact png bytes, deterministic receipt JSON bytes.
- validate_reference(frame,receipt,receipt_sha256,frame_review,frame_review_sha256,**same keyword inputs) → reference_png and exact reference binding.
- built_packet(verified_report,contract,plan,candidate,manifest,files,clip,*,policy,policy_sha256,continuity_inputs=None) → packet bytes, metadata.
- continuity_inputs on carry EXACT keys prior_packet, prior_packet_sha256, prior_media, prior_media_sha256, prior_observation, prior_assessment, prior_assessment_sha256, frame, receipt, receipt_sha256, frame_review, frame_review_sha256 (7 raw bytes, 5 digest strings); otherwise empty.
- validate_packet_against_inputs(..., same keywords) recomputes; parse_packet(packet) only structurally parses.
- attachment_members/attachment_hashes(md) ordered first actual positioning PNG, then approved static refs.
