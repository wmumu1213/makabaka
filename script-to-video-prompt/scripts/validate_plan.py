#!/usr/bin/env python3
"""Deterministic guard for a *reviewed* source contract and structured shot plan.

Legacy compatibility only: no model, network, external assets or rendering. A green result is structural only; use verified_plan.py for pinned independent text review.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

LIMIT = 4 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
KINDS = {"action","reveal","setting","dialogue","subtitle","sound","hold"}
ASSET_ROLES = {"character","scene","prop","style","continuity","audio","other"}
MODES = {"onscreen","offscreen","voiceover"}
CONTRACT_MODES = MODES | {"diegetic"}
AUDIO_POLICIES = {"silent","no_dialogue","as_script"}
MOVEMENT = {"active","static","freeze"}
class Invalid(ValueError): pass

def require(ok, message):
    if not ok: raise Invalid(message)

def pairs(xs):
    out={}
    for k,v in xs:
        require(k not in out, f"duplicate JSON field: {k}")
        out[k]=v
    return out

def load(path):
    raw=path.read_bytes()
    require(len(raw)<=LIMIT, f"file exceeds {LIMIT} bytes")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(Invalid("invalid JSON number"))),raw

def sha(raw): return hashlib.sha256(raw).hexdigest()
def strval(x, label, empty=False):
    require(type(x) is str and (empty or bool(x.strip())), f"{label}: expected text")
    return x

def idx(x,label):
    require(type(x) is str and ID.fullmatch(x) is not None, f"{label}: invalid id")
    return x

def intv(x,label,minimum=0):
    require(type(x) is int and x>=minimum,f"{label}: expected integer >= {minimum}")
    return x

def table(x,label,limit=1500):
    require(type(x) is list and len(x)<=limit, f"{label}: expected bounded list")
    require(all(type(z) is dict for z in x),f"{label}: entries must be objects")
    return x

def fmap(x,label):
    require(type(x) is dict, f"{label}: expected state map")
    for k,v in x.items(): idx(k,label); strval(v,f"{label}.{k}")
    return x

def lookup(rows,label):
    d={}
    for r in rows:
        k=idx(r.get("id"),label)
        require(k not in d, f"duplicate {label} {k}")
        d[k]=r
    return d

def contract_of(c, source):
    require(type(c) is dict and c.get("schema")=="script-video-contract/1","invalid contract schema")
    script=strval(c.get("source_text"),"source_text")
    require(c.get("source_sha256")==sha(script.encode("utf-8")), "source text digest mismatch")
    if source is not None:
        require(source.read_bytes()==script.encode("utf-8"),"external source differs (use exact UTF-8 text, no normalization)")
    duration=c.get("duration_ms")
    if duration is not None:intv(duration,"duration_ms",1)
    if c.get("max_clips") is not None:intv(c["max_clips"],"max_clips",1)
    blocked=c.get("blockers",[])
    require(type(blocked) is list and all(type(x) is str and x.strip() for x in blocked),"blockers must be text list")
    require(not blocked,"contract has unresolved hard blockers: "+"; ".join(blocked))
    scenes=lookup(table(c.get("scenes"),"scenes"),"scene id")
    require(bool(scenes),"no scenes")
    for sid,s in scenes.items():
        d=s.get("duration_ms")
        if d is not None:intv(d,f"{sid}.duration_ms",1)
        initial=fmap(s.get("initial_state"),f"{sid}.initial_state")
        final=fmap(s.get("final_state"),f"{sid}.final_state")
        require(set(final)==set(initial),f"{sid}: final state keys differ")
        require(s.get("audio_policy","as_script") in AUDIO_POLICIES,f"{sid}: invalid audio policy")
        if "revision" in s:strval(s["revision"],f"{sid}.revision")
    events=lookup(table(c.get("events"),"events"),"event id")
    require(bool(events),"no source events")
    scene_ord={sid:i for i,sid in enumerate(scenes)}
    event_scene_pos=-1
    predecessor_ids=set()
    for eid,e in events.items():
        require(e.get("scene") in scenes,f"{eid}: unknown scene")
        require(scene_ord[e["scene"]]>=event_scene_pos,f"{eid}: contract scene order reversed")
        event_scene_pos=scene_ord[e["scene"]]
        require(e.get("kind") in KINDS,f"{eid}: unknown kind")
        span=e.get("span"); require(type(span) is list and len(span)==2,f"{eid}: invalid span")
        a,b=(intv(span[0],f"{eid}.start"),intv(span[1],f"{eid}.end"))
        require(a<b<=len(script) and script[a:b]==e.get("quote"),f"{eid}: source anchor mismatch")
        require(type(e.get("required",True)) is bool and type(e.get("terminal",False)) is bool,f"{eid}: invalid event flags")
        if "min_ms" in e:intv(e["min_ms"],f"{eid}.min_ms",1)
        if "parallel_group" in e:idx(e["parallel_group"],f"{eid}.parallel_group")
        after=e.get("after",[])
        require(type(after) is list and all(type(x) is str for x in after) and len(set(after))==len(after) and all(x in predecessor_ids for x in after),f"{eid}: after must name distinct preceding contract events")
        predecessor_ids.add(eid)
        if "window_ms" in e:
            w=e["window_ms"];require(type(w) is list and len(w)==2 and intv(w[0],eid)<intv(w[1],eid),f"{eid}: invalid window")
        changes=e.get("changes",{});require(type(changes) is dict,f"{eid}: invalid changes")
        for k,pair in changes.items():
            require(k in scenes[e["scene"]]["initial_state"] and type(pair) is list and len(pair)==2,f"{eid}: invalid change key/pair")
            strval(pair[0],eid);strval(pair[1],eid);require(pair[0]!=pair[1],f"{eid}: no-op locked change")
        if e["kind"]=="dialogue":
            strval(e.get("speaker"),f"{eid}.speaker")
            t=strval(e.get("text"),f"{eid}.text")
            require(t in e["quote"],f"{eid}: dialogue not literally in source")
            require(e.get("mode") in CONTRACT_MODES and not changes,f"{eid}: dialogue mode/change invalid (separate state-change event)")
            require(scenes[e["scene"]].get("audio_policy","as_script")=="as_script",f"{eid}: dialogue contradicts locked audio policy")
        if e["kind"]=="subtitle":
            t=strval(e.get("text"),f"{eid}.text")
            require(t in e["quote"],f"{eid}: subtitle not literal")
        if e["kind"]=="hold":require(e.get("hold_type") in {"static","freeze"},f"{eid}: invalid hold type")
        if e["kind"]=="sound":require(scenes[e["scene"]].get("audio_policy","as_script")!="silent",f"{eid}: sound contradicts silence")
    assets=lookup(table(c.get("assets",[]),"assets"),"asset id")
    for aid,a in assets.items():
        require(a.get("status") in {"available","missing","unknown"} and a.get("role") in ASSET_ROLES,f"{aid}: invalid status/role")
        strval(a.get("label"),f"{aid}.label")
        if "revision" in a:strval(a["revision"],f"{aid}.revision")
        if a.get("origin")=="accepted_observed_frame":
            require(a["role"]=="continuity" and a["status"]=="available" and re.fullmatch(r"[0-9a-f]{64}",a.get("sha256","")) is not None,f"{aid}: observed reference needs available continuity frame digest")
            fmap(a.get("observed_state"),f"{aid}.observed_state")
    engine=c.get("engine",{"name":"generic","max_clip_ms":None})
    require(type(engine) is dict,"engine must be object")
    strval(engine.get("name"),"engine.name")
    cap=engine.get("max_clip_ms")
    if cap is not None:
        intv(cap,"max_clip_ms",1);strval(engine.get("limit_source"),"engine.limit_source (verified or user imposed)")
    return scenes,events,assets,engine

def validate(c, raw, p, pinned, source=None):
    require(re.fullmatch(r"[0-9a-f]{64}",pinned or "") is not None and sha(raw)==pinned,"frozen contract digest mismatch")
    require(type(p) is dict and p.get("schema")=="script-video-plan/1" and p.get("contract_sha256")==pinned,"plan must bind frozen contract")
    scenes,events,assets,engine=contract_of(c,source)
    shots=table(p.get("shots"),"shots")
    require(bool(shots),"no shots")
    lookup(shots,"shot id")
    seen={}; ordered=[]; spoken={}; spoken_ms={}; timed_parts=set(); untimed_parts=set(); event_times={}; event_untimed=set(); subtitles={}; scene_seen=[]; prev_scene=None; prev_state=None
    scene_ms={sid:0 for sid in scenes}; clip_ms={}; closed_clips=set(); prev_clip=None; end=0; previous_shot=None; last_spoken_eid=None; review_missing=[]; observed_claims=[]
    for s in shots:
        sid=s["id"]; scene=s.get("scene"); require(scene in scenes,f"{sid}: unknown scene")
        start=intv(s.get("start_ms"),f"{sid}.start"); stop=intv(s.get("end_ms"),f"{sid}.end",1)
        require(start==end and stop>start,f"{sid}: gap/overlap/nonpositive duration")
        end=stop;duration=stop-start;scene_ms[scene]+=duration
        clip=idx(s.get("clip_id"),f"{sid}.clip_id")
        if clip!=prev_clip:
            require(clip not in closed_clips,f"{sid}: noncontiguous clip")
            if prev_clip is not None:closed_clips.add(prev_clip)
        elif prev_scene is not None:require(scene==prev_scene,f"{sid}: cross-scene clip not supported; split generation units")
        clip_ms[clip]=clip_ms.get(clip,0)+duration;prev_clip=clip
        sin=fmap(s.get("state_in"),f"{sid}.state_in");sout=fmap(s.get("state_out"),f"{sid}.state_out")
        if scene!=prev_scene:
            if prev_scene is not None:
                require(prev_state==scenes[prev_scene].get("final_state",scenes[prev_scene]["initial_state"]),f"{prev_scene}: final locked state mismatch")
            require(scene not in scene_seen,f"{sid}: scene revisited; use explicit separately locked scene id")
            scene_seen.append(scene)
            require(sin==scenes[scene]["initial_state"],f"{sid}: scene initial state mismatch")
        else:require(sin==prev_state,f"{sid}: inter-shot state discontinuity")
        prev_scene=scene
        for key in ("visual","continuity_note"):
            strval(s.get(key),f"{sid}.{key}")
        strval(s.get("audio"),f"{sid}.audio",empty=True)
        policy=scenes[scene].get("audio_policy","as_script")
        if policy=="silent":require(s["audio"] in ("","无声") and not s.get("spoken",[]),f"{sid}: full silence violated")
        camera=s.get("camera");require(type(camera) is dict,f"{sid}: require camera")
        for k in ("framing","position","looking","movement"):strval(camera.get(k),f"{sid}.camera.{k}")
        require(s.get("motion") in MOVEMENT,f"{sid}: invalid motion")
        refs=s.get("refs",[]);require(type(refs) is list and all(type(r) is str for r in refs) and len(set(refs))==len(refs),f"{sid}: invalid refs")
        require(all(r in assets and assets[r]["status"]=="available" for r in refs),f"{sid}: unavailable/unknown reference binding")
        if "revision" in scenes[scene]:
            require(s.get("scene_revision")==scenes[scene]["revision"],f"{sid}: scene revision drift")
            for ref in refs:
                aa=assets[ref]
                if aa["role"]=="scene":require(aa.get("revision")==scenes[scene]["revision"],f"{sid}: scene reference revision mismatch")
        handoff=s.get("handoff",{"mode":"planned"})
        require(type(handoff) is dict and handoff.get("mode") in {"planned","observed"},f"{sid}: invalid handoff")
        if handoff["mode"]=="observed":
            ref=handoff.get("asset_id")
            require(ref in refs and assets[ref].get("origin")=="accepted_observed_frame",f"{sid}: observed handoff needs registered accepted real frame")
            require(assets[ref]["observed_state"]==sin,f"{sid}: observed frame state contradicts locked start")
            observed_claims.append(sid)
        else:require("asset_id" not in handoff,f"{sid}: planned handoff must not masquerade as real frame")
        rview=s.get("review")
        if rview is None:review_missing.append(sid)
        else:
            require(type(rview) is dict,f"{sid}: invalid review")
            for k in ("read_before","visible_evidence","read_after","shot_reason"):strval(rview.get(k),f"{sid}.review.{k}")
        ids=s.get("events")
        require(type(ids) is list and ids and all(type(i) is str for i in ids) and len(set(ids))==len(ids),f"{sid}: require ordered source events")
        current=dict(sin)
        winds={};prior_windows=[]
        for w in table(s.get("event_windows",[]),f"{sid}.event_windows"):
            eid=w.get("event_id");require(eid in ids and eid in events and events[eid]["kind"]!="dialogue" and eid not in winds,f"{sid}: invalid event window")
            a0=intv(w.get("start_ms"),eid);b0=intv(w.get("end_ms"),eid)
            require(start<=a0<b0<=stop,f"{eid}: event window outside shot")
            winds[eid]=(a0,b0)
        for eid in ids:
            if eid in winds:
                a0,b0=winds[eid]
                for old,aa,bb in prior_windows:
                    same_parallel=events[eid].get("parallel_group") and events[eid].get("parallel_group")==events[old].get("parallel_group")
                    require(a0>=aa and (a0>=bb or same_parallel),f"{eid}: explicit sequential windows overlap/out of order")
                prior_windows.append((eid,a0,b0))
        for eid in ids:
            require(eid in events and events[eid]["scene"]==scene,f"{sid}: invalid source event {eid}")
            e=events[eid]
            if eid not in seen:ordered.append(eid);seen[eid]=[]
            else:require(e["kind"]=="dialogue" and seen[eid][-1]==previous_shot,f"{sid}: duplicate/noncontiguous event {eid}")
            seen[eid].append(sid)
            if e.get("terminal"):require(s is shots[-1] and all(events[i]["kind"] in {"subtitle","dialogue","sound","hold"} for i in ids[ids.index(eid)+1:]),f"{eid}: terminal event must be final (parallel sound/subtitle permitted)")
            if e["kind"]!="dialogue":
                if eid in winds or e["kind"]=="hold" or len(ids)==1:
                    a0,b0=winds.get(eid,(start,stop));event_times.setdefault(eid,[]).append((a0,b0))
                    if "window_ms" in e:
                        a,b=e["window_ms"];require(a<=a0<b0<=b,f"{eid}: outside locked window")
                else:
                    event_untimed.add(eid);require("window_ms" not in e,f"{eid}: locked window needs an explicit event window in multi-event shot")
            if e["kind"]!="dialogue" and "min_ms" in e:
                require(eid in winds or e["kind"]=="hold" or len(ids)==1,f"{eid}: explicit event window required in multi-event shot")
                a0,b0=winds.get(eid,(start,stop));require(b0-a0>=e["min_ms"],f"{eid}: insufficient duration")
            if e["kind"]=="hold":
                local_hold = eid in winds and winds[eid] != (start, stop)
                if local_hold and s["motion"] == "active":
                    # A continuous take may contain a timed pause or frozen-image phase.
                    # Keep its editorial shot intact; action in the other phases must be
                    # explicitly timed and cannot overlap this hold. Independent audio
                    # or captions may legitimately continue.
                    require(not e.get("changes"), f"{eid}: state change during local hold")
                    ha,hb = winds[eid]
                    for other in ids:
                        if other==eid or events[other]["kind"] in {"subtitle","dialogue","sound"}:continue
                        require(other in winds, f"{other}: visual event requires explicit window beside local hold")
                        oa,ob=winds[other]
                        require(ob<=ha or hb<=oa, f"{other}: visual event overlaps local hold {eid}")
                else:
                    require(s["motion"]==e["hold_type"] and all(events[i]["kind"] in {"hold","subtitle","dialogue","sound"} for i in ids),f"{eid}: dedicated whole-shot hold required (local hold requires explicit visual windows)")
            for key,(before,after) in e.get("changes",{}).items():
                require(current.get(key)==before,f"{eid}: impossible pre-state {key}")
                current[key]=after
        require(current==sout,f"{sid}: locked state changed without source event")
        if s["motion"]=="freeze":require(all(events[i]["kind"] in {"hold","subtitle","dialogue","sound"} for i in ids) and sin==sout,f"{sid}: motion/state change during freeze")
        prev_state=sout
        rows=table(s.get("spoken",[]),f"{sid}.spoken")
        inshot=[]; audio_cursor=start
        for d in rows:
            eid=d.get("event_id");require(eid in ids and events[eid]["kind"]=="dialogue",f"{sid}: invented dialogue")
            e=events[eid]; mode=d.get("mode"); allowed={"onscreen","offscreen"} if e["mode"]=="diegetic" else {e["mode"]}
            require(d.get("speaker")==e["speaker"] and mode in allowed,f"{eid}: speaker/voice source drift")
            if "start_ms" in d or "end_ms" in d:
                t0=intv(d.get("start_ms"),f"{eid}.spoken start");t1=intv(d.get("end_ms"),f"{eid}.spoken end")
                require(start<=audio_cursor<=t0<t1<=stop,f"{eid}: utterance outside shot or overlaps prior utterance")
                spoken_ms[eid]=spoken_ms.get(eid,0)+t1-t0;timed_parts.add(eid);audio_cursor=t1
                event_times.setdefault(eid,[]).append((t0,t1))
                if "window_ms" in e:
                    a,b=e["window_ms"];require(a<=t0<t1<=b,f"{eid}: utterance outside locked window")
            else:
                untimed_parts.add(eid);event_untimed.add(eid);require("window_ms" not in e,f"{eid}: locked dialogue window requires explicit utterance timing")
            require(eid not in spoken or last_spoken_eid==eid,f"{eid}: interrupted/reordered dialogue")
            spoken.setdefault(eid,[]).append(strval(d.get("text"),f"{eid}.text",empty=False));last_spoken_eid=eid
            inshot.append(eid)
        require(inshot==[i for i in ids if events[i]["kind"]=="dialogue"],f"{sid}: dialogue event/order/text parts mismatch")
        captions=table(s.get("subtitles",[]),f"{sid}.subtitles")
        capids=[]
        for d in captions:
            eid=d.get("event_id");require(eid in ids and events[eid]["kind"]=="subtitle" and d.get("text")==events[eid]["text"],f"{sid}: invented/changed subtitle")
            require(eid not in subtitles,f"{eid}: duplicated subtitle");subtitles[eid]=d["text"];capids.append(eid)
        require(capids==[i for i in ids if events[i]["kind"]=="subtitle"],f"{sid}: subtitle coverage mismatch")
        previous_shot=sid
    require(scene_seen==list(scenes),"scene coverage/order mismatch")
    require(prev_state==scenes[prev_scene].get("final_state",scenes[prev_scene]["initial_state"]),"final locked state mismatch")
    require(ordered==[eid for eid in events if eid in seen],"source event/reveal order drift")
    missing=[eid for eid,e in events.items() if e.get("required",True) and eid not in seen]
    require(not missing,"uncovered required events: "+", ".join(missing))
    for eid,e in events.items():
        if e["kind"]=="dialogue" and eid in seen:
            require("".join(spoken.get(eid,[]))==e["text"],f"{eid}: dialogue altered/omitted/duplicated")
            if "min_ms" in e:
                require(eid not in untimed_parts and spoken_ms.get(eid,0)>=e["min_ms"],f"{eid}: missing explicit/insufficient planned utterance windows")
    # One shared time axis: spoken parts and non-dialogue windows must agree with source order.
    # Incomplete timing is reported; hard dependencies cannot be certified without complete windows.
    bounds={eid:(min(a for a,b in spans),max(b for a,b in spans))
            for eid,spans in event_times.items() if eid not in event_untimed}
    previous=[]
    for eid in ordered:
        e=events[eid]
        for before in e.get("after",[]):
            require(before in bounds and eid in bounds,f"{eid}: explicit after dependency {before} requires complete planned windows")
            require(bounds[before][1]<=bounds[eid][0],f"{eid}: begins before {before} completes")
        if eid in bounds:
            a0,b0=bounds[eid]
            for other in previous:
                a1,b1=bounds[other]
                same_parallel=e.get("parallel_group") and e.get("parallel_group")==events[other].get("parallel_group")
                require(a0>=a1 and (a0>=b1 or same_parallel),f"{eid}: planned serial order/overlap with {other}")
            previous.append(eid)
    if c.get("duration_ms") is not None:require(end==c["duration_ms"],"total duration mismatch")
    for sid,s in scenes.items():
        if s.get("duration_ms") is not None:require(scene_ms[sid]==s["duration_ms"],f"{sid}: scene duration mismatch")
    if c.get("max_clips") is not None:require(len(clip_ms)<=c["max_clips"],"plan exceeds locked clip count budget")
    if engine.get("max_clip_ms") is not None:
        require(all(d<=engine["max_clip_ms"] for d in clip_ms.values()),"generation clip exceeds locked limit")
    return {"status":"STRUCTURE_OK_NOT_RENDERED","geometry_status":"NOT_RUN","temporal_status":"NOT_RUN","text_review_status":"NOT_RUN","rendered_video_status":"NOT_RUN","shots":len(shots),"clips":len(clip_ms),"duration_ms":end,
            "required_events":sum(bool(e.get("required",True)) for e in events.values()),
            "covered_required_events":sum(bool(events[i].get("required",True)) for i in seen),
            "locked_dialogue_events":len(spoken),"dialogue_timing_status":"UNMEASURED_WINDOW_ESTIMATE" if spoken else "NO_DIALOGUE",
            "untimed_dialogue_events":sorted(untimed_parts),"events_without_complete_windows":[i for i in ordered if i not in bounds],"source_cross_checked":source is not None,
            "engine_limit":"LOCKED" if engine.get("max_clip_ms") is not None else "UNVERIFIED_OR_UNSPECIFIED",
            "shots_missing_human_review_fields":review_missing,"observed_handoff_claims_structurally_bound_not_inspected":observed_claims,
            "missing_assets":[{"id":aid,"role":a["role"],"label":a["label"],"status":a["status"]} for aid,a in assets.items() if a["status"]!="available"]}

def tm(ms): return f"{ms//60000:02d}:{(ms//1000)%60:02d}.{ms%1000:03d}"
def render(c,p,r):
    a={x["id"]:x for x in c.get("assets",[])}
    scenes={x["id"]:x for x in c["scenes"]}
    lines=["# 视频提示词（legacy 结构草稿，未经过 V1.1 独立正文审读，未渲染）",f"总时长 {r['duration_ms']/1000:g}s；{r['shots']}镜 / {r['clips']}生成段；引擎：{c.get('engine',{}).get('name','generic')}。",
           "时长限制："+r["engine_limit"],"## 每段独立投喂正文"]
    clips={}
    for s in p["shots"]:clips.setdefault(s["clip_id"],[]).append(s)
    for cid,shots in clips.items():
        offset=shots[0]["start_ms"]
        lines.extend(["",f"### 生成段 {cid}｜成片 {tm(offset)}–{tm(shots[-1]['end_ms'])}", ""])
        body=[]
        for s in shots:
            cam=s["camera"]; refs="、".join(f"{a[x]['label']}（{a[x]['role']}）" for x in s.get("refs",[])) or "仅文本描述；不引用未提供附件"
            body.extend([f"【{tm(s['start_ms']-offset)}–{tm(s['end_ms']-offset)}｜{(s['end_ms']-s['start_ms'])/1000:g}s】",
                f"参考资产：{refs}。",f"画面：{s['visual']}",f"摄影机：{cam['framing']}；{cam['position']}；看向{cam['looking']}；{cam['movement']}。",
                "全片段此镜无声。" if scenes[s["scene"]].get("audio_policy")=="silent" else f"声音：{s['audio']}" ,
                f"结束接续：{s['continuity_note']}"])
            for d in s.get("spoken",[]):
                timing=f"（段内{tm(d['start_ms']-offset)}–{tm(d['end_ms']-offset)}）" if "start_ms" in d else ""
                body.append(f"原对白（{d['speaker']} / {d['mode']}）{timing}：{d['text']}")
            if s["motion"]=="freeze":body.append("画面定格，不生成新的角色或摄影机运动。")
            elif s["motion"]=="static":body.append("保持画面静止状态。")
            body.append("")
        # Fences longer than any embedded run: the source could contain literal backticks.
        full="\n".join(body).rstrip()
        fence="`"*max(3, max((len(x)+1 for x in re.findall(r"`+",full)),default=3))
        lines.extend([fence+"text",full,fence])
    lines.extend(["","## 剪辑/连续性审阅表（不送模型）"])
    for s in p["shots"]:
        lines.append(f"- {s['id']} {tm(s['start_ms'])}–{tm(s['end_ms'])}；事件 {', '.join(s['events'])}；锁定状态 {json.dumps(s['state_in'],ensure_ascii=False)} → {json.dumps(s['state_out'],ensure_ascii=False)}。")
        lines.append("  - 接续依据："+("已登记接受的实际帧（字节/画面须独审）" if s.get("handoff",{}).get("mode")=="observed" else "预计计划，未验证真实末态"))
        if "review" in s:
            b=s["review"];lines.append(f"  - 读前：{b['read_before']}；证据：{b['visible_evidence']}；读后：{b['read_after']}；镜头理由：{b['shot_reason']}。")
        for d in s.get("subtitles",[]):lines.append(f"  - 原字幕：{d['text']}（后期精确叠加为默认，不假设模型可靠拼字）")
    lines.extend(["","## 待补资产"])
    if r["missing_assets"]:
        lines.extend(f"- {x['id']}｜{x['label']}（{x['role']}，{x['status']}）" for x in r["missing_assets"])
    else:lines.append("- 无已登记缺失资产（不代表外部模型已接收）。")
    lines.append("\n校验仅为结构/字面/连续状态，不证明源契约提取完整、视觉语义正确、模型已生成或美感验收。对白时长为计划窗，未试听。")
    return "\n".join(lines)+"\n"

def main():
    pa=argparse.ArgumentParser(description=__doc__)
    pa.add_argument("action",choices=["validate","render"])
    pa.add_argument("--contract",required=True,type=Path);pa.add_argument("--plan",required=True,type=Path)
    pa.add_argument("--contract-sha256",required=True);pa.add_argument("--source",type=Path)
    pa.add_argument("--out",type=Path,help="render output, refuse overwrite")
    args=pa.parse_args()
    try:
        c,raw=load(args.contract);p,_=load(args.plan)
        r=validate(c,raw,p,args.contract_sha256,args.source)
        if args.action=="render":
            require(args.out is not None,"render requires --out")
            with args.out.open("x",encoding="utf-8") as f:f.write(render(c,p,r))
        print(json.dumps(r,ensure_ascii=False,indent=2));return 0
    except (Invalid,ValueError,TypeError,KeyError,OSError) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"geometry_status":"NOT_RUN","temporal_status":"NOT_RUN","text_review_status":"NOT_RUN","rendered_video_status":"NOT_RUN"},ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
