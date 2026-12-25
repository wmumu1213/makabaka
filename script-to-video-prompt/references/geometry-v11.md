# V1.1 空间校验核：冻结的几何关系，不是虚构实测三维

默认先建立文字/平面账本。仅当源稿或镜头的关键空间关系涉及有向动作、物体比例、遮挡、接触、通道和接戏而需要验证时，增加以下结构，不默认建模、出图或生成视频。独立锁稿/源审查者判断有没有漏掉必须检验的空间义务；编译者不能自行删掉约束、换容差或把 `required` 改为 false 来过关。纯提示词中的自由散文仍需独立语义审查，几何核不理解中文动作，也不评审任何成片。

## 数据和证据

`validate_geometry(contract_geometry, plan_geometry, shots, events)` 是标准库、确定性、无文件/模型调用的函数；CLI另从顶层冻结剧本契约和镜头计划读取这里的 `geometry` 子对象。原剧本和计划仍通过主校验器锁定。几何子对象版本均为整数 `schema:1`。

- 世界 `worlds` 是以稳定ID为键的对象，每个世界有 `unit`（`m` 或 `relative`）、`revision`、`basis`。同一版本必须共用世界坐标；变化需要源稿事件或确认的新版本。+Z向上；+X、+Y是自选的稳定地面轴，不随摄影机转动，不从单张参考图推断真实尺度。
- 实体 `entities` 以ID为键，`world` 指向上述世界；`size:[x,y,z]` 为**完整**盒体局部三边，或 null 代表未知；`basis`；`anchors` 是命名局部坐标映射（可省略为空，未知值用 null）；`opaque` 是是否属于简化遮挡体的布尔值（未提供/null视为未知）。位置原点是盒体中心，不是脚底；默认正面是局部 +Y。手、把手、枪柄等接触点必须分别声明，不能把躯干中心假冒手。
- `basis` 取 source（源稿明确）、confirmed（经确认）、design（导演/几何代理设计）、unknown（未定）。来源细节另行留在源审查账本。设计的尺寸或位姿可通过设计计算，不能称真实场站实测。世界、参与实体或本条约束基准为 unknown 时不判绿。
- 冻结的 `constraints` 为列表：`id,kind,world,basis,source_event_ids?,selector?,params,required`。源关系 basis=source 须实际引用冻结事件ID（缺引用时 UNVERIFIED）；设计与确认另标。不在源稿中写死未经测量的精确米数。单位或版本冲突属于错误；relative单位只证明相对尺度和关系。
- `plan.geometry.frames` 是列表，每帧 `shot_id,time_ms,world,revision,poses,camera?`。时间是**全片绝对毫秒**，shot.start_ms 是入态，shot.end_ms 是出态（边界样本，不表示实际视频多一帧）；同一镜、世界、时间只能一份。跨剪镜的两个边界可有同一绝对时间。poses 映射实体ID→`{pos:[x,y,z],yaw_deg:角度}`，未知可省略/null，yaw 只支持绕世界+Z旋转，0°朝+Y，90°朝−X。俯仰/滚转物体、关节运动另用预演/实景审查。
- 相机 `camera:{pos,target,up,fov_y,aspect}` 分别为世界位置、注视点、向上参考向量、垂直视场角（度）和宽高比。使用针孔透视相机，归一屏幕x向右增、y向上增，范围各为[-1,1]。相机反向时不能照抄上镜屏幕左右。模型不支持未知焦距/裁切/畸变时，不用此核冒充实拍投影。
- selector 使用 `{shot_id,when}` 或 `{event_id,when}`，两种ID互斥。start/end分别要求精确选定边界；all 至少要求该窗口首尾及所有实际提供的采样；segment 专用于路径，逐对相邻帧扫掠。事件若含于多事件镜，须有完整 event_windows 或对应对白时间窗；跨多镜事件需改以 shot selector，不冒充精确事件时刻。对于静态尺寸可省略 selector，由命名实体在计划中已声明有效位姿的镜头自动建立 shot_ids；若无对应实体姿态，哪怕冻结尺寸自洽也为 UNVERIFIED。若显式选择，则要求所选样本中相关实体都已绑定。跨镜位姿约束直接指定前后镜ID。

## 校验类型和 params

