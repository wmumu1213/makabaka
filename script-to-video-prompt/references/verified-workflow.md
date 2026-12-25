# V1.1：同一事实→计划计算→正文→独立审读

## 为什么增加门禁

V1.0 只证已冻结事件 ID、文字与字符串状态链，不证原稿义务提取完整，也不证实际投喂文案与这些状态吻合。例如账本登记合同从车窗外敲两下，视觉文本改成“没有车窗或合同”仍可结构通过。自由画面、声音、接续、摄影机文案不能获得机器计算的背书。片尾无对白与自由声音栏的新旁白也可能冲突。

V1.1 的范围不是自动理解剧本或保证生成视频。保留必要的电影表现，不靠删除一切文案假装安全；把审查对象变成**实际将投喂的候选文件字节**，并把结构、计划空间几何、计划时间/声轨、独立正文审读、真成片分别报告。

## 1. 锁原稿、适用范围与义务

先依据原始剧本/确认场景列出硬义务。导演设计须标为设计，未确定量记 unknown；不将估值冒充原文。旧 `script-video-contract/1` 和 `script-video-plan/1` 仍可用，新增必要时才建的 geometry、temporal 扩展；参见[几何义务](geometry-v11.md)和[时序义务](temporal-v11.md)的格式/示例。可选 `contract.render_terms` 为实体 ID 到编译器受控普通名词 token 的冻结映射，不猜角色姓名、不接受自由指令（例如 gate、person、door、box、vehicle、cup、phone、screen 等；完整枚举见 compiler.py 的 _TERMS）；未知实体可以用稳定编号，保留必要自由导演描述由独立审读。稳定 ID 或审阅轨中的别名不能假定生成模型看到了；若未提供可信、可辨识的 render_terms/身份描述映射，独立文本审查必须核对实际投喂正文中的称呼能否唯一关联正确人物/物体，否则保持未验证或退回。该工具尚不机械验证自由角色名与匿名 ID 的语义同一性。空间敏感镜头优先补坐标系、地图版本、实体比例、世界中方向、摄影机投影、视线/遮挡、动作接触/路径和跨镜接续，不能仅锁一句“车在正确位置”。模型无适用量或连续世界前提时标不足，不猜。简单独立提示词只给草稿，可不建全场3D。

独立源审查者从原稿（而不是计划摘要）核对事件和每个必要几何/时序义务。外部保存源契约与 source-review 原始文件的 SHA256，计划作者不得自行重定分母、改必需标志、编造来自独立审查的摘要。来源若是改编简报，必须保存原稿与简报两份字节。source-review JSON 例（hash替换为确切原始文件SHA256）：

```json
{
  "schema": "script-video-source-review/1",
  "source_kind": "original",
  "source_sha256": "<source file digest>",
  "original_source_sha256": "<same digest, or original screenplay separately>",
  "contract_sha256": "<frozen raw contract digest>",
  "required_event_ids": ["e1"],
  "required_geometry_ids": [],
  "required_temporal_ids": [],
  "source_coverage": "reviewed",
  "geometry_coverage": "not_applicable",
  "temporal_coverage": "not_applicable",
  "scope_note": "独立核对哪一份原稿及哪些硬约束；为什么本例不依赖额外几何和时序谓词",
  "unresolved": []
}
```

- `source_kind`: original 或 derived。derived 必须另外传 `--original-source`。
- 三个 ID 数组必须与冻结 contract 的 required 项逐项完全一致；不得选 optional 替代 required。几何/时序每条约束必须显式布尔 required。
- source_coverage 为 reviewed 或 incomplete；geometry_coverage / temporal_coverage 分别可为 required、not_applicable、unknown。required 需要至少一条必需约束；not_applicable 不可隐藏任何必需约束。unknown 或 unresolved 不能放行。
- 指明本案具体的适用范围和不适用理由，不把未建模却相关的约束伪装成不适用。
- 工具核对文件/声明/义务 ID 的绑定；不认证审查者、无法推断审查者是否真实读过原稿或识别所有遗漏。独立审查必须来自实际流程。

## 2. 编译候选而非授予通过

```sh
python -B scripts/verified_plan.py prepare --contract contract.json --plan plan.json --source screenplay.txt --contract-sha256 CONTRACT_PIN --source-review source-review.json --source-review-sha256 SOURCE_REVIEW_PIN --out candidate.md --report preflight.json
```

如用派生 brief，`--source brief.txt --original-source screenplay.txt`。缺源审查时可同时省略 source-review 两个参数，候选仍是 DRAFT_UNVERIFIED。prepare 不覆盖既有文件。输出候选需亲自审看；返回0只代表准备命令完成，**不是**正文已审读。

报告状态：

