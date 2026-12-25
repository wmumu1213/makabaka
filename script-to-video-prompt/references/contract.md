# 可执行基础契约（legacy / V1.1 共用）

本文件的 /1 源契约与计划仍是时长、事件、锁键和对白的基础格式；本文件旧命令的 STRUCTURE_OK_NOT_RENDERED 仅是 legacy 结构通过。不能将旧 render 输出称为已验证可投喂终稿。复杂项目请在其基础上采用 [V1.1 审读门禁](verified-workflow.md) 的几何/时序扩展、原始来源独立审查与最终投喂字节审读。

适用：多个镜头、指定时长、严格对白/品牌、复杂连续性或可复用项目。单个短提示词可轻量处理，不强制 JSON。工具只校验**已人工/Agent独立批准的源契约**和结构化镜头计划。它不能理解完整剧本、认定未被遗漏的源事件，也不能评美学或实际模型效果。

## 1. 锁定源文本
保存原始剧本的准确 UTF-8 文本（如用户给的是 PDF/图片，保存经核对的文本提取版，同时保留原资料；不把 OCR 当必然准确）。用户后续明确修改后建立新契约。将按**观众呈现顺序**提取的事件列表与源文字位置让独立审查者核对，含所有必要对白、字幕、动作状态变化、揭示、静音/定格等。原文未说明的事实不要写成锁定真值。序号 `span` 是 Python Unicode 字符下标 [start,end)，不是字节位置；`quote` 必须完整对应源文本切片。对复杂非线性叙事，按实际呈现顺序排列，并为回忆和回到原场等另设明示的新 scene ID；原本是同时发生的动作可处在同一镜的不同事件中。

契约 JSON 字段（schema 固定 `script-video-contract/1`）：

- `source_text`：原文本，`source_sha256`：其 UTF-8 SHA256。
- `duration_ms`：用户锁定的总毫秒或 null；不把导演估计写成用户要求。
- `scenes`：有序列表，每项 `id`、`duration_ms`（锁定或 null）、`initial_state`、`final_state`（键和值为字符串，如 `{"card.holder":"A"}`，只记录原稿确定的关键对象，允许 {}），可选 `audio_policy` 为 `silent`（全静音）、`no_dialogue`（无对白）、`as_script`（依原稿，默认）。
- `events`：有序列表，每项 `id`、`scene`、`kind`（setting/action/reveal/dialogue/subtitle/sound/hold）、`span`、`quote`。可选 `required`（默认 true；仅明确可省的非剧情事件才 false）、`window_ms:[a,b]`、`min_ms`、`terminal:true`、`changes:{"state-key":["旧值","新值"]}`。对白另有 `speaker`、`text`（必须字面在 quote 中）、`mode`：`diegetic`（原场内声音，摄影可画内/画外）、`onscreen/offscreen/voiceover`（原稿固定声源形式时）。字幕另有 `text`；hold 有 `hold_type:static|freeze`。涉及状态修改的事件应单列，不能混入对白事件的 changes。
- `assets`：每项 `id,role,status,label`；role：character/scene/prop/style/continuity/audio/other，status：available/missing/unknown。只有实际可用且经许可的资产 available。
- `engine`：可选，`name`、`max_clip_ms:null`（未核实）或实际锁定上限整数及 `limit_source`（用户上限或确切官方/界面来源）。
- `blockers`：重大缺失须解决的文字列表（全案可审部分先给 DRAFT，未完整契约不能输出结构通过）。

独立来源验证：审核者先读原文，核覆盖、无虚构、状态与 reveal 时点，再保存契约。计算 **原始契约文件** SHA256，独立保留。计划生成不能改这个 hash 或契约。工具可核与外部文本相等，但**同时篡改契约和来源仍不能靠哈希判断语义**，需要独立审查。

## 2. 生成计划
`script-video-plan/1`：顶层 `contract_sha256`、`shots`。
每镜字段：
- `id,scene,clip_id,start_ms,end_ms`。半开区间整数，从 0 起、无空洞/重叠，时间预算与源一致。多个镜头同一 clip 必须相邻且同场；平台是否可实际生成多镜段仍须核对。
- `events`：此镜实际承载的原事件 ID 有序数组；同一非对白事件只出现一次（较长动作以契约原子节拍拆分）。跨镜同一对白事件允许连续出现，两段的说话人/声源与原文匹配，字串拼接逐字还原。
- `state_in/state_out`：与 scene 锁键相同；出态按被引用的事件变化应用。只检查已结构化的锁状态。画面左右、眼神、几何、动作可见性仍由人工审读。
- `camera:{framing,position,looking,movement}`；`visual`（可独立生成的可见主体、实际起态、动作、末态、材质/光）；`audio`（具体原声需求；silent 只允许 "" 或 "无声"）；`continuity_note`；`motion:active|static|freeze`（画面冻结只能使用 hold/subtitle/dialogue/sound 类事件，禁止新状态变化）。
- `refs`：真实 available 的资产 ID；`spoken` 每项 `event_id,speaker,mode:onscreen|offscreen|voiceover,text`（可选绝对 `start_ms,end_ms`，指定对白 min_ms 时必须写足可用的台词时间窗）。非对话不加对白。在一个镜头内按 source 事件顺序安排；多个角色如须明确同时说话，用文本方案和人工审查，不用硬套单轨计时器。`subtitles` 每项 `event_id,text`，原字幕逐字保留并在后期轨输出。
- DRAFT/被阻塞方案另存，不把 unresolved 契约或失败报告修改成 PASS; 若仅某场待决可另给该场以外的局部草稿，标清范围，不拿不完整草稿当原计划全覆盖。