| kind | params | 具体可以判定 |
|---|---|---|
| world_order | a,b,axis=x/y/z,relation=lt/gt,anchor_a?,anchor_b?,margin? | 世界两点沿固定轴严格先后，margin为非负最短分隔；无anchor默认实体中心 |
| screen_order | a,b,axis=x/y,relation=lt/gt,anchor_a?,anchor_b?,margin? | 相机投影在框内的两个采样点的严格先后，margin为归一投影距离，不是米。画面反向是允许的，只要约束匹配 |
| facing | entity,target（实体ID或 `$camera`）,target_anchor?,max_angle_deg | 水平朝向与目标的夹角；没有水平目标方向时未验证，不能证明看对眼睛 |
| size_ratio | a,b,axis_a,axis_b,min,max | 同一世界的两个已知实体局部边长比，无量纲；未知尺寸不通过 |
| size_bounds | entity,axis,min,max | 指定局部边长落在冻结区间（世界单位） |
| visible | entity,anchor,occluders:[id...],expected?（visible默认 / occluded） | 必须在相机前方且在框内；计算该采样点到相机的线段和每个命名不透明偏航盒是否相交。occluders必须显式提供；空数组只说明没有列明遮挡，不能宣称场景无遮挡 |
| contact | a,b,anchor_a,anchor_b,tolerance | 两个明确命名的局部接触锚点经位姿变换后的实际距离≤容差。只是代理点接触，不验证真实手指或抓力 |
| path_clear | entity,obstacles:[id...],clearance? | `when:segment`；按相邻采样位置的线性路径扫掠盒体。只支持方向不变、相互轴向对齐（相对yaw为90°倍数）、已知尺寸及静态障碍；移动/旋转障碍、不对齐、缺采样为 UNVERIFIED。obstacles须显式且非空 |
| pose_continuity | entity,from_shot,to_shot,position_tolerance,yaw_tolerance_deg | 同一冻结世界相邻镜边界的位置与最短旋转角差；仅对明确要求连续的镜头提出此约束，跨日/回忆/省略需要另行批准的跳转 |

可选 `params.unit` 若提供必须与world.unit一致；接触/尺度/路径/世界margin/位移容差为该世界单位；比率无量纲，坚持 relative 不假装真实米数；角度为度，projection margin是归一坐标。尺寸、容差与世界数值由冻结审查确定，不由镜头生成后倒推成源事实。

## 自包含最小原创样例

这里只构造一个两秒的递卡几何代理，世界使用无量纲比例。主验证仍须另有完整源契约；以下顶层对象只供 geometry CLI 测试接口。

`contract.json`：

```json
{"events":[{"id":"handoff"}],"geometry":{"schema":1,
"worlds":{"desk":{"unit":"relative","revision":"R1","basis":"design"}},
"entities":{"actor":{"world":"desk","size":[0.5,0.3,1.7],"basis":"design","anchors":{"palm":[0,0.5,0]},"opaque":true},
"card":{"world":"desk","size":[0.1,0.1,0.01],"basis":"design","anchors":{"edge":[0,0,0]},"opaque":true}},
"constraints":[{"id":"C1","kind":"contact","world":"desk","basis":"source","source_event_ids":["handoff"],"required":true,
"selector":{"shot_id":"S1","when":"end"},"params":{"a":"actor","b":"card","anchor_a":"palm","anchor_b":"edge","tolerance":0.01}}]}}
```

`plan.json`：

```json
{"shots":[{"id":"S1","start_ms":0,"end_ms":2000,"events":["handoff"]}],
"geometry":{"schema":1,"frames":[
{"shot_id":"S1","time_ms":0,"world":"desk","revision":"R1","poses":{"actor":{"pos":[0,0,0],"yaw_deg":-90},"card":{"pos":[0.5,0.4,0],"yaw_deg":0}}},
{"shot_id":"S1","time_ms":2000,"world":"desk","revision":"R1","poses":{"actor":{"pos":[0,0,0],"yaw_deg":-90},"card":{"pos":[0.5,0,0],"yaw_deg":0}}}]}}
```

在授权工作目录运行：`python geometry.py --contract contract.json --plan plan.json`。结果中 C1 计算 PASS；末态把卡片位置改为 [1,0,0]（未接住）应 FAIL；删掉末态帧则 UNVERIFIED。它仍不能证明真实手部接戏；这是独立几何代理控制，不是拍摄完成。

## 报告与限制

每条 `checks[]` ：id/kind/world/world_revision/basis/world_unit/source_event_ids/required/status/reason/shot_ids/evidence。状态只能 PASS、FAIL、UNVERIFIED。报告分项统计，并列 required_unresolved；全局状态为 GEOMETRY_OK_PLAN_ONLY、GEOMETRY_FAIL、GEOMETRY_UNVERIFIED、GEOMETRY_NOT_REQUESTED。最后一种表示没有声明几何任务，绝不是PASS；required义务不得计成通过。CLI 仅 GEOMETRY_OK_PLAN_ONLY 返回0；其他结果返回2。主契约还必须锁定源审查、结构和对应的实际投喂正文。

这里没有真实3D资产、高精度网格、光学反射、骨骼/手指碰撞、材料形变、连通空间求解或生成模型。点可见不等于整个物体、正确脸部/动作可见；未列名障碍不代表不存在；关键帧通过不代表每帧，线性扫掠是代理路径而非物理仿真；未读成片时不能验收姿势/动作/透视/物理真实性。采用多层证据：静态语义→最少相对几何→复杂场景可选白模/动态预演→生成后看片逐帧+独立审查。不要为常规镜头过度工程，也不能把未知项写成成片PASS。
