"""V1.4: local shot/segment blocking diagrams; design evidence, never pixel/physical proof.

Independent frozen contract scope (shot -> world -> required entity IDs), exact
world/revision and geometry, no invented pose, dimension, camera or cross-world
conversion. Deterministic SVG QA maps are never passed to the image model.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from itertools import combinations
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from geometry import Geometry, validate_geometry, rot, Invalid, Unknown, ident

SCHEMA="script-video-blocking-map/1"
SCOPE="Design / declared sample evidence only; not measured dimensions, continuous positioning, generated pixels, lighting, asset identity or platform readiness. QA only."
STATUS_OK="BLOCKING_CONFIGURED_PLAN_ONLY"
STATUS_UNKNOWN="BLOCKING_UNVERIFIED"
STATUS_INVALID="BLOCKING_INVALID"
MAX_PANELS=1600
PANELS_PER_IMAGE=18
MAX_POINTS=100000
MAX_PAIR_REPORTS=30000
MAX_ARTIFACT_BYTES=8*1024*1024
MAX_TOTAL_ARTIFACT_BYTES=64*1024*1024
PANEL_W=580
PANEL_H=440
PLOT_W=500
PLOT_H=340
PLOT_LEFT=40
PLOT_TOP=62

def _need(ok, msg):
    if not ok: raise ValueError(msg)

def _raw(v):
    return (json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def _sha(b):
    return hashlib.sha256(b).hexdigest()

def _digest(v):
    return _sha(_raw(v))

def _str(v):
    # Do not permit XML control chars or markup injection through arbitrary revision strings.
    return escape("".join(ch if (ord(ch)>=32 and ord(ch) not in (0xfffe,0xffff) and not 0xd800<=ord(ch)<=0xdfff) else "?" for ch in str(v)[:300]))

def _f(x):
    _need(math.isfinite(x),"non-finite projected value")
    # Fixed decimal output, no locale or DOM interpolation.
    return format(0.0 if abs(x)<0.0000005 else x,".6f").rstrip("0").rstrip(".") or "0"

def _number(x):
    return type(x) in (int,float) and math.isfinite(x)

def _vec(v):
    return type(v) is list and len(v)==3 and all(_number(x) for x in v)

def _validated_geometry(contract,plan,supplied):
    gg=contract.get("geometry")
    pg=plan.get("geometry")
    expected=validate_geometry(gg,pg,plan["shots"],contract["events"])
    if supplied is not None: _need(_raw(supplied)==_raw(expected),"geometry report does not match independent recomputation")
    _need(expected["status"]!="GEOMETRY_FAIL","invalid geometry: "+str(expected.get("checks",[])[:1]))
    if gg is None:
        _need(pg is None,"plan geometry has no contract")
        return None,expected
    g=Geometry(gg,pg,plan["shots"],contract["events"])
    return g,expected

def _scope(contract,shots,g):
    # No inferred claim of completeness from whatever poses were supplied.
    adopted=contract.get("blocking_scope")
    if adopted is None:return {},False
    _need(type(adopted) is dict,"blocking_scope must map shot IDs to world objects")
    ids={s["id"] for s in shots}
    _need(set(adopted)<=ids,"blocking_scope contains unknown shot ID")
    for sid,worlds in adopted.items():
        _need(type(worlds) is dict and worlds,"blocking_scope."+sid+" requires nonempty world mapping")
        for wid,enti in worlds.items():
            _need(g is not None and wid in g.worlds,"blocking_scope."+sid+" unknown world "+str(wid))
            _need(type(enti) is list and len(enti)==len(set(enti)) and all(type(x) is str for x in enti),
                  "blocking_scope."+sid+" duplicate/invalid entity ID(s)")
            _need(all(eid in g.entities and g.entities[eid]["world"]==wid for eid in enti),
                  "blocking_scope."+sid+" entity not in adopted world")
    return {sid:{wid:sorted(enti) for wid,enti in sorted(worlds.items())} for sid,worlds in sorted(adopted.items())},True

def _world_bases(contract,worlds):
    """A relative world is comparable only to itself unless a conversion was actually frozen."""
    conversion=contract.get("blocking_world_scales",{})
    _need(type(conversion) is dict,"blocking_world_scales must be an object")
    bases={}
    for wid,r in conversion.items():
        _need(wid in worlds and worlds[wid]["unit"]=="relative","blocking_world_scales must refer to a declared relative world")
        _need(type(r) is dict and set(r)=={"common_unit","factor","basis","reason"},"invalid common relative-world scale declaration")
        ident(r["common_unit"],"common unit ID")
        _need(r["common_unit"] not in ("m","relative") and _number(r["factor"]) and 1e-9<=r["factor"]<=1e9 and r["basis"] in ("source","confirmed","design") and type(r["reason"]) is str and r["reason"].strip(),"invalid relative-world conversion factor or basis")
    for wid,w in sorted(worlds.items()):
        conv=conversion.get(wid)
        if w["basis"]=="unknown":
            bases[wid]=dict(group=None,unit=w["unit"],factor=None,basis="unknown")
        elif w["unit"]=="m":
            bases[wid]=dict(group="metric:m",unit="m",factor=1.0,basis=w["basis"])
        elif conv:
            bases[wid]=dict(group="shared-relative:"+conv["common_unit"],unit=conv["common_unit"],factor=conv["factor"],basis=conv["basis"],reason=conv["reason"])
        else:
            bases[wid]=dict(group="relative-world:"+wid,unit="relative:"+wid,factor=1.0,basis=w["basis"])
    return bases

def _positive_size(v):
    return _vec(v) and all(0<x<=1e12 for x in v)

def _dimension_report(contract,g,scope,bases):
    """Global recurring-identity roster and declared dimension ratios; no alias guessing."""
    required={eid for worlds in scope.values() for es in worlds.values() for eid in es}
    # Any explicitly mapped entity may be tracked, but all required ones must be declared.
    adopted=contract.get("blocking_global_entities")
    issues=[]; identities=[]; ratios=[]; covered=set(); mismatch=False
    if adopted is None:
        return dict(status="GLOBAL_PROPORTIONS_UNVERIFIED",identities=[],pair_ratios=[],issues=["no independently adopted global identity/dimension roster"],
                    basis="Source/confirmed/design declared dimensions, no measured size or inferred aliases.")
    _need(type(adopted) is dict,"blocking_global_entities must be an object")
    events={v["id"] for v in contract["events"]}
    for name,rec in sorted(adopted.items()):
        ident(name,"global identity")
        _need(type(rec) is dict and rec.get("policy") in ("fixed","intentional_change") and rec.get("basis") in ("source","confirmed","design","unknown"),"invalid global identity declaration: "+name)
        fixed=rec["policy"]=="fixed"
        fields={"members","basis","policy","dimensions"} if fixed else {"members","basis","policy","member_dimensions","source_event_ids","reason"}
        _need(set(rec)==fields,"unexpected/missing global identity fields: "+name)
        es=rec["members"]
        _need(type(es) is list and bool(es) and all(type(e) is str for e in es) and len(set(es))==len(es),"invalid global identity members: "+name)
        _need(g is not None and set(es)<=set(g.entities),"unknown global identity member: "+name)
        _need(not (set(es)&covered),"global entity occurrence belongs to more than one identity")
        covered.update(es)
        if fixed:
            dims=rec["dimensions"]
            _need(dims is None or _positive_size(dims),"invalid adopted dimensions: "+name)
        else:
            declared=rec["member_dimensions"];src=rec["source_event_ids"]
            _need(type(declared) is dict and set(declared)==set(es) and all(v is None or _positive_size(v) for v in declared.values()),"invalid intentional dimension member roster: "+name)
            _need(type(src) is list and bool(src) and len(set(src))==len(src) and all(i in events for i in src) and type(rec["reason"]) is str and rec["reason"].strip(),"intentional dimension change requires source-linked rationale: "+name)
        members=[];problems=[];groups=set()
        for eid in sorted(es):
            entity=g.entities[eid];wid=entity["world"];base=bases[wid];dim=entity.get("size")
            actual=None;expected=rec["dimensions"] if fixed else rec["member_dimensions"][eid]
            if base["group"] is not None:groups.add(base["group"])
            if entity["basis"]=="unknown" or dim is None or base["factor"] is None:
                problems.append(eid+": unknown dimensions, basis, or world conversion")
            else:
                actual=[x*base["factor"] for x in dim]
            if expected is None:problems.append(eid+": common expected dimensions unknown")
            members.append(dict(entity_id=eid,world_id=wid,world_revision=g.worlds[wid]["revision"],local_dimensions=dim if entity["basis"]!="unknown" else None,common_dimensions=actual,declared_dimensions=expected,common_group=base["group"]))
        if rec["basis"]=="unknown":problems.append("global identity basis unknown")
        if len(groups)!=1:problems.append("unrelated world scale bases; cannot compare dimensions")
        # Only compare homologous dimensions on the same declared unit basis.
        if len(groups)==1 and rec["basis"]!="unknown":
            for m in members:
                actual,expected=m["common_dimensions"],m["declared_dimensions"]
                if actual is not None and expected is not None and not all(math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-10) for a,b in zip(actual,expected)):
                    problems.append(m["entity_id"]+": adopted common dimensions mismatch")
        local_mismatch=any("adopted common dimensions mismatch" in x for x in problems);mismatch=mismatch or local_mismatch
        row=dict(global_entity_id=name,policy=rec["policy"],basis=rec["basis"],status="GLOBAL_ENTITY_DIMENSIONS_MISMATCH" if local_mismatch else "GLOBAL_ENTITY_DIMENSIONS_MATCH_PLAN_ONLY" if not problems else "GLOBAL_ENTITY_DIMENSIONS_UNVERIFIED",common_group=next(iter(groups)) if len(groups)==1 else None,members=members,issues=problems)
        if not fixed:row.update(source_event_ids=rec["source_event_ids"],reason=rec["reason"])
        identities.append(row)
        issues.extend(name+": "+v for v in problems)
    absent=sorted(required-covered)
    issues.extend("required entity occurrence absent from global identity roster: "+e for e in absent)
    # Pair ratios are computed for all adopted independent fixed objects sharing
    # a comparable group. For changed objects, the individual occurrence ratios
    # remain derivable from member dimensions but never invent a single invariant.
    for a,b in combinations(identities,2):
        if a["common_group"] is None or a["common_group"]!=b["common_group"] or a["policy"]!="fixed" or b["policy"]!="fixed" or a["issues"] or b["issues"]:continue
        da=a["members"][0]["declared_dimensions"];db=b["members"][0]["declared_dimensions"]
        ratios.append(dict(a=a["global_entity_id"],b=b["global_entity_id"],common_group=a["common_group"],xyz_size_ratio=[x/y for x,y in zip(da,db)],status="DECLARED_FIXED_SIZE_RATIO_PLAN_ONLY"))
        _need(len(ratios)<=MAX_PAIR_REPORTS,"global pair ratio resource limit; split project")
    return dict(status="GLOBAL_PROPORTIONS_MISMATCH" if mismatch else "GLOBAL_PROPORTIONS_UNVERIFIED" if issues else "GLOBAL_PROPORTIONS_MATCH_PLAN_ONLY" if identities else "GLOBAL_PROPORTIONS_NO_ENTITIES_DECLARED",identities=identities,pair_ratios=ratios,issues=issues,
                basis="Declared identity membership and dimensions on frozen common basis; inferred cross-world aliases or metric conversion forbidden. Independent source reviewer must establish true common identity and homology.")

def _corners(size,pos,yaw):
    sx,sy,_=size
    x,y,z=pos
    return [[x+dx,y+dy] for dx,dy,_ in (rot((a,b,0),yaw) for a,b in [(-sx/2,-sy/2),(sx/2,-sy/2),(sx/2,sy/2),(-sx/2,sy/2)])]

def _panel(g,sid,wid,t,frame,required,scope_defined):
    shot=g.s[sid] if g else None
    missing=[]; boxes=[]; camera=None; omitted=[]
    if frame is None:
        return dict(shot_id=sid,world_id=wid,time_ms=t,present=False,entities=[],camera=None,missing=["missing required boundary frame"],out_of_scope=[],status=STATUS_UNKNOWN)
    w=g.worlds[wid]
    if w["basis"]=="unknown":
        return dict(shot_id=sid,world_id=wid,time_ms=t,present=True,entities=[],camera=None,missing=["world basis unknown; coordinates withheld"],out_of_scope=[],status=STATUS_UNKNOWN)
    poses=frame.get("poses",{})
    if not scope_defined:missing.append("shot has no independently adopted blocking scope")
    for eid in sorted(set(required)|set(poses)):
        env=g.entities[eid]; pos=None; dims=None; yaw=None; corners=None; req=eid in required
        if env["basis"]=="unknown":
            if req:missing.append(eid+": unknown entity basis")
            omitted.append(eid+": unknown entity basis; coordinates withheld")
            continue
        r=poses.get(eid)
        if r is None or not _vec(r.get("pos")) or not set(r)<={"pos","yaw_deg"}:
            if req: missing.append(eid+": position unknown or unsupported pose")
            omitted.append(eid+": no trusted drawable pose")
            continue
        pos=r["pos"]
        dims=env.get("size")
        yaw=r.get("yaw_deg")
        if dims is not None and _number(yaw):
            corners=_corners(dims,pos,yaw)
        else:
            if req:
                if dims is None:missing.append(eid+": dimensions unknown")
                if not _number(yaw):missing.append(eid+": yaw unknown")
        boxes.append(dict(entity_id=eid,basis=env["basis"],required=req,owned=scope_defined and req,position=pos,size=dims,yaw_deg=yaw,footprint=corners))
    cam=frame.get("camera")
    try:
        g.camera(frame)  # verifies explicit complete camera pose/intrinsics before drawing
        if cam:
            camera={k:cam[k] for k in ("pos","target","up","fov_y","aspect")}
    except (Invalid,Unknown):
        # Even known camera center is not invented, but no complete camera = no inferred framing.
        if cam and _vec(cam.get("pos")):
            camera={"pos":cam["pos"],"target":cam.get("target") if _vec(cam.get("target")) else None,"partial":True}
        missing.append("camera pose/intrinsics incomplete or unsupported")
    # Distances below are from declared centers; not anchor gaps or collision evidence.
    distances=[]
    for a,b in combinations((e for e in boxes if e["owned"]),2):
        p,q=a["position"],b["position"]
        distances.append({"a":a["entity_id"],"b":b["entity_id"],"horizontal_center_distance":math.hypot(p[0]-q[0],p[1]-q[1]),"xyz_center_distance":math.dist(p,q)})
        _need(len(distances)<=MAX_PAIR_REPORTS,"map distance resource limit; split scope")
    return dict(shot_id=sid,world_id=wid,time_ms=t,present=True,entities=boxes,camera=camera,missing=sorted(set(missing)),out_of_scope=omitted,center_distances=distances,status=STATUS_UNKNOWN if missing else STATUS_OK)

def _bounds(panel_list):
    # All clips in one world use identical extents; no fictional origin required.
    xy=[]
    for p in panel_list:
        for box in p["entities"]:
            xy.extend(box["footprint"] or [box["position"][:2]])
        if p["camera"]:
            for k in ("pos","target"):
                if p["camera"].get(k) is not None:xy.append(p["camera"][k][:2])
    if not xy:return None
    _need(len(xy)<=MAX_POINTS,"too many geometry map points")
    return [min(p[0] for p in xy),min(p[1] for p in xy),max(p[0] for p in xy),max(p[1] for p in xy)]

def _scale_table(worlds,panels,bases):
    raw={}
    for wid in sorted(worlds):
        w=worlds[wid]; extent=_bounds(panels[wid]) if w["basis"]!="unknown" else None
        xspan=extent[2]-extent[0] if extent else None
        yspan=extent[3]-extent[1] if extent else None
        # A single point gives no data-derived nonzero scale; never invent one.
        scale=(min(PLOT_W*.88/xspan if xspan>0 else math.inf, PLOT_H*.88/yspan if yspan>0 else math.inf)
               if extent is not None and max(xspan,yspan)>0 else None)
        if scale is not None and (not math.isfinite(scale) or scale<=0):scale=None
        raw[wid]={"unit":w["unit"],"revision":w["revision"],"basis":w["basis"],"extent_xy":extent,"candidate_scale":scale}
    groups=defaultdict(list)
    for wid,v in raw.items():
        base=bases[wid]
        if base["group"] is not None and v["candidate_scale"] is not None:groups[base["group"]].append(v["candidate_scale"]/base["factor"])
    commons={key:min(x) for key,x in groups.items()}
    for wid,v in raw.items():
        candidate=v.pop("candidate_scale");base=bases[wid];factor=base["factor"]
        common=commons.get(base["group"])
        v["pixels_per_unit"]=common*factor if candidate is not None and common is not None else None
        v["common_group"]=base["group"]
        v["common_unit"]=base["unit"]
        v["local_units_to_common_factor"]=factor
        v["svg_units_per_common_unit"]=common
        v["conversion_basis"]=base["basis"]
        v["comparison_scope"]="same declared unit group; independent coordinates. No comparison to outside group."
        v["status"]="SCALE_DECLARED_PLAN_ONLY" if v["pixels_per_unit"] is not None else "SCALE_UNVERIFIED"
    return raw,commons

def _view(v,x,y):
    a,b,c,d=v["extent_xy"];s=v["pixels_per_unit"]
    return PLOT_LEFT+PLOT_W/2+(x-(a+c)/2)*s,PLOT_TOP+PLOT_H/2-(y-(b+d)/2)*s

def _texts(lines,x,y,text,color="#344155",size=12):
    lines.append(f'<text x="{_f(x)}" y="{_f(y)}" fill="{color}" font-size="{size}">{_str(text)}</text>')

def _svg_panel(panel,scale,index,n,clip):
    lines=[f'<g transform="translate(0 {index*PANEL_H})">','<rect x="0" y="0" width="580" height="440" fill="#fff" stroke="#bbc9d4"/>']
    _texts(lines,12,20,f'{clip} | shot {panel["shot_id"]} | film {panel["time_ms"]} ms | {panel["world_id"] or "UNCONFIGURED WORLD"}',size=13)
    _texts(lines,12,40, f'{panel["status"]} | sampled design (not actual footage)',color="#536473",size=11)
    _texts(lines,12,54, "Blue=adopted; grey dash=extra; circle=partial position; orange=camera/target",size=9)
    lines.append(f'<rect x="{PLOT_LEFT}" y="{PLOT_TOP}" width="{PLOT_W}" height="{PLOT_H}" fill="#f7fafc" stroke="#aab9c4"/>')
    if scale and scale["pixels_per_unit"] is not None:
        _texts(lines,PLOT_LEFT+6,PLOT_TOP+15,'+Y up / +X right; world coordinates, NOT frame or screen',size=10)
        for box in panel["entities"]:
            eid=box["entity_id"];p=_view(scale,*box["position"][:2]);pts=box["footprint"]
            style=('#0b65ae' if box["owned"] else '#657786')
            if pts:
                v=' '.join(','.join(_f(k) for k in _view(scale,*s)) for s in pts)
                lines.append(f'<polygon points="{v}" fill="#d8e6f2" stroke="{style}" stroke-width="1.6"'+(' stroke-dasharray="4 3"' if not box["owned"] else '')+'/>')
                yaw=box["yaw_deg"];d=rot((0,box["size"][1]/2,0),yaw)
                aim=_view(scale,box["position"][0]+d[0],box["position"][1]+d[1])
                lines.append(f'<line x1="{_f(p[0])}" y1="{_f(p[1])}" x2="{_f(aim[0])}" y2="{_f(aim[1])}" stroke="{style}" stroke-width="2"/>')
            else:
                lines.append(f'<circle cx="{_f(p[0])}" cy="{_f(p[1])}" r="4" fill="none" stroke="{style}"/>')
            _texts(lines,p[0]+5,p[1]-5,eid+(' [partial]' if not pts else ''),color=style,size=11)
        cam=panel["camera"]
        if cam:
            a=_view(scale,*cam["pos"][:2])
            lines.append(f'<circle cx="{_f(a[0])}" cy="{_f(a[1])}" r="4" fill="#d06a39"/>')
            _texts(lines,a[0]+5,a[1]-5,'camera center'+(' (partial)' if cam.get("partial") else ''),color="#93512e",size=11)
            if cam.get("target") is not None:
                b=_view(scale,*cam["target"][:2])
                lines.append(f'<line x1="{_f(a[0])}" y1="{_f(a[1])}" x2="{_f(b[0])}" y2="{_f(b[1])}" stroke="#d06a39" stroke-width="2" stroke-dasharray="5 4"/>')
                lines.append(f'<circle cx="{_f(b[0])}" cy="{_f(b[1])}" r="3" fill="#d06a39"/>')
        # Scale bar lengths and distances are calculations from declared sample coordinates.
        want=100/scale["pixels_per_unit"]
        pow10=10**math.floor(math.log10(want))
        nice=max(x*pow10 for x in (1,2,5) if x*pow10<=want)
        bar=nice*scale["pixels_per_unit"];x,y=PLOT_LEFT+12,PLOT_TOP+PLOT_H-12
        lines.append(f'<path d="M {_f(x)} {_f(y-4)} v 8 M {_f(x)} {_f(y)} h {_f(bar)} M {_f(x+bar)} {_f(y-4)} v 8" fill="none" stroke="#172735" stroke-width="1.5"/>')
        _texts(lines,x+bar+5,y+3,f'{nice:.6g} {scale["unit"]} (declared units)',size=10)
        ds=panel.get("center_distances",[])
        if ds:
            labels="; ".join(f'{a["a"]}↔{a["b"]}={a["horizontal_center_distance"]:.5g}' for a in ds[:2])
            _texts(lines,42,405, "XY center d: "+labels+(" (+ manifest)" if len(ds)>2 else ""),size=9)
        _texts(lines,42,417,f'scale = {scale["pixels_per_unit"]:.6g} SVG units/{scale["unit"]} ; relative/metric as registered. rev {scale["revision"]}',size=10)
    else:
        _texts(lines,75,198,"UNVERIFIED / no trustworthy scale or geometry for this sample",color="#a23b2a",size=13)
    if panel["missing"]:
        _texts(lines,12,433, f'Missing: {len(panel["missing"])} item(s); consult manifest for full reasons.',color="#a23b2a",size=10)
    elif not panel["entities"]:
        _texts(lines,12,433,"Empty explicitly adopted required entity set; no actor inferred.",size=10)
    lines.append('</g>')
    return "".join(lines)

def _svg(clip,panels,scale,binding):
    height=max(1,len(panels))*PANEL_H
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{PANEL_W}" height="{height}" viewBox="0 0 {PANEL_W} {height}" font-family="sans-serif">']
    lines.append(f'<desc>{_str(SCOPE)} map-binding {binding}</desc>')
    for i,p in enumerate(panels):lines.append(_svg_panel(p,scale,i,len(panels),clip))
    lines.append('</svg>')
    b=("\n".join(lines)+"\n").encode()
    _need(len(b)<=MAX_ARTIFACT_BYTES,"blocking SVG exceeds per-file resource limit")
    return b

def _png(clip,panels,scale,binding):
    """Rasterize the same geometry directly, never interpret untrusted SVG as code."""
    from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
    im=Image.new("RGB",(PANEL_W,len(panels)*PANEL_H),"white")
    d=ImageDraw.Draw(im);font=ImageFont.load_default()
    def ascii_text(v):return str(v).encode("ascii","replace").decode()[:180]
    def text(x,y,v,col="#344155"):d.text((round(x),round(y)),ascii_text(v),fill=col,font=font)
    def at(p,off):return (round(p[0]),round(p[1]+off))
    for i,p in enumerate(panels):
        off=i*PANEL_H
        d.rectangle((0,off,PANEL_W-1,off+PANEL_H-1),outline="#bbc9d4")
        text(10,off+7,f'{clip} | shot {p["shot_id"]} | film {p["time_ms"]} ms | {p["world_id"] or "WORLD UNKNOWN"}')
        text(10,off+25,p["status"]+" - sampled design, not footage")
        text(10,off+43,"Blue=adopted; grey=extra; hollow=partial; orange=camera/target")
        d.rectangle((PLOT_LEFT,off+PLOT_TOP,PLOT_LEFT+PLOT_W,off+PLOT_TOP+PLOT_H),fill="#f7fafc",outline="#aab9c4")
        if scale is None or scale["pixels_per_unit"] is None:
            text(70,off+186,"UNVERIFIED: no trustworthy scale/geometry","#a23b2a")
        else:
            text(PLOT_LEFT+5,off+PLOT_TOP+5,"+Y up; +X right; WORLD coordinates, not screen")
            for box in p["entities"]:
                col="#0b65ae" if box["owned"] else "#657786";pts=box["footprint"];xy=at(_view(scale,*box["position"][:2]),off)
                if pts:
                    d.polygon([at(_view(scale,*v),off) for v in pts],fill="#d8e6f2",outline=col,width=2)
                    q=rot((0,box["size"][1]/2,0),box["yaw_deg"])
                    aim=at(_view(scale,box["position"][0]+q[0],box["position"][1]+q[1]),off);d.line((xy,aim),fill=col,width=2)
                else:
                    d.ellipse((xy[0]-4,xy[1]-4,xy[0]+4,xy[1]+4),outline=col,width=1)
                text(xy[0]+5,xy[1]-13,box["entity_id"]+(" [partial]" if not pts else ""),col)
            cam=p["camera"]
            if cam:
                a=at(_view(scale,*cam["pos"][:2]),off);d.ellipse((a[0]-4,a[1]-4,a[0]+4,a[1]+4),fill="#d06a39")
                text(a[0]+5,a[1]-13,"camera"+(" partial" if cam.get("partial") else ""),"#93512e")
                if cam.get("target") is not None:
                    b=at(_view(scale,*cam["target"][:2]),off)
                    d.line((a,b),fill="#d06a39",width=2);d.ellipse((b[0]-3,b[1]-3,b[0]+3,b[1]+3),fill="#d06a39")
            want=100/scale["pixels_per_unit"];p10=10**math.floor(math.log10(want))
            nice=max(v*p10 for v in (1,2,5) if v*p10<=want);bar=round(nice*scale["pixels_per_unit"]);x,y=PLOT_LEFT+12,off+PLOT_TOP+PLOT_H-12
            d.line((x,y,x+bar,y),fill="#172735",width=2);d.line((x,y-4,x,y+4),fill="#172735",width=2);d.line((x+bar,y-4,x+bar,y+4),fill="#172735",width=2)
            text(x+bar+5,y-8,f'{nice:.5g} {scale["unit"]} declared units')
            ds=p.get("center_distances",[])
            if ds:text(42,off+403,"XY center d: "+"; ".join(f'{a["a"]}-{a["b"]}={a["horizontal_center_distance"]:.5g}' for a in ds[:2]))
            text(42,off+416,f'scale={scale["pixels_per_unit"]:.6g} diagram units/{scale["unit"]}; rev {scale["revision"]}')
        if p["missing"]:text(12,off+428,f'Missing {len(p["missing"])} item(s): see manifest','#a23b2a')
    meta=PngImagePlugin.PngInfo();meta.add_text("BlockingBinding",binding);meta.add_text("EvidenceScope",SCOPE)
    b=BytesIO();im.save(b,format="PNG",compress_level=7,pnginfo=meta);raw=b.getvalue()
    _need(len(raw)<=MAX_ARTIFACT_BYTES,"blocking PNG exceeds per-file resource limit")
    return raw

def _global_comparison(dimensions,bases,binding,raster_engine):
    """Draw true X/Z dimension comparison, separate groups. Layout columns are not world positions."""
    groups=defaultdict(list)
    for identity in dimensions["identities"]:
        for member in identity["members"]:
            # Unknown or incomparable dimensions stay explicitly separate.
            group=member["common_group"] or "unknown"
            row={"global_entity_id":identity["global_entity_id"],"entity_id":member["entity_id"],
                 "world_id":member["world_id"],"dimensions":member["common_dimensions"],
                 "status":identity["status"],"policy":identity["policy"],"basis":identity["basis"]}
            groups[group].append(row)
    if not groups:groups["unknown"]=[]
    all_maps={};artifacts=[];width,height=900,430;per=5;column=width/per;baseline=300
    for gi,(group,rows) in enumerate(sorted(groups.items()),1):
        values=[r["dimensions"] for r in rows if r["dimensions"] is not None]
        # Same visual ratio for this entire comparison group across every page.
        mx=max((d[0] for d in values),default=None);mz=max((d[2] for d in values),default=None)
        scale=min((column-35)/mx,180/mz) if mx and mz else None
        for page,first in enumerate(range(0,max(1,len(rows)),per),1):
            piece=rows[first:first+per];title=f'Global dimensions | {group} | page {page}'
            legend="Local X width / local Z height; Y depth in label; same declared-unit scale. Columns NOT world positions."
            lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="sans-serif">',f'<desc>{_str(SCOPE)} dimension comparison / map-binding {binding}</desc>',f'<rect width="{width}" height="{height}" fill="#f7fafc"/>']
            _texts(lines,15,24,title,size=15);_texts(lines,15,43,legend,size=12);_texts(lines,15,60,"DESIGN / ADOPTED DIMENSIONS ONLY; separate unit groups cannot be compared",size=12)
            lines.append(f'<line x1="10" y1="{baseline}" x2="{width-10}" y2="{baseline}" stroke="#495b65" stroke-width="1"/>')
            if raster_engine:
                from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
                im=Image.new("RGB",(width,height),"#f7fafc");draw=ImageDraw.Draw(im);font=ImageFont.load_default()
                def rt(x,y,text,col="#344155"):
                    draw.text((round(x),round(y)),str(text).encode("ascii","replace").decode()[:150],font=font,fill=col)
                rt(15,10,title);rt(15,29,legend);rt(15,46,"DESIGN only; separate units NOT comparable");draw.line((10,baseline,width-10,baseline),fill="#495b65",width=1)
            if not piece:
                _texts(lines,15,145,"No adopted global entity dimension comparison; UNVERIFIED or explicit actorless world.",color="#a23b2a",size=14)
                if raster_engine:rt(15,140,"No adopted dimensions; see report.","#a23b2a")
            for i,row in enumerate(piece):
                midpoint=(i+.5)*column;d=row["dimensions"];known=row["status"]=="GLOBAL_ENTITY_DIMENSIONS_MATCH_PLAN_ONLY";color="#0b65ae" if known else "#a23b2a"
                x=5+i*column
                if d is not None and scale is not None:
                    w,h=d[0]*scale,d[2]*scale;left=midpoint-w/2;top=baseline-h
                    lines.append(f'<rect x="{_f(left)}" y="{_f(top)}" width="{_f(w)}" height="{_f(h)}" fill="#d9e7f2" stroke="{color}" stroke-width="1.6"/>')
                    if raster_engine:draw.rectangle((round(left),round(top),round(left+w),baseline),fill="#d9e7f2",outline=color,width=2)
                    val=f'X/Y/Z = {d[0]:.6g}/{d[1]:.6g}/{d[2]:.6g}'
                    if min(w,h)<1:val+=" (subpixel)"
                    _texts(lines,x,344,val,color=color,size=10)
                    if raster_engine:rt(x,333,val,color)
                else:
                    _texts(lines,x,180,"UNKNOWN SIZE",color="#a23b2a",size=12)
                    if raster_engine:rt(x,160,"UNKNOWN SIZE","#a23b2a")
                _texts(lines,x,320,row["global_entity_id"][:25],color=color,size=11)
                _texts(lines,x,333,(row["entity_id"]+" @ "+row["world_id"])[:27],color=color,size=10)
                _texts(lines,x,361,row["policy"][:24]+" / "+row["basis"],color=color,size=10)
                if not known:_texts(lines,x,374,"UNVERIFIED / MISMATCH",color="#a23b2a",size=10)
                if raster_engine:
                    rt(x,305,row["global_entity_id"][:25],color);rt(x,319,(row["entity_id"]+" @ "+row["world_id"])[:27],color);rt(x,348,row["policy"][:24]+" / "+row["basis"],color)
                    if not known:rt(x,361,"UNVERIFIED/MISMATCH","#a23b2a")
            if scale is not None:
                want=100/scale;p10=10**math.floor(math.log10(want));nice=max(v*p10 for v in (1,2,5) if v*p10<=want);bar=nice*scale
                lines.append(f'<path d="M 15 393 v 8 M 15 397 h {_f(bar)} M {_f(15+bar)} 393 v 8" stroke="#172735" fill="none"/>')
                _texts(lines,20+bar,400,f'{nice:.6g} {group} units; {scale:.8g} diagram units per common unit',size=11)
                if raster_engine:
                    draw.line((15,397,round(15+bar),397),fill="#172735",width=2);draw.line((15,393,15,401),fill="#172735",width=2);draw.line((round(15+bar),393,round(15+bar),401),fill="#172735",width=2);rt(20+bar,390,f'{nice:.6g} group units; scale {scale:.8g}')
            else:_texts(lines,15,400,"COMMON UNIT SCALE UNKNOWN",color="#a23b2a",size=11)
            lines.append('</svg>'); generated={"svg":("\n".join(lines)+"\n").encode()}
            if raster_engine:
                b=BytesIO();meta=PngImagePlugin.PngInfo();meta.add_text("BlockingBinding",binding);meta.add_text("EvidenceScope",SCOPE);im.save(b,format="PNG",compress_level=7,pnginfo=meta);generated["png"]=b.getvalue()
            for fmt,raw in generated.items():
                _need(len(raw)<=MAX_ARTIFACT_BYTES,"global proportions figure exceeds byte limit")
                name=f'blocking-global-group-{gi:04d}-page-{page:03d}.{fmt}'
                all_maps[name]=raw
                artifacts.append(dict(name=name,format=fmt,sha256=_sha(raw),common_group=group,page=page,svg_or_png_units_per_common_unit=scale,comparison_members=[{k:v[k] for k in ("global_entity_id","entity_id","world_id")} for v in piece]))
    return artifacts,all_maps

def build_blocking_packet(contract,plan,geometry_report=None):
    """Return (JSON-compatible report, {basename: exact SVG or PNG bytes}).
    Contract/plan provided after normal source/structural validation. Deterministic
    bindings use canonical JSON and exact map SHA; native caller also binds raw
    contract/plan and this module. Do not interpret any generated map as media.
    """
    shots=plan["shots"];_need(type(shots) is list and shots,"blocking requires a shot roster")
    _need(len({s["id"] for s in shots})==len(shots),"blocking duplicate shot ID")
    g,geometry_report=_validated_geometry(contract,plan,geometry_report)
    scope,declared=_scope(contract,shots,g)
    worlds=g.worlds if g else {}
    bases=_world_bases(contract,worlds); dimensions=_dimension_report(contract,g,scope,bases)
    bind=_digest({"contract_geometry":contract.get("geometry"),"plan_geometry":plan.get("geometry"),"shot_roster":[{k:s[k] for k in ("id","scene","clip_id","start_ms","end_ms")} for s in shots],"scope":contract.get("blocking_scope"),"global_entities":contract.get("blocking_global_entities"),"world_scales":contract.get("blocking_world_scales"),"geometry_report":geometry_report})
    by_world=defaultdict(list); by_clip={}; total=0; distance_total=0; entity_total=0
    for s in shots:
        sid=s["id"]; clip=s["clip_id"]; expected=scope.get(sid,{})
        actual={wid for shot_id,wid in (g.frames_by_shot_world if g else {}) if shot_id==sid}
        row=by_clip.setdefault(clip,{"clip_id":clip,"scene":s["scene"],"shot_ids":[],"panels_by_world":defaultdict(list),"issues":[]})
        _need(row["scene"]==s["scene"],"a generation clip cannot mix scenes")
        row["shot_ids"].append(sid)
        if not expected:row["issues"].append(sid+": no independently frozen world/entity scope")
        for wid in sorted(actual-set(expected)):
            row["issues"].append(sid+": frame in unadopted world "+wid)
        # A map artifact is present even if the world is not known; no fake geometry.
        wids=sorted(set(expected)|actual)
        if not wids:
            for t in (s["start_ms"],s["end_ms"]):
                p=_panel(g,sid,None,t,None,[],False)
                p["missing"]=["no declared world / geometry samples; no coordinates generated"]
                row["panels_by_world"][None].append(p)
                total+=1
        for wid in wids:
            ff={f["time_ms"]:f for f in g.frames_by_shot_world.get((sid,wid),[])}
            times=sorted(set(ff)|{s["start_ms"],s["end_ms"]})
            for t in times:
                p=_panel(g,sid,wid,t,ff.get(t),expected.get(wid,[]),wid in expected)
                row["panels_by_world"][wid].append(p);by_world[wid].append(p);total+=1
                distance_total+=len(p.get("center_distances",[]));entity_total+=len(p["entities"])
                _need(distance_total<=MAX_PAIR_REPORTS and entity_total<=MAX_POINTS,"blocking total reported sample resource limit; split project")
        _need(total<=MAX_PANELS,"blocking panel resource limit; split project without omitting samples")
    scales,common_scales=_scale_table(worlds,by_world,bases)
    maps={};clips=[];issues=list(dimensions["issues"]);bytes_total=0
    if geometry_report.get("required_unresolved"):
        issues.append("required geometry predicates unverified: "+",".join(geometry_report["required_unresolved"]))
    try:
        import PIL
        raster_engine="Pillow "+PIL.__version__
    except ImportError:
        raster_engine=None;issues.append("Pillow unavailable; PNG blocking diagrams cannot be created")
    for ci,(clip,r) in enumerate(by_clip.items(),1):
        artifacts=[]; panel_rows=[]
        for wi,(wid,panels) in enumerate(r["panels_by_world"].items(),1):
            scale=scales.get(wid)
            if scale is None or scale["pixels_per_unit"] is None:r["issues"].append(f"{wid}: scale unverified")
            for p in panels:
                if p["status"]!=STATUS_OK:r["issues"].append(f'{p["shot_id"]}/{wid}/{p["time_ms"]}ms: '+", ".join(p["missing"]))
            if raster_engine is None:r["issues"].append("PNG unavailable (Pillow not installed)")
            if scale and scale["pixels_per_unit"] is not None:
                tiny=sorted({box["entity_id"] for p in panels for box in p["entities"] if box["owned"] and box["footprint"] and min(box["size"][:2])*scale["pixels_per_unit"]<1})
                if tiny:r["issues"].append("common-scale footprints under one diagram unit: "+",".join(tiny))
            for page,first in enumerate(range(0,len(panels),PANELS_PER_IMAGE),1):
                piece=panels[first:first+PANELS_PER_IMAGE]
                stem=f"blocking-clip-{ci:04d}-world-{wi:03d}-page-{page:03d}"
                generated={"svg":_svg(clip,piece,scale,bind)}
                if raster_engine:generated["png"]=_png(clip,piece,scale,bind)
                for fmt,raw in generated.items():
                    name=stem+"."+fmt
                    maps[name]=raw
                    bytes_total+=len(raw);_need(bytes_total<=MAX_TOTAL_ARTIFACT_BYTES,"blocking total image resource limit")
                    artifacts.append(dict(name=name,format=fmt,sha256=_sha(raw),world_id=wid,revision=scale["revision"] if scale else None,unit=scale["unit"] if scale else None,panel_count=len(piece),page=page,shot_time_samples=[{"shot_id":q["shot_id"],"time_ms":q["time_ms"]} for q in piece]))
            panel_rows.extend(panels)
        good=not r["issues"]
        clips.append(dict(clip_id=clip,scene=r["scene"],shot_ids=r["shot_ids"],status=STATUS_OK if good else STATUS_UNKNOWN,
                          world_revisions=[{"world_id":artifacts[i]["world_id"],"revision":artifacts[i]["revision"],"unit":artifacts[i]["unit"]} for i in range(len(artifacts)) if artifacts[i]["world_id"] not in {a["world_id"] for a in artifacts[:i]}],artifacts=artifacts,panels=panel_rows,issues=r["issues"]))
        if not good:issues.extend(f"{clip}: {x}" for x in r["issues"])
    # A missing global scale declaration does not hide independently true per-world scale.
    mapped={a["world_id"] for c in clips for a in c["artifacts"] if a["world_id"] is not None}
    used_scales=[scales[w] for w in sorted(mapped)]
    if not used_scales or any(x["pixels_per_unit"] is None for x in used_scales) or any(a["world_id"] is None for c in clips for a in c["artifacts"]):
        comparison="GLOBAL_SCALE_UNVERIFIED"
    elif len(used_scales)==1:comparison="ONE_WORLD_SCALE_PLAN_ONLY"
    elif all(x["common_group"]=="metric:m" for x in used_scales):comparison="COMMON_METRIC_SCALE_PLAN_ONLY_SEPARATE_ORIGINS"
    elif len({x["common_group"] for x in used_scales})==1:comparison="COMMON_RELATIVE_SCALE_DECLARED_PLAN_ONLY_SEPARATE_ORIGINS"
    else:comparison="PER_WORLD_ONLY_NO_CROSS_WORLD_SCALE"
    # Comparison figure has an artificial common baseline, never adopts invented
    # scene positions or leaks into provider attachment scope.
    clip_png_count=sum(n.endswith(".png") for n in maps)
    dimension_artifacts,dimension_maps=_global_comparison(dimensions,bases,bind,raster_engine)
    dimensions["artifacts"]=dimension_artifacts
    bytes_total+=sum(len(b) for b in dimension_maps.values());_need(bytes_total<=MAX_TOTAL_ARTIFACT_BYTES,"blocking total image resource limit")
    maps.update(dimension_maps)
    row={"schema":SCHEMA,"status":STATUS_INVALID if dimensions["status"]=="GLOBAL_PROPORTIONS_MISMATCH" else STATUS_UNKNOWN if issues else STATUS_OK,
         "scope":SCOPE,"blocking_scope_explicit":declared,"geometry_report_sha256":_digest(geometry_report),"geometry_inputs_sha256":bind,
         "clip_count":len(clips),"map_count":clip_png_count,"global_proportion_artifact_count":len(dimension_artifacts),"artifact_count":len(maps),"raster_engine":raster_engine,"configured_clip_count":sum(c["status"]==STATUS_OK for c in clips),
         "global_proportions":dimensions,
         "global_scale":{"status":comparison,"metric_svg_units_per_m":common_scales.get("metric:m"),"common_group_svg_units_per_unit":common_scales,"worlds":scales,
                         "boundary":"A common SVG unit scale describes mapped declared geometry, not proof of source dimensions, cross-scene positions, continuous coverage or actual footage. Relative world scales never infer conversions."},
         "clips":clips,"issues":issues}
    serialized=_raw(row)
    _need(len(serialized)<=MAX_TOTAL_ARTIFACT_BYTES,"blocking manifest exceeds size limit")
    return json.loads(serialized),maps

def validate_blocking_packet(contract,plan,report,maps,geometry_report=None):
    """Require rebuild of all map bytes, association metadata and coverage, rejecting stale/re-signed maps."""
    expected_report,expected_maps=build_blocking_packet(contract,plan,geometry_report)
    # The project exports JSON and imports it again. Tuple/list can have the
    # same exact JSON array bytes; Python equality is also too lenient for
    # booleans and integers. Canonical JSON byte equality fixes both while
    # refusing any edit to content, type, roster or geometry association.
    _need(_raw(report)==_raw(expected_report),"blocking report is stale, incomplete or not attached to current geometry")
    _need(type(maps) is dict and all(type(v) is bytes for v in maps.values()) and maps==expected_maps,"blocking map bytes/roster differ from deterministic rebuild")
    return expected_report["status"]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contract",type=Path,required=True);ap.add_argument("--plan",type=Path,required=True);ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    try:
        c=json.loads(args.contract.read_bytes());p=json.loads(args.plan.read_bytes())
        report,maps=build_blocking_packet(c,p)
        args.out.mkdir(exist_ok=False,parents=True)
        (args.out/"blocking-report.json").write_bytes(_raw(report))
        for n,b in maps.items(): (args.out/n).write_bytes(b)
        print(report["status"])
        return 0 if report["status"]==STATUS_OK else 2
    except (ValueError,KeyError,TypeError,Invalid,Unknown,OSError) as exc:
        print(json.dumps({"status":STATUS_INVALID,"reason":str(exc)},ensure_ascii=False))
        return 2
if __name__=="__main__": raise SystemExit(main())
