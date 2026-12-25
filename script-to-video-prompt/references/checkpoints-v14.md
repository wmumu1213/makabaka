# V1.4 独立检查点

本文件介绍显式 v14 正式工作流。轻量单条提示词可给草稿；不伪称运行或完成以下门禁。已有 v13/legacy 项目保持其明确 profile，不将旧签名复用于新流程。每个检查点独立列状态、理由、证据范围，不把多个布尔值平均成美学分。

## 计划层

| 检查 ID | 输入与核验 | 不能证明 |
|---|---|---|
| source_structure | 契约中冻结原文字面、required 事件、镜号、起止状态、完整时轴 | 完整源义务已人工理解 |
| geometry | 冻结的世界关系、面对/遮挡/接触、比例、代理姿态与所选采样 | 连续画面或真实物理 |
| temporal | 锁定的动作、时点、对白、静默/叠字和相位 | 实际表演、录音、时长 |
| cross_geometry_temporal | 局部静止相位与同世界采样交叉核验 | 未采样帧 |
| identity_routing | 逐镜身份字面、可见性/作用域与编译轨道 | 实体语义或真实可辨 |
| scoped_style | 全片／所在场／段唯一适用风格传递 | 美感、曝光或真实材质 |
| adopted_asset_ids | 已采用文件 ID 精确逐镜范围 | 实图身份、素材授权已验证 |
| blocking_and_scale | 每段／世界设计切片的 SVG+PNG、各镜首尾/声明样点、镜位与实体 | 实景地图、原片或生成图 |
| global_scale | 跨镜全局身份的宽深高与公制/共同相对单位、固定或有源依据的变化、独立比例表 | 相机投影等于物体实际尺寸 |
| aesthetic_intent | 每段六维意图/失败条件、文档精确定位/图像字节或公开引用、实际风格与时间表 | 审美质量、模型输出 |
| transition_plan | 每相邻段独立审阅的连续或切断策略，首段明确无前任 | 真实前段末帧或实际接续成功 |

全门报告：`PLAN_CHECKPOINTS_READY_NOT_RENDERED` 或 `BLOCKED`。单门/选门诊断：`DIAGNOSTIC_ONLY_NOT_RELEASE`，未做项逐个列 `unrun_gate_ids`。任何故障须修正有问题的实际冻结范围和重验，不能改分母或删门。结构/几何“不适用”须由独立源审解释；不适用不是该关系实际通过。

相对尺度不同的世界默认不可横向比较。只有明确声明同一可信共用相对单位与换算、或共用公制且源/设计依据明确，才可比较相关稳定维度：布局原点仍分开。不同世界有意不可比时，`contract.blocking_global_scale_exception` 的 **精确** 字段为 `world_ids`（实际映射的全部世界）、`source_event_ids`（覆盖所有世界相关原稿事件）、`author`、不同的 `reviewer`、具体 `reason`；此独立声明容许有范围不适用，报告 `GLOBAL_COMPARISON_EXPLICITLY_INAPPLICABLE_DECLARATION`，不是世界比例 PASS，不免除已采用身份的真实尺寸关系或逐世界计划图。若同一身份的跨世界尺寸本来需要核对，不能借此例外隐藏它。未知尺度、缺代理、虚假关联应阻塞。参见 [blocking](blocking-v14.md)。

### 独立 CLI

以下 PIN 均用对应文件真实 SHA-256（不是示意字面）。原始文件与冻结契约字面可单查：`python -B scripts/checkpoints.py source --source RAW --source-sha256 PIN --contract CONTRACT --contract-sha256 PIN`；字节和区间匹配仍不代表原稿所有义务已被理解，独立源审与正式 verify 另核。完整计算全部计划门：

```sh
python -B scripts/checkpoints.py plan \
  --contract contract.json --contract-sha256 CONTRACT_PIN \
  --plan plan.json --plan-sha256 PLAN_PIN \
  --style style.json --style-sha256 STYLE_PIN \
  --transition-policy transition.json --transition-policy-sha256 TRANSITION_PIN \
  --aesthetic-intent intent.json --aesthetic-intent-sha256 INTENT_PIN \
  --out-dir NEW_DIRECTORY
```

