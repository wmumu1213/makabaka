# 按生成段交接素材、回读和定点返修

目的：让操作者知道这一段应复制哪段字、上传哪几张图，以及某份本地回片究竟证明了什么。此工具不联网、不读剪贴板、不调用视频模型、不上传、也不替用户批准费用或公开分享。

## 一、资产盘点：有图、文字替代、缺失不可混用

用 `scripts/asset_handoff.py`，下文简写为 `A`。为当前制作范围建清单；每项用跨镜稳定 ID，人与场景不可共用 ID。准备母图时记下采用的版本、角色、使用范围；影像校准另看人物身份、服装、比例、朝向、光源，哈希不是画面审阅。取得外部权利授权和素材外发同意与本地绑定是两件事。复用整图会保留其中人物、可辨认标记及 EXIF 等元数据；只交付批准分享的字节。需要裁剪或清理元数据时另存批准版本、重算摘要、重审，不能暗改母图。

```json
{"schema":"local-reference-manifest/1","assets":[
  {"id":"booth","role":"scene","label":"值班岗亭","mode":"file","media_type":"image/png","sha256":"<该文件的64位小写摘要>"},
  {"id":"ticket","role":"prop","label":"纸票","mode":"text_only","reason":"本段用描写，不依赖参考图"},
  {"id":"first_frame","role":"continuity","label":"上一段末帧","mode":"missing","reason":"上段尚未生成"}
]}
```

批准的清单原始字节另留 SHA-256，不能为了验过而随手重置。向 CLI 显式提供每个 file 项原文件，不在清单中写私人绝对路径，也不扫描素材目录。可用资产类型：PNG/JPEG/WebP 单帧（每张 ≤20 MiB、≤2400万像素，需 Pillow）；audio 角色仅 PCM WAV，用标准库校验；文件内容、格式及图像解码/音频采样存在可验证，但外观、授权、声音内容、来源、审核人身份没有被验证。其余角色为 character、scene、prop、style、continuity、other。纯文字：清单允许为空，运行不需 Pillow。missing/text_only 的项不能放进某镜要上传的 `refs`。接受末帧接续不能只留一行 ID；需真实导出图、不同章节约束、对应来源与人审，缺少则标记设计接续而非观察接续。

```text
python A assets --manifest 清单.json --manifest-sha256 清单摘要 --file booth=岗亭.png
```

## 二、每次只给一个生成段

输入由本包 `verified_plan.py verify` 成功产生、从外部保存锁定的完整 JSON 报告，不是 prepare 报告。工具核对报告、契约、计划、实际候选稿与清单的字节；verify 报告的外部摘要是信任前提，不认证审稿者、平台或任意重签者。若本项目还没有通过文本审读，继续做草稿/预制作，不能伪造报告硬推。输入 `--clip` 是计划里的 clip_id，不是镜号或中文段标题。

```text
python A pack --contract 契约.json --plan 计划.json --candidate 候选.md --report 已核报告.json --report-sha256 报告摘要 --clip 生成段ID --manifest 清单.json --manifest-sha256 清单摘要 --file booth=岗亭.png --out 单段.zip
python A check --packet 单段.zip --packet-sha256 单段包摘要
```

ZIP 中只复制 `visual.txt`（精确保留 UTF-8、标点、末尾一个 LF），由 `packet.json` 列出的顺序选取 `refs/001.png` 等实际文件。**绝不要把整个 ZIP、packet.json、审查轨或后期音字轨投给模型。** 有图的镜需契约 ID/名称/角色一致；有原始素材摘要则须一致。同一生成段混合多镜时，全段可见的参考图才可随段交付；某图仅第二镜使用会阻断整个包，以免提前泄露。可拆为两个独立生成段并重审，或明确改为纯文本，不要伪造全段引用。音频不作为图片附件。无引用段只含视觉提示和清单元信息。不带入其他片段的素材、原文、审稿人信息、本机路径。包总计 ≤128 MiB，最多126个参考附件。已有输出文件不覆盖；不同候选另建版本。

check 只验证**外部已锁定的包摘要**及结构自洽，不能证明自签包是某项目定稿；项目级的阶段门必须调用 `validate_packet_against_inputs`，从当前冻结契约、提示词、审稿报告及实际素材重建整包再逐字节核对。ZIP 字节中没有认证过的第三方平台证明。

## 三、实际回读、不代为发送

如果环境支持可靠回读，将实际目标输入框或被复制文本的字节、实际附件按顺序保存。依然只在已授权目标和可确认的外发范围内操作。

```text
python A receipt --packet 单段.zip --packet-sha256 单段包摘要 --readback 回读.txt --attachment 回读附件1.png --out 回读记录.json
```

只在回读文件和包完全匹配时记录 LOCAL_READBACK_BYTES_MATCH。平台重编码、换行规整、无法回读或没有上传凭据时不要“修”回读件去凑哈希；记录未知。此命令不能验证回读件真来自平台，相同本地文件也会匹配；既不证明已发送，更不证明已出片。无媒体时生成状态 NOT_RUN。

## 四、收本地回片，再定点返修

```text
python A observe --packet 单段.zip --packet-sha256 单段包摘要 --media 本地回片.mp4 --out 本地观察.json
python A review --packet 单段.zip --packet-sha256 单段包摘要 --media 本地回片.mp4 --observation 本地观察.json --assessment 独立审片记录.json --assessment-sha256 记录摘要 --out 返修票.json
```

observe 使用本地 ffprobe（无则阻断）检查 MP4/MOV 或 WebM/MKV（≤128 MiB）的容器、视频轨、编解码器、尺寸和时长；不把封面算作视频；不逐帧验片，不使用远程 URL。记录两件本地材料在同次检查中关联，**不证明这段媒体由这次提示词或某个模型生成**。若有真实平台工单、来源、参数或费用等，另保留原始证据；不能靠补填字符串提升可信等级。一个段不能代表全片。

独立看过实际片段后记录如下（时码相对这段，不是成片或剧本时码）：

```json
{"schema":"local-scoped-assessment/1","packet_sha256":"包摘要","media_sha256":"回片摘要",
 "observation_sha256":"本地观察记录摘要","reviewer":"实际观察者或来源标识","verdict":"revise",
 "checks":[{"start_ms":200,"end_ms":950,"outcome":"not_met","observation":"举票时纸票离开右手后在下一帧消失。","next_action":"只返修这一段的握持接触，保持机位和另一只手不变。"}]}
```

未能辨认时 `unknown` 并写下一步检查；局部符合时 `met`、`next_action:null`。只有所有列明项均 met 才允许 `accept_scope`，它仅表示记录了该范围的评价，不是全片通过，更不是程序已验证评价的真实性。每次返修新建版本，回到受影响的素材、计划或提示词阶段，重新锁定受影响候选与包；已通过项保留作回归对照。

阶段机提供 `validate_stage_manifest(manifest_bytes, files)`、`validate_packet_against_inputs(packet, verified_report, contract, plan, candidate, manifest, files)` 和 `validate_local_observation(observation, media, packet)` 三个纯本地入口。输入是原始字节，不是随手重序列化的 JSON；files 为 {资产ID:文件字节}。
