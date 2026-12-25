#!/usr/bin/env python3
"""Geometry guards for a reviewed, frozen script-video plan. Standard library only.

Only declared geometry, selected keyframes and named opaque boxes are checked.
A PASS is a calculation on the design, not a review of a generated frame/clip.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

EPS = 1e-9
MAX_NUM = 1e12
MAX_ROWS = 10000
MAX_BYTES = 8 * 1024 * 1024
BASES = {"source", "confirmed", "design", "unknown"}
KINDS = {"world_order", "facing", "size_ratio", "size_bounds", "visible",
         "screen_order", "contact", "path_clear", "pose_continuity"}
STATIC_KINDS = {"size_ratio", "size_bounds", "pose_continuity"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")


class Invalid(ValueError):
    """Malformed supplied input or contradiction in a locked specification."""


class Unknown(ValueError):
    """A required observation/assumption is not supplied or supported."""


def need(ok, msg):
    if not ok:
        raise Invalid(msg)


def known(ok, msg):
    if not ok:
        raise Unknown(msg)


def obj(x, label):
    need(type(x) is dict and len(x) <= MAX_ROWS, label + ": expected bounded object")
    return x


def seq(x, label):
    need(type(x) is list and len(x) <= MAX_ROWS, label + ": expected bounded list")
    return x


def only(x, keys, label):
    need(set(x) <= set(keys), label + ": unexpected fields " +
         ",".join(sorted(str(k) for k in set(x) - set(keys))))


def ident(x, label):
    need(type(x) is str and ID.fullmatch(x) is not None, label + ": invalid ID")
    return x


def text(x, label):
    need(type(x) is str and bool(x.strip()), label + ": expected nonempty text")
    return x


def basis(x, label):
    need(type(x) is str and x in BASES, label + ": invalid basis")
    return x


def boolean(x, label):
    need(type(x) is bool, label + ": expected boolean")
    return x


def integer(x, label):
    need(type(x) is int and 0 <= x <= MAX_NUM, label + ": invalid nonnegative integer")
    return x


def num(x, label):
    need(type(x) in (int, float), label + ": expected numeric value")
    need(-MAX_NUM <= x <= MAX_NUM and math.isfinite(x), label + ": invalid/unsafe numeric value")
    return float(x)


def nonnegative(x, label):
    a = num(x, label)
    need(a >= 0, label + ": expected nonnegative")
    return a


def positive(x, label):
    a = num(x, label)
    need(a > EPS, label + ": expected positive value")
    return a


def xyz(x, label, positive_only=False):
    need(type(x) is list and len(x) == 3, label + ": expected [x,y,z]")
    return tuple((positive if positive_only else num)(v, label) for v in x)


def axis(x, label, screen=False):
    need(type(x) is str and x in ("xy" if screen else "xyz") and len(x)==1,
         label + ": invalid axis")
    return "xyz".index(x)


def ids(value, label, *, nonempty=False):
    xs = [ident(x, label) for x in seq(value, label)]
    need(len(set(xs)) == len(xs), label + ": duplicate IDs")
    if nonempty:
        known(bool(xs), label + ": no declared objects")
    return xs


def by_id(rows, label):
    if type(rows) is dict:
        need(len(rows) <= MAX_ROWS, label + ": too many records")
        rows = list(rows.values())
    result = {}
    for row in seq(rows, label):
        row = obj(row, label)
        i = ident(row.get("id"), label)
        need(i not in result, label + ": duplicate " + i)
        result[i] = row
    return result


def add(a, b):
    return tuple(x+y for x,y in zip(a,b))


def sub(a, b):
    return tuple(x-y for x,y in zip(a,b))


def mul(a, k):
    return tuple(x*k for x in a)


def dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def norm(a):
    return math.sqrt(dot(a,a))


def unit(a, label):
    n = norm(a)
    need(n > EPS, label + ": degenerate direction")
    return mul(a, 1/n)


def rot(v, yaw):
    angle = math.radians(yaw % 360)
    co, si = math.cos(angle), math.sin(angle)
    return (co*v[0]-si*v[1], si*v[0]+co*v[1], v[2])


def angle_dist(a,b):
    return abs((a-b+180) % 360-180)


def report(checks):
    counts = {s: sum(c["status"] == s for c in checks) for s in ("PASS","FAIL","UNVERIFIED")}
    status = ("GEOMETRY_FAIL" if counts["FAIL"] else
              "GEOMETRY_UNVERIFIED" if counts["UNVERIFIED"] else
              "GEOMETRY_OK_PLAN_ONLY" if counts["PASS"] else "GEOMETRY_NOT_REQUESTED")
    return {"status":status,"checks":checks,"counts":counts,
            "coverage":"Declared design geometry and sampled keyframes only; no generated media inspected.",
            "required_unresolved":[c["id"] for c in checks if c["required"] and c["status"] != "PASS"]}


def diagnostic(reason, status="FAIL"):
    return {"id":"$schema","kind":"schema","world":None,"required":True,"status":status,
            "reason":str(reason),"evidence":{},"shot_ids":[]}


class Geometry:
    def __init__(self, contract, plan, shots, events):
        self.s = by_id(shots, "shots")
        self.e = by_id(events, "events")
        self.order = list(self.s)
        for sid, shot in self.s.items():
            need(integer(shot.get("start_ms"), sid) < integer(shot.get("end_ms"), sid),
                 sid+": invalid shot bounds")
        contract = obj(contract, "contract.geometry")
        need(type(contract.get("schema")) is int and contract["schema"] == 1, "contract.geometry: schema must be 1")
        self.worlds = obj(contract.get("worlds"), "worlds")
        for wid, w in self.worlds.items():
            ident(wid,"world")
            obj(w,wid)
            need(type(w.get("unit")) is str and w["unit"] in {"m","relative"},wid+": unsupported unit")
            text(w.get("revision"),wid+".revision")
            basis(w.get("basis"),wid+".basis")
        self.entities = obj(contract.get("entities"),"entities")
        for eid, en in self.entities.items():
            ident(eid,"entity")
            obj(en,eid)
            need(type(en.get("world")) is str and en["world"] in self.worlds,eid+": unknown world")
            basis(en.get("basis"),eid+".basis")
            if en.get("size") is not None:
                xyz(en["size"],eid+".size",True)
            for an, v in obj(en.get("anchors",{}),eid+".anchors").items():
                ident(an,eid+".anchor")
                if v is not None:
                    xyz(v,eid+"."+an)
            if en.get("opaque") is not None:
                boolean(en["opaque"],eid+".opaque")
        self.constraints = seq(contract.get("constraints"),"constraints")
        seen=set()
        for c in self.constraints:
            obj(c,"constraint")
            cid = ident(c.get("id"),"constraint")
            need(cid not in seen,"duplicate constraint "+cid)
            seen.add(cid)
            need(type(c.get("world")) is str and c["world"] in self.worlds,cid+": unknown world")
            need(type(c.get("kind")) is str and c["kind"] in KINDS,cid+": unknown kind")
            boolean(c.get("required"),cid+".required")
            basis(c.get("basis"),cid+".basis")
            obj(c.get("params"),cid+".params")
            if "source_event_ids" in c:
                need(all(i in self.e for i in ids(c["source_event_ids"],cid+".source_event_ids")),
                     cid+": unknown source event ID")
        self.frames={}
        self.frames_by_shot_world={}
        if plan is None:
            return
        plan=obj(plan,"plan.geometry")
        need(type(plan.get("schema")) is int and plan["schema"]==1,"plan.geometry: schema must be 1")
        for f in seq(plan.get("frames"),"geometry.frames"):
            f=obj(f,"frame")
            sid=ident(f.get("shot_id"),"frame.shot_id")
            wid=ident(f.get("world"),"frame.world")
            need(sid in self.s,"frame: unknown shot "+sid)
            need(wid in self.worlds,"frame: unknown world "+wid)
            t=integer(f.get("time_ms"),sid+".frame.time_ms")
            need(self.s[sid]["start_ms"]<=t<=self.s[sid]["end_ms"],sid+": frame outside shot")
            need(f.get("revision")==self.worlds[wid]["revision"],sid+": world revision mismatch")
            key=(sid,wid,t)
            need(key not in self.frames,sid+": duplicate world/time frame")
            self.frames[key]=f
            self.frames_by_shot_world.setdefault((sid,wid),[]).append(f)
            for eid,p in obj(f.get("poses",{}),sid+".poses").items():
                need(eid in self.entities and self.entities[eid]["world"]==wid, sid+": entity not in frame world: "+str(eid))
                if p is None:
                    continue
                obj(p,eid+".pose")
                if p.get("pos") is not None:
                    xyz(p["pos"],eid+".pos")
                if p.get("yaw_deg") is not None:
                    num(p["yaw_deg"],eid+".yaw_deg")
            cam=f.get("camera")
            if cam is not None:
                obj(cam,sid+".camera")
                for k in ("pos","target","up"):
                    if cam.get(k) is not None: xyz(cam[k],sid+".camera."+k)
                if cam.get("fov_y") is not None:
                    need(0 < num(cam["fov_y"],"fov_y") < 180,"fov_y must lie in (0,180)")
                if cam.get("aspect") is not None: positive(cam["aspect"],"aspect")
                if all(cam.get(k) is not None for k in ("pos","target","up")):
                    fw=unit(sub(xyz(cam["target"],"camera.target"),xyz(cam["pos"],"camera.pos")),"camera.forward")
                    unit(cross(fw,unit(xyz(cam["up"],"camera.up"),"camera.up")),"camera.right")

    def entity(self, eid, wid):
        eid=ident(eid,"entity reference")
        need(eid in self.entities,"undefined entity "+eid)
        e=self.entities[eid]
        need(e["world"]==wid,"cross-world entity "+eid)
        known(e["basis"]!="unknown","entity basis unknown: "+eid)
        return e

    def size(self,eid,wid):
        e=self.entity(eid,wid)
        known(e.get("size") is not None,"size unknown: "+eid)
        return xyz(e["size"],eid+".size",True)

    def pose(self,f,eid,need_yaw=False):
        self.entity(eid,f["world"])
        p=f.get("poses",{}).get(eid)
        known(p is not None and p.get("pos") is not None,"position unknown: "+eid)
        known(set(p)<= {"pos","yaw_deg"},"unsupported pose components (only yaw about +Z): "+eid)
        pos=xyz(p["pos"],eid+".pos")
        yaw=p.get("yaw_deg")
        if need_yaw: known(yaw is not None,"yaw unknown: "+eid)
        return pos, None if yaw is None else num(yaw,eid+".yaw_deg")

    def point(self,f,eid,anchor=None):
        e=self.entity(eid,f["world"])
        if anchor is None:
            return self.pose(f,eid)[0]
        ident(anchor,"anchor")
        v=e.get("anchors",{}).get(anchor)
        known(v is not None,"anchor unknown: "+eid+"."+anchor)
        v=xyz(v,eid+"."+anchor)
        pos,yaw=self.pose(f,eid,need_yaw=norm(v[:2])>EPS)
        return add(pos,rot(v,0 if yaw is None else yaw))

    def selected(self,c):
        sel=obj(c.get("selector"),"selector")
        only(sel,{"shot_id","event_id","when"},"selector")
        need(("shot_id" in sel) != ("event_id" in sel),"selector needs exactly one shot_id/event_id")
        when=sel.get("when")
        need(type(when) is str and when in {"start","end","all","segment"},"invalid selector.when")
        if c["kind"]=="path_clear": need(when=="segment","path_clear requires when=segment")
        else: need(when!="segment","segment is reserved for path_clear")
        if "shot_id" in sel:
            sid=ident(sel["shot_id"],"selector shot_id")
            need(sid in self.s,"selector references unknown shot")
            s=self.s[sid]; a,b=s["start_ms"],s["end_ms"]
        else:
            eid=ident(sel["event_id"],"selector event_id")
            need(eid in self.e,"selector references unknown event")
            ss=[s for s in self.s.values() if eid in s.get("events",[])]
            known(len(ss)==1,"event without exactly one applicable shot; use shot selectors")
            s=ss[0]; sid=s["id"]
            spoken=[d for d in s.get("spoken",[]) if d.get("event_id")==eid]
            known(not spoken or all("start_ms" in d and "end_ms" in d for d in spoken),
                  "event has unmeasured spoken windows")
            windows=([d for d in s.get("event_windows",[]) if d.get("event_id")==eid]+spoken)
            if windows:
                need(all(type(d.get("start_ms")) is int and type(d.get("end_ms")) is int and
                         s["start_ms"]<=d["start_ms"]<d["end_ms"]<=s["end_ms"] for d in windows),
                     "malformed event window")
                a=min(w["start_ms"] for w in windows); b=max(w["end_ms"] for w in windows)
            else:
                known(s.get("events")==[eid],"event without complete timing windows")
                a,b=s["start_ms"],s["end_ms"]
        wid=c["world"]
        ff=sorted((f for f in self.frames_by_shot_world.get((sid,wid),[]) if a<=f["time_ms"]<=b),
                  key=lambda f:f["time_ms"])
        times={f["time_ms"] for f in ff}
        required_times={a} if when=="start" else {b} if when=="end" else {a,b}
        known(required_times<=times,"missing selected boundary frame(s): "+",".join(str(x) for x in sorted(required_times-times)))
        if when in {"start","end"}: ff=[f for f in ff if f["time_ms"] in required_times]
        return [sid],ff

    def camera(self,f):
        ca=f.get("camera")
        known(ca is not None and all(ca.get(k) is not None for k in ("pos","target","up","fov_y","aspect")),
              "camera pose/intrinsics incomplete")
        known(set(ca)<={"pos","target","up","fov_y","aspect"},"unsupported camera fields")
        p=xyz(ca["pos"],"camera.pos")
        fw=unit(sub(xyz(ca["target"],"camera.target"),p),"camera.forward")
        rt=unit(cross(fw,unit(xyz(ca["up"],"camera.up"),"camera.up")),"camera.right")
        up=unit(cross(rt,fw),"camera.corrected_up")
        half=math.tan(math.radians(ca["fov_y"])/2)
        return p,fw,rt,up,half*ca["aspect"],half

    def project(self,f,point):
        p,fw,rt,up,h,v=self.camera(f)
        dv=sub(point,p)
        z=dot(dv,fw)
        if z<=EPS: return {"depth":z,"ndc":None,"in_frame":False}
        xy=(dot(dv,rt)/(z*h),dot(dv,up)/(z*v))
        if not all(math.isfinite(x) for x in xy):
            raise Unknown("unstable projection")
        return {"depth":z,"ndc":list(xy),"in_frame":max(abs(x) for x in xy)<=1+EPS}

    @staticmethod
    def slab(a,b,h):
        """Parametric segment intersection with a closed box centered at origin."""
        low,high=0.0,1.0
        for p,q,r in zip(a,b,h):
            d=q-p
            if abs(d)<=EPS:
                if p < -r-EPS or p>r+EPS: return None
                continue
            u,v=(-r-p)/d,(r-p)/d
            if u>v:u,v=v,u
            low,high=max(low,u),min(high,v)
            if low>high+EPS:return None
        return low,high

    def boxhit(self,f,eid,start,end):
        p,yaw=self.pose(f,eid,True)
        h=mul(self.size(eid,f["world"]),0.5)
        return self.slab(rot(sub(start,p),-yaw),rot(sub(end,p),-yaw),h)

    @staticmethod
    def passfail(ok,why,evidence):
        return ("PASS" if ok else "FAIL",why,evidence)

    def context(self,c):
        wid=c["world"];w=self.worlds[wid]
        known(w["basis"]!="unknown","world basis unknown")
        known(c["basis"]!="unknown","constraint basis unknown")
        if c["basis"]=="source":
            known(bool(c.get("source_event_ids")),"source constraint lacks source event binding")
        if "unit" in c["params"]:
            need(c["params"]["unit"]==w["unit"],"constraint unit contradicts world")

    def dimcheck(self,c):
        p=c["params"];wid=c["world"];kind=c["kind"]
        lo=num(p.get("min"),"min"); hi=num(p.get("max"),"max")
        need(0<=lo<=hi,"invalid dimension/ratio bounds")
        if kind=="size_ratio":
            only(p,{"a","b","axis_a","axis_b","min","max","unit"},"size_ratio params")
            aa,bb=axis(p.get("axis_a"),"axis_a"),axis(p.get("axis_b"),"axis_b")
            es=[p.get("a"),p.get("b")]
            val=self.size(es[0],wid)[aa]/self.size(es[1],wid)[bb]
        else:
            only(p,{"entity","axis","min","max","unit"},"size_bounds params")
            ax=axis(p.get("axis"),"axis")
            es=[p.get("entity")]
            val=self.size(es[0],wid)[ax]
        ok=lo-EPS<=val<=hi+EPS
        ev={"value":val,"min":lo,"max":hi,"dimensionless":kind=="size_ratio"}
        by_entity={}
        sh=[]
        try:
            if c.get("selector") is not None:
                sh,ff=self.selected(c)
                for eid in dict.fromkeys(es):
                    for f in ff:self.pose(f,eid)
                    by_entity[eid]=sh
            else:
                for eid in dict.fromkeys(es):
                    ss=[]
                    for sid in self.order:
                        for f in self.frames_by_shot_world.get((sid,wid),[]):
                            try:self.pose(f,eid)
                            except Unknown:continue
                            ss.append(sid);break
                    by_entity[eid]=ss
                sh=[sid for sid in self.order if any(sid in ss for ss in by_entity.values())]
                known(all(by_entity.values()),"declared dimension not bound to all applicable entities in plan shots")
        except Unknown as exc:
            ev["entity_shots"]=by_entity
            if not ok:
                return sh,("FAIL","dimension/ratio violates frozen interval",ev)
            return sh,("UNVERIFIED",str(exc),ev)
        ev["entity_shots"]=by_entity
        return sh,self.passfail(ok,"declared dimension within interval; bound to plan pose" if ok else
                               "dimension/ratio violates frozen interval",ev)

    def continuity(self,c):
        p=c["params"];wid=c["world"]
        only(p,{"entity","from_shot","to_shot","position_tolerance","yaw_tolerance_deg","unit"},"pose_continuity params")
        need("selector" not in c or c["selector"] is None,"pose_continuity uses explicit shots")
        a,b=ident(p.get("from_shot"),"from_shot"),ident(p.get("to_shot"),"to_shot")
        need(a in self.s and b in self.s,"unknown continuity shot")
        need(self.order.index(b)==self.order.index(a)+1,"continuity pair must be adjacent in plan")
        need(self.s[a]["end_ms"]==self.s[b]["start_ms"],"continuity pair is not time adjacent")
        pos_tol=nonnegative(p.get("position_tolerance"),"position_tolerance")
        yaw_tol=nonnegative(p.get("yaw_tolerance_deg"),"yaw_tolerance_deg")
        need(yaw_tol<=180,"yaw tolerance >180")
        fa=self.frames.get((a,wid,self.s[a]["end_ms"]))
        fb=self.frames.get((b,wid,self.s[b]["start_ms"]))
        known(fa is not None and fb is not None,"missing continuous end/start pose frames")
        q,u=self.pose(fa,p.get("entity"),True); r,v=self.pose(fb,p.get("entity"),True)
        d,ad=norm(sub(q,r)),angle_dist(u,v)
        ok=d<=pos_tol+EPS and ad<=yaw_tol+EPS
        return [a,b],self.passfail(ok,"end/start poses agree" if ok else "unexplained pose jump",
                                  {"position_delta":d,"yaw_delta_deg":ad,"position_tolerance":pos_tol,
                                   "yaw_tolerance_deg":yaw_tol})

    def single(self,c,f):
        p=c["params"];kind=c["kind"]
        if kind in {"world_order","screen_order"}:
            only(p,{"a","b","axis","relation","anchor_a","anchor_b","margin","unit"},"order params")
            i=axis(p.get("axis"),"axis",kind=="screen_order")
            relation=p.get("relation")
            need(type(relation) is str and relation in {"lt","gt"},"relation must be lt/gt")
            margin=nonnegative(p.get("margin",0),"margin")
            q,r=self.point(f,p.get("a"),p.get("anchor_a")),self.point(f,p.get("b"),p.get("anchor_b"))
            if kind=="screen_order":
                qa,rb=self.project(f,q),self.project(f,r)
                if not qa["in_frame"] or not rb["in_frame"]:
                    return self.passfail(False,"required order points outside camera frame",{"a":qa,"b":rb})
                q,r=qa["ndc"],rb["ndc"]
            delta=(r[i]-q[i])*(1 if relation=="lt" else -1)
            ok=delta>EPS and delta+EPS>=margin
            return self.passfail(ok,"strict order holds" if ok else "order reversed/tied or insufficient margin",
                                 {"signed_gap":delta,"margin":margin})
        if kind=="facing":
            only(p,{"entity","target","target_anchor","max_angle_deg","unit"},"facing params")
            pos,yaw=self.pose(f,p.get("entity"),True)
            target=p.get("target")
            if target=="$camera":
                ca=f.get("camera")
                known(ca is not None and ca.get("pos") is not None,"camera position unknown")
                t=xyz(ca["pos"],"camera.pos")
            else:t=self.point(f,target,p.get("target_anchor"))
            d=sub(t,pos); d=(d[0],d[1],0)
            known(norm(d)>EPS,"coincident horizontal facing target")
            max_angle=nonnegative(p.get("max_angle_deg"),"max_angle_deg")
            need(max_angle<=180,"facing maximum angle >180")
            cosine=dot(rot((0,1,0),yaw),unit(d,"horizontal target"))
            value=math.degrees(math.acos(min(1,max(-1,cosine))))
            ok=value<=max_angle+EPS
            return self.passfail(ok,"horizontal facing within angle" if ok else "faces away from required target",
                                 {"angle_deg":value,"max_angle_deg":max_angle})
        if kind=="contact":
            only(p,{"a","b","anchor_a","anchor_b","tolerance","unit"},"contact params")
            aa,bb=ident(p.get("anchor_a"),"contact.anchor_a"),ident(p.get("anchor_b"),"contact.anchor_b")
            need(p.get("a")!=p.get("b") or aa!=bb,"same anchor cannot establish contact")
            q,r=self.point(f,p.get("a"),aa),self.point(f,p.get("b"),bb)
            tol=nonnegative(p.get("tolerance"),"tolerance")
            d=norm(sub(q,r));ok=d<=tol+EPS
            return self.passfail(ok,"declared anchors meet" if ok else "contact gap exceeds tolerance",
                                 {"distance":d,"tolerance":tol})
        if kind=="visible":
            only(p,{"entity","anchor","occluders","expected","unit"},"visible params")
            eid=ident(p.get("entity"),"visible.entity")
            an=ident(p.get("anchor"),"visible.anchor")
            expected=p.get("expected","visible")
            need(type(expected) is str and expected in {"visible","occluded"},"invalid visibility expectation")
            occ=ids(p.get("occluders"),"occluders")
            need(eid not in occ,"target may not occlude itself in this simplified check")
            q=self.point(f,eid,an); projection=self.project(f,q)
            if not projection["in_frame"]:
                return self.passfail(False,"required target point outside frame/behind camera",projection)
            cam=self.camera(f)[0]; blockers=[]; unknown=[]
            for o in occ:
                try:
                    entity=self.entity(o,f["world"])
                    known(entity.get("opaque") is not None,"opacity unknown: "+o)
                    if entity["opaque"]:
                        hit=self.boxhit(f,o,cam,q)
                        if hit is not None and hit[0]<1-EPS: blockers.append(o)
                except Unknown as e: unknown.append(str(e))
            evidence={**projection,"intersected_opaque_boxes":blockers,"unknown_occluders":unknown,
                      "explicit_occluders":occ,"expected":expected}
            if blockers:return self.passfail(expected=="occluded","declared ray intersects named opaque box",evidence)
            if unknown:return ("UNVERIFIED","incomplete occluder geometry",evidence)
            return self.passfail(expected=="visible","no named opaque box intersects ray",evidence)
        raise Invalid("unsupported frame kind")

    def path(self,c,ff):
        p=c["params"];wid=c["world"]
        only(p,{"entity","obstacles","clearance","unit"},"path_clear params")
        eid=ident(p.get("entity"),"path_clear entity")
        obs=ids(p.get("obstacles"),"obstacles",nonempty=True)
        need(eid not in obs,"path entity cannot be own obstacle")
        clearance=nonnegative(p.get("clearance",0),"clearance")
        mover_size=self.size(eid,wid)
        samples=[];unknown=[];bad=[]
        for a,b in zip(ff,ff[1:]):
            interval=[a["time_ms"],b["time_ms"]]
            for oid in obs:
                try:
                    m0,y0=self.pose(a,eid,True);m1,y1=self.pose(b,eid,True)
                    o0,z0=self.pose(a,oid,True);o1,z1=self.pose(b,oid,True)
                    known(norm(sub(o1,o0))<=EPS and angle_dist(z1,z0)<=EPS,"dynamic obstacle not supported: "+oid)
                    known(angle_dist(y1,y0)<=EPS,"moving yaw not supported on swept segment: "+eid)
                    diff=(y0-z0)%360; nearest=round(diff/90)*90
                    known(abs(diff-nearest)<1e-6,"non-axis-aligned swept box unsupported")
                    half=mul(mover_size,0.5)
                    if nearest%180==90: half=(half[1],half[0],half[2])
                    total=add(add(mul(self.size(oid,wid),0.5),half),(clearance,)*3)
                    hit=self.slab(rot(sub(m0,o0),-z0),rot(sub(m1,o0),-z0),total)
                    ev={"interval_ms":interval,"obstacle":oid,"intersected":hit is not None}
                    if hit is not None:ev["segment_fractions"]=list(hit);bad.append(ev)
                    samples.append(ev)
                except Unknown as e:unknown.append({"interval_ms":interval,"obstacle":oid,"reason":str(e)})
        ev={"segments":samples,"unverified_segments":unknown,"explicit_obstacles":obs,"clearance":clearance}
        if bad:return self.passfail(False,"linear swept box intersects named static obstacle",ev)
        if unknown:return ("UNVERIFIED","incomplete or unsupported swept geometry",ev)
        return self.passfail(True,"linear swept box avoids named static obstacles",ev)

    def check(self,c):
        p=c["params"];kind=c["kind"];wid=c["world"]
        sh=[];evidence={}
        # Index for downstream reporting even if geometry missing.
        sel=c.get("selector")
        if type(sel) is dict:
            if type(sel.get("shot_id")) is str:sh=[sel["shot_id"]]
            elif type(sel.get("event_id")) is str:sh=[s["id"] for s in self.s.values() if sel["event_id"] in s.get("events",[])]
        if kind=="pose_continuity":sh=[p[x] for x in ("from_shot","to_shot") if type(p.get(x)) is str]
        try:
            self.context(c)
            if kind in {"size_ratio","size_bounds"}: sh,val=self.dimcheck(c)
            elif kind=="pose_continuity":sh,val=self.continuity(c)
            else:
                sh,ff=self.selected(c)
                if kind=="path_clear":val=self.path(c,ff)
                else:
                    samples=[]
                    for f in ff:
                        try: st,msg,ev=self.single(c,f)
                        except Unknown as e:st,msg,ev="UNVERIFIED",str(e),{}
                        except Invalid as e:st,msg,ev="FAIL",str(e),{}
                        samples.append({"time_ms":f["time_ms"],"status":st,"reason":msg,"evidence":ev})
                    st=("FAIL" if any(s["status"]=="FAIL" for s in samples) else
                        "UNVERIFIED" if any(s["status"]=="UNVERIFIED" for s in samples) else "PASS")
                    msg=next((s["reason"] for s in samples if s["status"]==st),"no sample")
                    val=st,msg,{"samples":samples}
            status,reason,evidence=val
        except Unknown as e:status,reason="UNVERIFIED",str(e)
        except Invalid as e:status,reason="FAIL",str(e)
        return {"id":c["id"],"kind":kind,"world":wid,"basis":c["basis"],
                "world_unit":self.worlds[wid]["unit"],"world_revision":self.worlds[wid]["revision"],
                "source_event_ids":c.get("source_event_ids",[]),"required":c["required"],"status":status,
                "reason":reason,"shot_ids":sh,"evidence":evidence}


def validate_geometry(contract_geometry, plan_geometry, shots, events):
    """Check only frozen declared relations in a simplified plan. No file/media IO."""
    if contract_geometry is None:
        if plan_geometry is not None:
            return report([diagnostic("plan geometry has no frozen contract")])
        return report([])
    try:
        g=Geometry(contract_geometry,plan_geometry,shots,events)
        return report([g.check(c) for c in g.constraints])
    except (Invalid, Unknown) as e:
        return report([diagnostic(e,"UNVERIFIED" if isinstance(e,Unknown) else "FAIL")])
    except (OverflowError, ZeroDivisionError, TypeError, KeyError, IndexError) as e:
        # Malformed explicitly supplied input must not become PASS or crash the caller.
        return report([diagnostic("invalid geometry data: "+type(e).__name__)])


def load(p):
    def pairs(items):
        result={}
        for k,v in items:
            need(k not in result,"duplicate JSON key "+k);result[k]=v
        return result
    data=p.read_bytes()
    need(len(data)<=MAX_BYTES,"file exceeds size bound")
    return json.loads(data.decode("utf-8"),object_pairs_hook=pairs,
                      parse_constant=lambda c:(_ for _ in ()).throw(Invalid("invalid JSON "+c)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract",type=Path,required=True)
    parser.add_argument("--plan",type=Path,required=True)
    args=parser.parse_args()
    try:
        c=load(args.contract);p=load(args.plan)
        r=validate_geometry(c.get("geometry"),p.get("geometry"),p.get("shots"),c.get("events"))
    except (ValueError,OSError,AttributeError) as e:r=report([diagnostic(e)])
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    return 0 if r["status"]=="GEOMETRY_OK_PLAN_ONLY" else 2


if __name__=="__main__":
    raise SystemExit(main())