示例运行（在授权工作目录，脚本路径改成实际技能路径）：
```sh
# contract 经独立核准后保存其实际 SHA256，只用此固定值
python scripts/validate_plan.py validate --contract contract.json --plan plan.json --contract-sha256 <64hex> --source original.txt
python scripts/validate_plan.py render --contract contract.json --plan plan.json --contract-sha256 <64hex> --source original.txt --out prompts.md
```
返回 0 = STRUCTURE_OK_NOT_RENDERED；返回 2 = BLOCKED/结构不符合；不静默覆盖已存在输出。吐出可复制的逐段提示词、剪辑与连续性审阅表及缺失资产；未试听的对白时间只是预定窗。当有语义失配，保留源和失败原文，只修提示词与经用户批准的呈现设计。独立试用须看原稿和投喂正文，不能只读计划摘要。

## 3. 短片原创示例（节选说明）
源：小禾把旧地图转向父亲；父亲压住翘角；两人始终无对白。源契约锁两动作、地图朝向、折角状态、无对白。镜1同侧中景看清地图转至父亲，镜2同侧近景记录父亲指尖真实压平纸角。除导演机位外不补笑容、台词或地图字迹。通过状态链也仍需看成片是否真实接触、是否正确转向。

若一个镜头内有多个带最低时长的非对白事件，给该镜 `event_windows` 数组（`event_id,start_ms,end_ms`，绝对毫秒）。工具检查显式串行窗不能重叠；仅在冻结原稿确实并行时给对应事件同一 `parallel_group`（不要借并行压缩原应先后的动作）。模型实际动作节奏仍待看片验证。

明确先后（例如“说完才熄灯”）在锁定事件加 `after:["line-id"]`，列出已锁定、必须**完成后**才允许本事件开始的前序事件 ID。此时双方必须具有可检查的完整计划窗口：对白逐段 absolute start/end；非对白显式 event_windows 或单独一镜的完整窗。没有窗口即 BLOCKED，不能把镜头排列顺序错认成实际台词完成顺序。若确实是同步动作，在原文支持的前提下使用 `parallel_group`，不覆盖 `after`。对白自身的锁窗以逐句 planned utterance 而非整个镜头检验。未定义精确时点的其余事件会在报告列入未完整计时，不是声画已实测。

复杂项目可在镜头增加 `review:{read_before,visible_evidence,read_after,shot_reason}` 四个文本字段（用来独立审读，不是人工审美自动评分；未填会在报告列出）。若原稿/已确认项目锁定场景版本，scene 增加 `revision`、所属镜头填相同 `scene_revision`、实际引用的 scene 资产填同 `revision`；不能以不同版本场景图做自动续接。用户锁定生成次数/片段数预算可用顶层 `max_clips` 整数（计划生成段数，不是实际消费次数）。

镜头 `handoff` 默认为 `{"mode":"planned"}`：只声明预计接续。有真实接受的末帧时，冻结契约的 asset 必须是可用的 continuity 参考，带 `origin:"accepted_observed_frame"`、实际 `sha256` 和独立审读的 `observed_state`；计划镜头明确 `handoff:{"mode":"observed","asset_id":"..."}` 并引用该 asset，状态必须匹配。工具只核结构、声明与状态，不读取或检验帧文件，不证明图像真被接受；由独立操作者核实际文件与状态。没有帧就保持 planned。

## V1.3 严格模式：真实素材逐镜采用范围

`asset_shot_scope` 是剧本契约的一部分，不是从已经写好的 plan.refs 反推的清单。先核实原稿揭示顺序、获准的创作说明和真实图像（不能只读图名、标签或缩略描述），独立决定每件素材在哪些镜头实际采用，再冻结契约。例：`{"asset_shot_scope":{"boat-side-a":["S1","S2","S3"],"boat-side-b":["S4"],"unused-board":[]}}`。键必须恰好覆盖 contract.assets 中 status=available 的全部 ID，不含 missing/unknown；已登记、未采用的素材明确写 []。没有可用文件才可省略或写 {}。值是无重复、存在于 plan 的镜号；不要求顺序。逐镜 refs 的集合须与采用清单**相等**：不能漏、补、换，也不能提前使用揭示后的正确文件。附件顺序仍由 plan.refs 决定。独审若认为范围有误，应重开 brief，重锁契约和下游，不能为通过测试直接抄计划。程序不识别画面或保证所定范围正确。
