# V1.4 美学目标、参考素材与分层验收

这层将“好看”“像电影”“不像广告”等模糊需求转成每个生成片段可观察、可拒绝的创作目标；不是自动美学打分器。剧本事实、空间／动作／时间和实际资产仍由原检查负责；任何硬性拒绝不可被美学意见覆盖。

## 创作前：先找视觉依据，再明确取舍

1. 先明确观众应先注意哪里、明白什么、感受到什么。将“高级”等形容词拆成具象构图、主次、景深、色温、质地和镜头节奏。不要照搬参考作品的情节、镜头或受保护素材。
2. 可选择本人提供或许可的真实静帧、可合法使用的本地方法文档、公开方法引用。只吸收与该镜头相关的可观察手法，并记录采用原因。任何参考图片都不因此自动成为生成平台附件；平台用图仍走独立授权与素材交接。
3. 逐片段填写六个维度：story_focus（注意力、叙事信息）；composition（视线、遮挡、构图）；light_color（光向、明暗、色彩）；texture_style（表面、材质、媒介质感）；motion_edit（动作、相机、节奏、剪接）；continuity（片段之间方向、对象状态、空间与情绪衔接）。
4. 每维均写明 intent、fail_if（可观察失败）、basis_note（为何采用）、reference_ids。单片没有跨片连续性时才可将 continuity 标为 not_applicable；固定机位、无人物或不动对象并不是其他维度的豁免。无合适素材时明确 references=[] 和理由，六维意图仍必须填写。无参考不等于有参考或验收通过。
5. 实际形成镜头方案后绑定六维意图到每段真实 clip ID、镜头 ID、时间与 scoped style prefix；改 clip、风格、引用或文稿，旧验收不再可用。

例：故事关注点不是“漂亮”，而是“先见空椅上的未干水迹，再理解有人刚离开”；失败条件是“观众先被高亮广告牌吸引，关键水迹无法跟随叙事被看见”。构图、光色、质感和剪接各服务这个选择。它是创作假设，不是尚未生成画面的观察结论。

## 可复现依据与意图格式

本地 JSON 严格字段，schema=aesthetic-intent/1，author、adopted_by、adoption_note、reference_note、references、clips。clips 每项为 clip_id、criteria；每个 criterion 仅包含 dimension、applicability（required/not_applicable）、intent、fail_if、basis_note、reference_ids。clip 顺序严格等于真实生成方案；每个引用必须至少被一个实际要求引用。不能让文档列表代替实际证据。

引用有三种，字段严格如下：

|kind|字段|验证边界|
|---|---|---|
|method|id,kind,title,url,locator,observable_traits,reason|干净公开 HTTPS 网址；方法引用元数据，不抓取页面、不认证作者或语义相关性|
|document|id,kind,title,locator,sha256,line_start,line_end,locator_sha256,permission_note,observable_traits,reason|实际本地 UTF-8 bytes；1-based 起止行均包含，按 raw splitlines(keepends=True) 连接后计算定位 SHA-256；第一行须含 locator literal|
|visual|id,kind,title,locator,sha256,media_type,permission_note,observable_traits,reason|实际在手 PNG/JPEG/WebP 字节、解码与 SHA 核验；不是审美/权利证明|

document 或 visual 的本地文件通过 --reference ID=FILE 传入；method 不接收伪装下载的文件。公开网址指向的真实资料须由研究方实际阅读，引用其具体段落、采用手法与原因，并由独立审查者确认语义匹配。程序不能保证引用真的支持创意。可参考 [原始方法笔记](aesthetic-method-notes.md)，但笔记不是电影静帧。

## 文本审查：审核真实生成块，而不是创作说明

正式 V14 流程在 shots 阶段提供 aesthetic_intent 和实际 aesthetic_ref.ID 输入；review 阶段交付另行编写且冻结 SHA 的 aesthetic-review。独立审查者逐 clip、逐维读真实视觉生成提示词，拒绝引用无关、遮挡矛盾、空泛“电影感”、叙事焦点丢失等问题；不让 QA 说明、后期字幕、全局风格句冒充镜头证据。对每个存在的问题给出最小具体修正和重新检查方式。禁止作者自证，角色身份仍需外部可信来源。

单独使用的命令（所有输入均为当前冻结文件；--out 必须是新的文件）：

    python scripts/aesthetic.py plan --contract contract.json --plan plan.json --style style.json --intent intent.json --intent-sha256 INTENT_SHA --reference R1=reference.png --out aesthetic-plan.json
    python scripts/aesthetic.py text-binding --contract contract.json --plan plan.json --style style.json --intent intent.json --intent-sha256 INTENT_SHA --reference R1=reference.png --candidate candidate.md --out binding.json
    python scripts/aesthetic.py text-review --contract contract.json --plan plan.json --style style.json --intent intent.json --intent-sha256 INTENT_SHA --reference R1=reference.png --candidate candidate.md --review review.json --review-sha256 REVIEW_SHA --out text-report.json