- BLOCKED：结构/冻结/明确约束失败等阻塞（无效输入可能不生成候选）。
- DRAFT_UNVERIFIED：已知范围的证据缺、源审查未知、必要模型未知等。
- DRAFT_AWAITING_TEXT_REVIEW：冻结范围内必要机械检查满足，尚无独立实际正文接受。
- TEXT_REVIEWED_NOT_RENDERED：仅由 verify 返回；冻结文本确有外部接受声明且本地绑定/必要检查通过。仍非模型可拍性、美感、物理真实性、音频试听或成片验收。

独立时序/空间局部静止相位还要对账：当 actor 有明确的实体 ID，或 camera 有同世界计划相机姿态，只采用该镜已冻结必需且通过的几何义务所绑定的、非 unknown 依据的同一世界版本（相机必须有唯一映射，不能借另一未关联或未知世界的相机冒认）；检查同镜静止窗首尾和内部已声明关键帧（位置数值容差 1e-6 世界单位、朝向 1e-4 度）；只比较对应主体，不禁止无关背景动作或摄像机移动。缺映射、缺关键帧或姿态未知单列 UNVERIFIED；若已纳入几何计划且必需相位证据缺则阻止正文放行。普通不做几何的短镜可保留文字/时序审读，几何静止仍未验证；图像定格属于画面/剪辑相位，不等于整个世界停止运动。

镜头投喂的注意边界：场地中登记物体的位置不等于该镜应出镜；全局比例、世界空间关系、跨镜、路径及镜外物件可保留在场地/资产 QA 审阅轨（不送画面生成模型），不能为解释账本将后续才揭露或镜外实体写进画面。仅由同镜同适用关键帧的必要可见性义务支撑共显时，编译器才将相应关系写进画面轨；设计尺寸/相对单位不得声称真实实测比例。独立审读者须核实际画面段与QA轨怎样落实硬义务。

逐项检查机器报告的证据和 scope；不把 optional 或不适用算成必需通过。修改计划重新编译，即使只修一个镜头，也要更新项目层面的实际整份正文审读 binding。文件冻结复验不代表所有外部资产都已被模型接收。

## 3. 独立检查实际候选全文、再锁审读

独立审查者须打开实际 candidate.md 中逐段投喂正文，并对照原稿和必要空间、时间/音轨、编译事实、素材与引擎未验证项。不是只比较 ledger、摘要或读检查计数。检查自由视觉和接续不与计算冲突、没有身份/剧情/对白/事件漂移、没有凭空添加音乐/素材、字面精确文字后期化、计划音轨和真实音频区分。若不认可或未检查，不能提供 accepted。

独立审查者将 preflight.json 的完整 binding 对象原样复制到单独的 text-review.json；另外填：

```json
{
  "schema": "script-video-text-review/1",
  "binding": {},
  "status": "accepted",
  "scope_note": "具体审查员已对照原资料与实际候选，记录范围和残余仅成片可测的风险",
  "observed_checks": [
    "source_obligations", "actual_prompt_bytes", "spatial_and_continuity",
    "audio_dialogue_timing", "no_new_facts", "engine_and_missing_assets"
  ],
  "unresolved": []
}
```

上面 binding 的 {} 是占位，必须替换成完整真实对象；不允许同一作者伪装独立评审。已知必要语义问题或未核项应写入 unresolved 并令 status=rejected。独立保存本文件实际 SHA256。这个摘要只是外部审查者的明确声明，不是数字签名或工具自行得出的语义真值。

```sh
python -B scripts/verified_plan.py verify --contract contract.json --plan plan.json --source screenplay.txt --contract-sha256 CONTRACT_PIN --source-review source-review.json --source-review-sha256 SOURCE_REVIEW_PIN --prompt candidate.md --text-review text-review.json --text-review-sha256 TEXT_REVIEW_PIN
```

本地重新执行全部检查并用同一编译器重算终稿；候选 Markdown 的**精确 UTF-8 字节**、源/计划/契约/源审查及每种确定性报告、编译器与验证器代码文件的摘要都要与独立 review binding 匹配。不要把自由文案另行复制/美化成未审过的正文。因传输改变换行、手工修改、换引擎描述、修改必要约束状态都需要复验。通过后原文件不变，不重新渲染另一份。任何必要几何/时序项未过、未知、无结果，或源审查不完整，均不能授予 TEXT_REVIEWED_NOT_RENDERED。

`validate_plan.py` 是旧结构兼容入口；其绿状态不是本门禁。只有真实生成后的帧/视频/音轨、独立观察以及导演/用户验收，才能报告对应真实结果。不得把计划中的坐标、动作轨迹、音效资产 ID 或时序长度冒充已生成影像或已播放实测。
