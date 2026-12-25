#!/usr/bin/env python3
"""Strict V1.4 per-clip packet wrapper. Actual carry image is a separate, first positioning attachment."""
import argparse, io, json, sys, zipfile, hashlib
from pathlib import Path
import asset_handoff as base

def _parts(packet):
    base.need(type(packet) is bytes and len(packet)<=base.MAX_PACKET,"packet bytes exceed cap")
    with zipfile.ZipFile(io.BytesIO(packet)) as z:
        infos=z.infolist();names=[x.filename for x in infos]
        base.need(len(infos)<=base.MAX_ENTRIES and len(set(names))==len(names) and all(i.compress_type==zipfile.ZIP_STORED and not(i.flag_bits&1) and i.file_size==i.compress_size and i.file_size<=max(base.MAX_IMG,base.MAX_TEXT) for i in infos),"invalid bounded packet members")
        base.need("packet.json" in names,"missing packet metadata")
        return {n:z.read(n) for n in names}
def parse_packet(packet):
    """Structural only, not proof of positioning origin: use validate_packet_against_inputs to send."""
    ps=_parts(packet);md=base.loads(ps["packet.json"])
    if md.get("schema")=="local-shot-packet/1":return base.parse_packet(packet)
    base.need(md.get("schema")=="local-shot-packet/2","unsupported v14 packet")
    base.keys(md,{"schema","clip_id","shot_ids","status","binding","prompt_sha256","references","positioning","transition_mode","transition_policy_sha256"})
    base.pin(md["transition_policy_sha256"]);mode=md["transition_mode"];base.need(mode in ("start","carry","hard_cut"),"invalid transition mode")
    x=md["positioning"];base.need((x is not None)==(mode=="carry"),"positioning only and always on carry")
    if mode=="carry":
        base.keys(x,{"member","sha256","media_type","slot","from_clip_id","from_shot_id","to_clip_id","to_shot_id","receipt_sha256","frame_review_sha256","prior_packet_sha256","prior_media_sha256","next_base_packet_sha256","policy_sha256"})
        base.need(x["member"]=="positioning/previous-last-frame.png" and x["media_type"]=="image/png" and x["slot"]=="EXACT_PREVIOUS_LAST_FRAME_POSITIONING_IMAGE","positioning attachment format")
        base.need(x["to_clip_id"]==md["clip_id"] and x["to_shot_id"]==md["shot_ids"][0],"positioning target drift")
        for k in ("from_clip_id","from_shot_id","to_clip_id","to_shot_id"):base.ident(x[k])
        for k in ("sha256","receipt_sha256","frame_review_sha256","prior_packet_sha256","prior_media_sha256","next_base_packet_sha256","policy_sha256"):base.pin(x[k])
        frame=ps.pop(x["member"]);base.ishash(frame,x["sha256"]);base.media_header(frame,"image/png")
    p=dict(md);p["schema"]="local-shot-packet/1";p.pop("positioning");p.pop("transition_mode");p.pop("transition_policy_sha256")
    old=base.write_zip({"packet.json":base.dump(p),"visual.txt":ps.pop("visual.txt"),**{r["member"]:ps.pop(r["member"]) for r in p["references"]}})
    ps.pop("packet.json");base.need(not ps,"unlisted packet member")
    base.parse_packet(old)
    if x is not None:base.ishash(old,x["next_base_packet_sha256"]);base.need(x["policy_sha256"]==md["transition_policy_sha256"],"positioning policy differs")
    return md
def base_packet(packet):
    md=parse_packet(packet)
    if md["schema"]=="local-shot-packet/1":return packet
    ps=_parts(packet);p=dict(md);p["schema"]="local-shot-packet/1";p.pop("positioning");p.pop("transition_mode");p.pop("transition_policy_sha256")
    return base.write_zip({"packet.json":base.dump(p),"visual.txt":ps["visual.txt"],**{r["member"]:ps[r["member"]] for r in p["references"]}})
# This exact base reconstruction is used by a successor's extraction; the current edge is validated separately.
def validate_prior_base(packet,verified_report,contract,plan,candidate,manifest,files,*,policy,policy_sha256):
    from continuity import route
    md=parse_packet(packet);r=route(contract,plan,policy,policy_sha256,md["clip_id"])
    base.need(md["schema"]=="local-shot-packet/2" and md["transition_mode"]==r["mode"] and md["transition_policy_sha256"]==policy_sha256,"prior packet must be actual V14 handoff for current transition, not base-only")
    base.validate_packet_against_inputs(base_packet(packet),verified_report,contract,plan,candidate,manifest,files,allow_v14=True)
    return md
def observation(packet,media):
    md=parse_packet(packet);q=base.observation(base_packet(packet),media)
    q["packet_sha256"]=base.h(packet)
    return q