如无实际本地引用，省去 --reference。正式 verified_plan 集成所用 --aesthetic-intent、--aesthetic-intent-sha256、--aesthetic-ref、--aesthetic-review、--aesthetic-review-sha256 参见生产阶段契约。文本审查 JSON：schema=aesthetic-text-review/1；author、reviewer、binding（text-binding 的实际返回）、status（accepted/rejected）、unresolved、checks。每条 check 仅含 clip_id,dimension,outcome（met/not_met/unknown/not_applicable）,finding,evidence（实际视觉生成块中逐字摘录列表）,next_action（无待修时 null）。met 必须有本人独立判断及真实块摘录；故事、构图、运动和跨片连续性至少一处摘自镜头正文。unknown、not_met 均拒绝 accepted。单段 N/A 不得借无关证据。全量语义仍靠审查者，机械门不作语言蕴含证明。

## 实际输出：先看实际媒体，再评视觉

文本适合生成，不等于成片好看。只有实际局部视频和对应冻结 V14 packet/2 都已取得，才可进行此段媒体证据绑定：
  
    python scripts/aesthetic.py media-observe --contract contract.json --plan plan.json --style style.json --intent intent.json --intent-sha256 INTENT_SHA --candidate candidate.md --packet C1=C1.zip --media C1=C1.mp4 --out media-observation.json

有引用时带原 --reference。程序核实 packet/2 的 clip 及镜头 ID、真实视觉块 SHA、冻结 contract/plan/candidate、实际本地视频容器与时长；文件读取成功不是平台接收、模型生成或实际影像审美通过。普通正式模式拒绝旧 packet/1。未交付媒体的 clips 标为 NOT_RUN。

独立媒体审查推荐顺序：
- 正常速度看完整片段，不先放大逐帧找瑕疵；记录观众注意、理解、情绪。
- 实际相邻片段均取得时，静音对看衔接；单独判断音画是否同步，未知如实注明。再有目的地定位时间段或帧证据。查看局部静帧并不足以判断整段动感。
- 问题按所在片段/时间→可观察现象→对观众的作用→最小调整→复查方式写，优先处理最多三个真正影响目标的事项，并保护一个确有证据的长处。没有控制变量的前后比较，不做虚假 A/B 排名或随意总分。

在上面 media-observe 命令使用同一套输入和 --out 下，改子命令为 media-binding，并添加 --review 与 --review-sha256，取得 binding 字段。独立媒体声明 schema=aesthetic-media-review/1，含 author、reviewer、binding、status（accepted_scope/revise）、unresolved、viewing、checks、revision_priorities、protected_strength。viewing 每个真实已给片段含 clip_id,normal_speed_viewed（布尔）,muted_adjacent_compared（实际相邻片段ID）,sound_note；checks 每个计划片段的六维都要出现：clip_id,dimension,outcome（met/not_met/unknown/not_run/not_applicable）,finding,effect,evidence（每条 clip_id/start_ms/end_ms/observation，真实片内相对时段）,next_action。缺媒体不填“看过”，必须 not_run；当前片段met要求正常速度播放声明和当前片段时段观察；多段连续性还需有真实相邻片段与静音对看声明及其证据。revision_priorities 为最多三个真实未解决的 {clip_id,dimension}；protected_strength 可为 null，没有 met 不得声明长处。

最后以相同冻结输入执行 media-review，额外传 --media-review FILE --media-review-sha256 PIN，产生绑定的声明报告。片段全覆盖、没有未知或不满足项、时长匹配，方可声明 accepted_scope。实际审查者是谁、是否观看、是否正确及平台来源仍无法由本地程序建立；绝不可仿造成片认证。

## 状态含义

|状态|允许解释|
|---|---|
|NOT_CONFIGURED / reference_status=NOT_CONFIGURED|缺全套意图／或明确无参考（区分 criteria_status）；无参考绝非参考证据通过|
|AESTHETIC_INTENT_BOUND_PLAN_ONLY + CRITERIA_CONFIGURED_PLAN_ONLY|意图与生成计划绑定，不是接受提示词，不是视频|
|METHOD_REFERENCE_CITATIONS_DECLARED_NOT_VERIFIED_BY_TOOL|方法引用元数据，不是实际抓取文献或图像|
|DOCUMENT_REFERENCE_LOCATORS_BOUND_NOT_VISUALLY_REVIEWED|实际文字定位核验，不等于语义通过或视觉素材|
|VISUAL_REFERENCE_BYTES_BOUND_NOT_VISUALLY_REVIEWED|实际静帧字节可核，不等于已欣赏或已许可|
|AESTHETIC_TEXT_REVIEW_DECLARED_NOT_RENDERED|独立声明及真实视觉提示词的证据绑定；没有视频|
|AESTHETIC_TEXT_REVIEW_REVISE|文本有待修问题，不可晋升|
|LOCAL_MEDIA_EVIDENCE_BOUND_NOT_VISUALLY_REVIEWED|本地媒体已探测，实际视觉评价尚未做|
|AESTHETIC_MEDIA_REVIEW_DECLARED_NOT_GLOBAL|绑定到真实媒体的独立范围内声明；不认证审查身份、画质或整片|
|AESTHETIC_MEDIA_REVIEW_REVISE／INCOMPLETE_OR_UNVERIFIED／NOT_RUN|不能交付为全部通过|

脚本不发网络、不调用生成平台、不计算美学分数、不解决自由语义矛盾；权限/来源的明文声明不代表工具已验证。测试素材中的静音纯色短视频是机制控制，不是电影样片。
