# V1.4：实际逐生成段站位图、全局比例账本

**站位图是一份设计工件，不是生成器已接收的附件、真实场景测量或成片截图。** 只从冻结原稿、采用的空间世界和正式镜头计划中的已知坐标出图。PNG 是真实可打开的本地平面图；SVG 是同步可缩放的来源图。两者均为 QA 工件，不自动进入画面模型正文、资产投喂清单或后期音轨。若用户之后授权上传，仍须单独核对平台输入类型、该图是否适合投喂及揭示提前暴露风险。

## 1. 源审核阶段冻结的范围

先由读过原文和真实场景素材的独立审查者确认世界单位、边界、角色、环境锚点、尺寸、动作、镜号和全局身份关系；作者不得以已生成候选倒推范围。冻结前景/环境主体的集合；未在该镜头采用的实体不能凭名称或模型猜测成为已知。geometry 世界与帧继续使用已有契约。

```json
{
  "blocking_scope": {
    "S1": {"day": ["boat_day", "wall"]},
    "S2": {"night": ["boat_night", "lamp"]}
  },
  "blocking_global_entities": {
    "boat": {"members": ["boat_day", "boat_night"], "basis": "design", "policy": "fixed", "dimensions": [1, 2, 1]},
    "wall": {"members": ["wall"], "basis": "design", "policy": "fixed", "dimensions": [3, 1, 2]},
    "lamp": {"members": ["lamp"], "basis": "design", "policy": "fixed", "dimensions": [1, 1, 2]}
  }
}
```

这是合成示例，不是任何真船尺寸。顶层 `blocking_scope` 是 shot ID→world ID→必需在站位图内规划的实体 ID 列表（可以显式空，例如只有一台固定摄影机的空场）；完全未知/无世界必须保留 UNVERIFIED。每个已采用世界至少有首尾边界采样，已采用实体应有已知位置、尺寸、yaw 及该镜完整相机姿态。若实际有更多采样，全部呈现（资源上限时拒绝、拆包，不能偷偷跳帧）。额外实际已声明的世界/实体不会被猜成必需；图上非采用对象灰色显示，未采用世界让该镜未验证。未知实体基础不画坐标；已知中心但未知尺寸/yaw 用明显空心位置点，不能绘制猜测外框。

实体在 geometry 是局部世界中的登记项，`blocking_global_entities` 才明确全片哪些登记是同一真实/拟定对象。必须覆盖所有已采用世界中的**必需实体**；每个登记最多属于一个全局身份。固定策略锁定局部 x/y/z 三完整盒体边长在共同基准中的值；数值未知可填 null，但保持 UNVERIFIED。不同对象共同比例计算相同轴边长的比率；没有共同单位就不能假称有全局比率。全局同名不自动等同身份，评审必须核对身份对应和尺寸所指。

- 米世界统一使用每米同一图幅比例，但不擅自假设原点、朝向、空间相连或实测。geometry basis=design 的尺寸即使写 m 仍只是采用设计。
- 相对世界默认仅在本世界/版本内部可比。不同 relative 世界若有**确实采用**的共同单位转换，需冻结 `blocking_world_scales`。例如：
```json
{"blocking_world_scales":{
 "day":{"common_unit":"set-scale","factor":2,"basis":"design","reason":"一日间相对单位等于两个采用共同单位"},
 "night":{"common_unit":"set-scale","factor":1,"basis":"design","reason":"夜间一相对单位等于一个采用共同单位"}
}}
```
只接受 source / confirmed / design 的明确共同相对单位命名、正比例因子和理由。不将相对尺自动转换为米。跨世界同一实体尺寸如不相容，机器给出 MISMATCH 或 UNVERIFIED。真实剧情或明确设计允许改变比例（如纸张展开/收拢）时，用 `policy:"intentional_change"`，以 `member_dimensions` 对各已登记实体精确冻结共同尺寸，提供非空 `source_event_ids` 和 `reason`，不冒用“固定比例”。独立审核者复核原因是否适用、局部 xyz 轴是否对应以及每个真实素材是否支持关系。

## 2. 可打开的实际图与边界

每个 clip、涉及的世界及所有绝对成片时间采样生成 PNG 与 SVG。每页最多 18 个小图；单图以 X→右、Y→上标示世界平面、实体盒体脚印与局部 +Y 朝向、相机位置和目标、图中比例尺、可计算的中心距离（全部已采用实体中心距离在 JSON，图内前二个）。各镜共享该世界/共同单位的相同比例；原点独立，不将画面左右等同世界方向。每段没有几何的情况也有真实空白说明图，并如实记录缺项。图上一像素以下的采用脚印明确未验证可读性。没有位置的环境锚点不造位置；原文必须出现但被 scope 漏掉，仍须独立源审发现，程序不能自行知道原文义务。

另一个全局比例视图按共同单位组真实绘制各已采用实体的 X 宽/Z 高轮廓和 Y 深数值；同组统一比例尺，固定同一身份的不同世界版本并列，异常改型醒目标识。图中列位置只是独立比较栏而非故事世界位置；不进行跨组/不同未知相对单位的视觉比较，报告也不凭图推断空间。该图亦是 QA-only。

PNG 使用实际 Pillow 库，缺库则 SVG 仍存在、PNG 明示未知，而非造假图。字节绑定到当前 Pillow/生成环境；移机后不同 PNG 编码不沿用旧 pin。任何图不能证明完整外观、真实角色身份、全片连续轨迹或实际可拍性。站位图会包含剧情尚未揭示的 QA 对象，禁止自动送模型。

## 3. 程序接口

`blocking.build_blocking_packet(contract,plan,geometry_report=None)` 返回 `(report,maps)`。调用者先完成本来的源/结构冻结；模块独立重算 geometry_report，若调用者提供的报告不一致则拒绝。maps 是 basename→精确 PNG/SVG 字节；报告逐 clip 有 scene、shot IDs、世界/版本、样本、已知和缺失事实、文件关联、对应 SHA256 及全局比例与尺寸表（全局比较图另列于 `global_proportions.artifacts`；`map_count` 仅统计逐段 PNG、`artifact_count` 统计逐段和全局的所有格式）。全局相对世界不能互相换算时，报告明确 `PER_WORLD_ONLY_NO_CROSS_WORLD_SCALE`，如递归身份跨过不可比世界则顶层 UNVERIFIED。每个地图的像素/比例绑定原 geometry、采用范围、时码与 roster、共同尺寸声明。

- `BLOCKING_CONFIGURED_PLAN_ONLY`：声明范围可配置；仍需独立原文/实际图审查。
- `BLOCKING_UNVERIFIED`：缺失/未知/不具共同基准，工件如实导出，不能称已配置完整。
- `BLOCKING_INVALID`：冻结的已知尺寸明确冲突；不得解释为仅未知。有非法 schema、错世界版本或伪造 geometry report 时抛出异常。
- `validate_blocking_packet(contract,plan,report,maps,geometry_report=None)`：重算全报告和全部实际图字节；改一处图、换镜、漏图、改变已编入世界几何，即使另签摘要也不接受。此函数返回真实配置状态，不把 unknown 变成 pass。

直接本地试验：
```sh
python -B scripts/blocking.py --contract contract.json --plan plan.json --out NEW_DIRECTORY
```
程序设置输出新目录、不覆盖；结果状态非通过则 CLI exit 2。真正工作流应在 shots 阶段由原生工具生成/冻结图和报告，prompts/review 重新绑定、核对真实文件。不声称阶段机或平台功能已完成，仅以实际集成版本测试为准。