def validate_local_observation(report,media,packet):
    q=observation(packet,media);base.need(base.dump(base.loads(report))==base.dump(q),"local observation mismatches actual packet/media");return q
GATE_STATES={
 "source_structure":{"STRUCTURE_OK_NOT_RENDERED"},
 "geometry":{"GEOMETRY_OK_PLAN_ONLY","GEOMETRY_NOT_REQUESTED"},
 "temporal":{"PASS_STRUCTURED","NOT_REQUIRED"},
 "cross_geometry_temporal":{"CROSS_GEOMETRY_TEMPORAL_OK_PLAN_ONLY","CROSS_GEOMETRY_TEMPORAL_NOT_REQUESTED"},
 "identity_routing":{"PASS","NOT_REQUESTED"},
 "scoped_style":{"SCOPED_STYLE_COPY_BOUND_PLAN_ONLY"},
 "adopted_asset_ids":{"ADOPTED_ASSET_SHOT_IDS_MATCH_PLAN_ONLY"},
 "blocking_and_scale":{"BLOCKING_CONFIGURED_PLAN_ONLY"},
 "global_scale":{"ONE_WORLD_SCALE_PLAN_ONLY","COMMON_METRIC_SCALE_PLAN_ONLY_SEPARATE_ORIGINS","COMMON_RELATIVE_SCALE_DECLARED_PLAN_ONLY_SEPARATE_ORIGINS","GLOBAL_COMPARISON_EXPLICITLY_INAPPLICABLE_DECLARATION"},
 "aesthetic_intent":{"AESTHETIC_INTENT_BOUND_PLAN_ONLY"},
 "transition_plan":{"TRANSITION_POLICY_BOUND_PLAN_ONLY"}}
GATES=set(GATE_STATES)
MODULES={"checkpoints.py","blocking.py","aesthetic.py","continuity.py","asset_handoff.py","asset_handoff_v14.py","verified_plan.py","validate_plan.py","geometry.py","temporal.py","compiler.py","identity.py","style.py","asset_scope.py"}
def _implementation_hashes():
    # The strict handoff is packaged beside the locally trusted reviewed implementation.
    d=Path(__file__).resolve().parent
    return {k:base.h(base.read(d/k,base.MAX_TEXT)) for k in MODULES}