如确有本地采用的审美文件，逐个附加 `--aesthetic-ref ID=FILE`；与生成模型实际采用素材清单独立。用 `--only geometry`、`--only temporal`、`--only identity_routing`、`--only blocking_and_scale`、`--only global_scale` 等选单项（可重复）。依赖门只计算必要输入，省略无关的 style/transition-policy/aesthetic-intent 文件及相应 pin 也可单独诊断；正式全门则必须全部提供。诊断结果不能送正式 review 或 handoff。输出机器 JSON；`--out-dir` 必须不存在，保存所有本次规划图文件而非平台目标图。

正式使用 `production.py --profile v14`；具体 `shots` 输入与 `review` 回执见[生产契约](production-contract.md)。阶段导出：
```sh
python -B scripts/production.py export PROJECT shots --name checkpoint_report --out plan-checks.json
python -B scripts/production.py status PROJECT
```
从 `active.shots.outputs` 逐项导出 `blocking_map.NAME`，保持哈希与报告一致。不得投喂这些 QA 图给画面模型，图中可显示未来样点和未入镜实体，不能因此提前揭示。

## 审美参考与文字复核

先确认有相关观察依据：获得授权的本地方法文档与原字节定位、真实参考静图及用途，或明示公开方法引用的实际查阅范围。参考资料的引用链接不证明工具读过；字节与定位也不等于人已目视认可。若确实没有参考，说明范围与理由，严格逐段冻结六维文字意图，`reference_status: NOT_CONFIGURED`，不伪造参考。已有审美意图但无图完全不同于没有配置任何意图。阅读 [公开方法来源](method-sources-v14.md)、[美学执行便笺](aesthetic-method-notes.md) 和[审美输入/回执协议](aesthetic-v14.md)；按实际材料改写可观察意图，不复制受保护参考作品。

独立审读须打开实际 visual copy 的每块，按六维给出精确引用及可执行返修，并核对依赖源义务与局部风格。用 `checkpoints.py aesthetic-text` 同上完整计划参数再传 `--candidate ... --candidate-sha256 ... --aesthetic-review ... --aesthetic-review-sha256 ...` 单独检查这份声明；返回仅审美文字声明。正式 `verified_plan.py verify` 同时核源/正文及此独立回执，并重新计算全部门。不能以自己虚构的审查身份替代真实第二角色；文件摘要只防普通误配，不认证身份。

## 真实媒体、末帧和重建

计划接续不需要真实生成；文字项目明确 NOT_RUN。正式接续使用 `asset_handoff_v14.py`，先得到经过文字独审的 packet/2。首段或有源依据、独立认可的切断不带前图。连续后段的交接必须提供实际上一段 packet、确切媒体与局部接受声明、解码出的真实末帧及其回执、复核其接续适用性的独立声明；随后后段包实际携带这张确切 PNG 作为定位参考，而不是使用示意图或声称已上传。逐边重建字节，检查前后包与真实文件。按 [真实接续协议](continuity-v14.md) 操作，并以 `continuity.py --help`、`asset_handoff_v14.py --help` 查询局部真实提取、核验和打包接口。真实提取是本地证据，不是平台已采用的证明；不声称支持模型指定首尾帧的能力。

正式 render 可选；本地导入时如果批量前段与后段都有结果，引用的实际前包/媒体/观察必须与同批前段完全一致；前段仅作为边证据且未被整个批导入时不能说完成全链。未观测段逐个列出。实片画质、构图、光色、表演、接续、美学与声音观察应另由真实看/听的独立角色报告；只有容器 probe、末帧重建、字节一致与实际完整观看不是同一件事。审美实际媒体检查参见 `aesthetic.py --help` 的相应命令；未审为 NOT_ASSESSED。任何“通过”只适用于明确范围。不自动调用平台、生成、上传、付费、配乐或发布。