def require_strict_review_report(v,contract,policy,files):

    c=base.loads(contract); b=v.get("binding",{});cp=v.get("checkpoint_plan_only",{})
    base.need(c.get("quality_profile")=="v14" and v.get("quality_profile")=="v14" and b.get("transition_policy_sha256")==base.h(policy),"strict reviewed V14 report does not bind this transition policy")
    base.need(cp.get("schema")=="v14-checkpoint-plan/1" and cp.get("status")=="PLAN_CHECKPOINTS_READY_NOT_RENDERED"
              and cp.get("unrun_gate_ids")==[] and cp.get("blockers")==[],"strict V14 checkpoint plan not ready")
    encoded=json.dumps(cp,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    base.need(b.get("checkpoint_plan_report_sha256")==base.h(encoded),"checkpoint report digest differs")
    g=cp.get("gates")
    base.need(type(g) is dict and set(g)==GATES,"required checkpoint roster differs")
    for name,q in g.items():
        base.need(type(q) is dict and q.get("ready_for_text") is True and q.get("scope")=="DECLARED_PLAN_ONLY"
                  and type(q.get("status")) is str and q["status"] in GATE_STATES[name]
                  and type(q.get("report")) is dict and q["report"].get("status")==q["status"],
                  "contradictory or not-ready checkpoint: "+name)
    cb=cp.get("binding",{})
    for key in ("contract_sha256","plan_sha256","style_sha256","transition_policy_sha256","aesthetic_intent_sha256"):
        base.pin(b.get(key));base.need(cb.get(key)==b[key],"checkpoint/verified binding mismatch: "+key)
    base.need(b["contract_sha256"]==base.h(contract),"checkpoint contract bytes differ")
    impl=_implementation_hashes()
    base.need(b.get("implementation_sha256")==impl and cp.get("binding",{}).get("implementation_sha256")==impl,"current V14 implementation differs from verified checkpoint binding")
    for k in ("aesthetic_intent_sha256","transition_policy_sha256"):base.pin(b.get(k))
    maps=cp.get("planned_map_sha256",{})
    base.need(type(maps) is dict,"invalid planned map digest roster")
    hashes=set(map(base.pin,maps.values()))
    base.need(not any(base.h(x) in hashes for x in files.values()),"automatically planned QA map cannot be attached as actual reference")

    base.need(v.get("aesthetic_text_review",{}).get("status")=="AESTHETIC_TEXT_REVIEW_DECLARED_NOT_RENDERED","independent aesthetic text review missing")
    base.pin(v.get("aesthetic_review_sha256"))
    return cp

def built_packet(verified_report,contract,plan,candidate,manifest,files,clip,*,policy,policy_sha256,continuity_inputs=None):
    from continuity import route,validate_reference
    r=route(contract,plan,policy,policy_sha256,clip)
    # Require the verified plan/report to have adopted exactly this policy. V1.4 verifier reports
    # are integrated by the production lane; the frozen field is enforced here too.
    v=base.loads(verified_report)
    require_strict_review_report(v,contract,policy,files)
    old,md=base.built_packet(verified_report,contract,plan,candidate,manifest,files,clip,allow_v14=True)
    md["schema"]="local-shot-packet/2";md["transition_mode"]=r["mode"];md["transition_policy_sha256"]=base.h(policy);md["positioning"]=None
    if r["mode"]!="carry":
        base.need(continuity_inputs in (None,{}),"start/hard-cut cannot attach previous positioning frame")
        ps=_parts(old);ps["packet.json"]=base.dump(md);packet=base.write_zip(ps);parse_packet(packet);return packet,md
    base.need(type(continuity_inputs) is dict,"required actual predecessor frame evidence missing (do not send)")
    allowed={"prior_packet","prior_packet_sha256","prior_media","prior_media_sha256","prior_observation","prior_assessment","prior_assessment_sha256","frame","receipt","receipt_sha256","frame_review","frame_review_sha256"}
    base.need(set(continuity_inputs)==allowed,"continuity evidence missing/extra; not a plan/image substitute")
    z=validate_reference(**continuity_inputs,contract=contract,plan=plan,policy=policy,policy_sha256=policy_sha256,next_clip_id=clip,
                         next_packet=old,next_packet_sha256=base.h(old),verified_report=verified_report,
                         verified_report_sha256=base.h(verified_report),candidate=candidate,manifest=manifest,manifest_sha256=base.h(manifest),files=files)
    md["schema"]="local-shot-packet/2";md["positioning"]={"member":"positioning/previous-last-frame.png","media_type":"image/png","sha256":z["reference_sha256"],
          "slot":z["slot"],"from_clip_id":z["from_clip_id"],"from_shot_id":z["from_shot_id"],"to_clip_id":z["to_clip_id"],"to_shot_id":z["to_shot_id"],
          "receipt_sha256":z["receipt_sha256"],"frame_review_sha256":z["frame_review_sha256"],"prior_packet_sha256":z["prior_packet_sha256"],
          "prior_media_sha256":z["prior_media_sha256"],"next_base_packet_sha256":base.h(old),"policy_sha256":base.h(policy)}
    ps=_parts(old);ps["packet.json"]=base.dump(md);ps[md["positioning"]["member"]]=z["reference_png"]
    packet=base.write_zip(ps);base.need(len(packet)<=base.MAX_PACKET,"positioning packet exceeds size limit")
    parse_packet(packet);return packet,md
def validate_packet_against_inputs(packet,verified_report,contract,plan,candidate,manifest,files,*,policy,policy_sha256,continuity_inputs=None):
    md=parse_packet(packet)
    expected,_=built_packet(verified_report,contract,plan,candidate,manifest,files,md["clip_id"],policy=policy,policy_sha256=policy_sha256,continuity_inputs=continuity_inputs)
    base.need(packet==expected,"packet differs from actual recomputed v14 planned refs and decoded predecessor")
    return md
def attachment_members(md):
    """Exactly ordered selected files: positioning first distinct from map or static asset."""
    return ([md["positioning"]["member"]] if md.get("positioning") else [])+[r["member"] for r in md["references"]]
def attachment_hashes(md):
    return ([md["positioning"]["sha256"]] if md.get("positioning") else [])+[r["sha256"] for r in md["references"]]
def check_readback(packet,readback,attachments):
    md=parse_packet(packet);base.ishash(readback,md["prompt_sha256"]);hashes=attachment_hashes(md)
    base.need(len(attachments)==len(hashes),"readback missing/reordered positioning or ordinary attachments")
    for b,sha in zip(attachments,hashes):base.ishash(b,sha)
    return dict(status="LOCAL_READBACK_BYTES_MATCH",packet_sha256=base.h(packet),prompt_sha256=md["prompt_sha256"],
                ordered_ref_sha256=hashes,ordered_member=attachment_members(md),positioning_slot=(md.get("positioning") or {}).get("slot"),
                renderer="NOT_RUN",platform_receipt="UNVERIFIED")

def load_continuity_args(a):
    out={}
    for k in ("prior_packet","prior_media","prior_observation","prior_assessment","frame","receipt","frame_review"):
        val=getattr(a,k)
        if val is not None:out[k]=base.read(val,base.MAX_MEDIA if k=="prior_media" else base.MAX_PACKET if k=="prior_packet" else base.MAX_IMG if k=="frame" else base.MAX_TEXT)
    for k in ("prior_packet","prior_media","prior_assessment","receipt","frame_review"):
        v=getattr(a,k+"_sha256")
        if v is not None:out[k+"_sha256"]=v
    return out or None

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(required=True,dest="op")
    for op in ("base","pack","check","receipt","observe","review"):
        q=sub.add_parser(op)
        if op in ("pack","base"):
            for k in ("contract","plan","candidate","report","report-sha256","clip","manifest","manifest-sha256"):q.add_argument("--"+k,required=True)
            q.add_argument("--file",action="append",default=[],metavar="ID=PATH")
            if op=="pack":
                q.add_argument("--policy",required=True);q.add_argument("--policy-sha256",required=True)
                for k in ("prior-packet","prior-packet-sha256","prior-media","prior-media-sha256","prior-observation","prior-assessment","prior-assessment-sha256","frame","receipt","receipt-sha256","frame-review","frame-review-sha256"):q.add_argument("--"+k)
        else:
            q.add_argument("--packet",required=True);q.add_argument("--packet-sha256",required=True)
        if op=="receipt":
            q.add_argument("--readback",required=True);q.add_argument("--attachment",action="append",default=[])
        if op in ("observe","review"):q.add_argument("--media",required=True)
        if op=="review":
            for k in ("observation","assessment","assessment-sha256"):q.add_argument("--"+k,required=True)
        if op!="check":q.add_argument("--out",required=True)
    a=p.parse_args(argv)
    try:
        if a.op in ("pack","base"):
            va=base.read(a.report,base.MAX_TEXT);base.ishash(va,a.report_sha256);m=base.read(a.manifest,base.MAX_TEXT);base.ishash(m,a.manifest_sha256)
            c,pl,ca=(base.read(getattr(a,k),base.MAX_TEXT) for k in ("contract","plan","candidate"));f=base.input_map(a.file)
            if a.op=="base":
                # Internal non-send bundle for later independent review of the exact next objective.
                packet,md=base.built_packet(va,c,pl,ca,m,f,a.clip,allow_v14=True)
                r={"status":"BASE_PACKET_FOR_INDEPENDENT_ALIGNMENT_REVIEW_NOT_SEND_READY","packet_sha256":base.h(packet),"clip_id":a.clip}
            else:
                packet,md=built_packet(va,c,pl,ca,m,f,a.clip,policy=base.read(a.policy,base.MAX_TEXT),policy_sha256=a.policy_sha256,continuity_inputs=load_continuity_args(a))
                r={"status":"LOCAL_V14_PACKET_READY_NOT_SENT","packet_sha256":base.h(packet),"clip_id":a.clip,"ordered_members":attachment_members(md),"positioning_slot":(md.get("positioning") or {}).get("slot")}
            base.emit(a.out,packet)
        else:
            packet=base.read(a.packet,base.MAX_PACKET);base.ishash(packet,a.packet_sha256);md=parse_packet(packet)
            if a.op=="check":r={"status":"LOCAL_PACKET_PIN_MATCH_STRUCTURE_ONLY","packet_sha256":base.h(packet),"clip_id":md["clip_id"],"ordered_members":attachment_members(md)}
            elif a.op=="receipt":r=check_readback(packet,base.read(a.readback,base.MAX_TEXT),[base.read(x,base.MAX_IMG) for x in a.attachment]);base.emit(a.out,base.dump(r))
            else:
                media=base.read(a.media,base.MAX_MEDIA)
                if a.op=="observe":r=observation(packet,media)
                else:
                    from continuity import _validate_prior_review
                    o=base.read(a.observation,base.MAX_TEXT);q=validate_local_observation(o,media,packet);ab=base.read(a.assessment,base.MAX_TEXT)
                    assessment=_validate_prior_review(ab,a.assessment_sha256,o,media,packet,q)
                    r={"status":"SCOPED_ENDPOINT_ACCEPTANCE_RECORDED_NOT_GLOBAL","packet_sha256":base.h(packet),"media_sha256":base.h(media),"assessment_sha256":base.h(ab),"clip_id":md["clip_id"],"reviewer_identity":"NOT_AUTHENTICATED","renderer_origin":"UNVERIFIED","checks":assessment["checks"]}
                base.emit(a.out,base.dump(r))
        r.update(platform_receipt=r.get("platform_receipt","NOT_SENT"),renderer_origin=r.get("renderer_origin","UNVERIFIED"));print(base.dump(r).decode(),end="");return 0
    except (ValueError,KeyError,TypeError,OSError,IndexError,AttributeError,RuntimeError,UnicodeError,zipfile.BadZipFile) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"platform_receipt":"NOT_SENT"},ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
