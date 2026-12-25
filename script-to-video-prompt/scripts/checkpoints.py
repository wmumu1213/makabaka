#!/usr/bin/env python3
"""V1.4 separate inspection checkpoints. Plans are not real image/video evidence."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

LIMIT = 12 * 1024 * 1024
IMAGE_LIMIT = 20 * 1024 * 1024
MAX_FILES = 100
READY = "PLAN_CHECKPOINTS_READY_NOT_RENDERED"
IMPLEMENTATIONS = ("checkpoints.py", "blocking.py", "aesthetic.py", "continuity.py", "asset_handoff.py", "asset_handoff_v14.py",
                   "verified_plan.py", "validate_plan.py", "geometry.py", "temporal.py", "compiler.py", "identity.py", "style.py", "asset_scope.py")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
MAP = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,143}\.(svg|png)\Z")
GATE_IDS=("source_structure","geometry","temporal","cross_geometry_temporal","identity_routing",
          "scoped_style","adopted_asset_ids","blocking_and_scale","global_scale","aesthetic_intent","transition_plan")


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def pairs(items):
    out = {}
    for k, v in items:
        need(k not in out, "duplicate JSON key: "+k)
        out[k] = v
    return out


def parsed(raw):
    need(type(raw) is bytes and 0 < len(raw) <= LIMIT, "bounded UTF-8 JSON bytes required")
    result = json.loads(raw.decode(), object_pairs_hook=pairs, parse_constant=lambda _: need(False, "nonfinite number"))
    need(type(result) is dict, "JSON object required")
    return result


def read(path, limit=LIMIT):
    with Path(path).open("rb") as f:
        b = f.read(limit+1)
    need(len(b) <= limit, "input exceeds size limit")
    return b


def load_reference_args(args):
    out = {}
    need(type(args) is list and len(args) <= MAX_FILES, "too many visual reference files")
    for item in args:
        ident, sep, path = item.partition("=")
        need(bool(sep and ID.fullmatch(ident) and ident not in out and path), "expected distinct ID=FILE")
        out[ident] = read(path,IMAGE_LIMIT)
    need(sum(map(len,out.values())) <= 300*1024*1024, "visual reference files exceed aggregate size limit")
    return out


def evaluate_plan(contract_bytes, plan_bytes, style_bytes, policy_bytes, policy_sha256,
                  intent_bytes, reference_files=None, *, only=None):
    """Independent checkpoints. Returns report and locally planned SVG artifacts, never media."""
    import validate_plan
    import geometry
    import temporal
    import asset_scope
    import style
    import blocking
    import aesthetic
    import continuity
    import compiler
    c,p = (parsed(b) for b in (contract_bytes, plan_bytes))
    need(c.get("quality_profile")=="v14","v14 contract marker required")
    need(p.get("contract_sha256")==sha(contract_bytes),"plan bound to a different contract")
    need(only is None or (type(only) is list and bool(only) and set(only)<=set(GATE_IDS) and len(only)==len(set(only))),
         "unknown or duplicate selected checkpoint")
    selected=set(GATE_IDS if only is None else only)
    need(style_bytes is not None or not (selected & {"identity_routing","scoped_style","aesthetic_intent"}),"selected checkpoint needs exact scoped style bytes")
    s=parsed(style_bytes) if style_bytes is not None else None
    need(policy_bytes is not None or "transition_plan" not in selected,"selected checkpoint needs transition policy")
    need((policy_bytes is None and policy_sha256 is None) or (type(policy_bytes) is bytes and sha(policy_bytes)==policy_sha256),"transition policy pin mismatch")
    need(intent_bytes is not None or "aesthetic_intent" not in selected,"selected checkpoint needs adopted aesthetic intent")
    refs = {} if reference_files is None else reference_files
    need(type(refs) is dict and len(refs)<=MAX_FILES and all(type(k) is str and ID.fullmatch(k) and type(v) is bytes and len(v)<=IMAGE_LIMIT for k,v in refs.items()), "invalid aesthetic reference file bytes")
    need(sum(map(len,refs.values()))<=300*1024*1024,"aesthetic reference bytes exceed aggregate limit")
    gates, blockers, maps, cache = {}, [], {}, {}
    def dep(label, fn):
        if label not in cache:
            cache[label]=fn()
        return cache[label]
    def source_structure():
        return dep("source_structure",lambda:validate_plan.validate(c,contract_bytes,p,sha(contract_bytes)))
    def geometry_plan():
        return dep("geometry",lambda:geometry.validate_geometry(c.get("geometry"),p.get("geometry"),p["shots"],c["events"]))
    def temporal_plan():
        return dep("temporal",lambda:temporal.validate_temporal(c,p))
    def scoped_style():
        return dep("scoped_style",lambda:style.compile_style(s,c,p))
    def record(label, fn, ready):
        if label not in selected:
            return
        try:
            result = fn()
            need(type(result) is dict and type(result.get("status")) is str,"checkpoint returned no typed result")
            ok = result["status"] in ready
            gates[label] = {"status": result["status"], "ready_for_text": ok,
                            "scope":"DECLARED_PLAN_ONLY", "report": result}
            if not ok:
                blockers.append(label+": "+result["status"])
        except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,ArithmeticError,OSError,RecursionError) as err:
            gates[label] = {"status":"BLOCKED","ready_for_text":False,"scope":"DECLARED_PLAN_ONLY","reason":str(err)}
            blockers.append(label+": "+str(err))
    # Every applicable checkpoint has a specific result. No weighted sum or art grade.
    record("source_structure",source_structure,{"STRUCTURE_OK_NOT_RENDERED"})
    record("geometry",geometry_plan,{"GEOMETRY_OK_PLAN_ONLY","GEOMETRY_NOT_REQUESTED"})
    record("temporal",temporal_plan,{"PASS_STRUCTURED","NOT_REQUIRED"})
    def cross():
        from verified_plan import cross_phase_geometry
        result,blocked,pending=cross_phase_geometry(c,p,geometry_plan(),temporal_plan(),None)
        if blocked or pending:
            return {"status":"UNVERIFIED","detail":result,"blockers":blocked,"unverified":pending}
        return result
    record("cross_geometry_temporal",cross,{"CROSS_GEOMETRY_TEMPORAL_OK_PLAN_ONLY","CROSS_GEOMETRY_TEMPORAL_NOT_REQUESTED"})
    def identities():
        need("shot_identities" in c and type(c["shot_identities"]) is list,"explicit identity roster required")
        return compiler.prepare_with_identity(c,p,source_structure(),geometry_plan(),temporal_plan(),
                strict=True,quality_profile="v13",style_copies=scoped_style()[0])[1]
    record("identity_routing",identities,{"PASS","NOT_REQUESTED"})
    record("scoped_style",lambda:scoped_style()[1],{"SCOPED_STYLE_COPY_BOUND_PLAN_ONLY"})
    record("adopted_asset_ids",lambda:asset_scope.validate_asset_scope(c,p),{"ADOPTED_ASSET_SHOT_IDS_MATCH_PLAN_ONLY"})
    def blocking_report():
        result, art=dep("blocking_and_scale_raw",lambda:blocking.build_blocking_packet(c,p,geometry_plan()))
        need(type(art) is dict and len(art)<=MAX_FILES and all(type(k) is str and MAP.fullmatch(k) and type(v) is bytes and len(v)<=LIMIT for k,v in art.items()),"blocking map roster malformed")
        map_pins={sha(b) for b in art.values()}
        need(not any(a.get("sha256") in map_pins for a in c.get("assets",[])),
             "blocking QA map must never be a visual generator attachment")
        maps.update(art)
        return result
    record("blocking_and_scale",blocking_report,{"BLOCKING_CONFIGURED_PLAN_ONLY"})
    def global_scale():
        result,art=dep("blocking_and_scale_raw",lambda:blocking.build_blocking_packet(c,p,geometry_plan()))
        gs=result["global_scale"];gp=result["global_proportions"]
        # A single global-proportions diagnosis still emits the requested scale drawings.
        for item in gp.get("artifacts",[]):
            name=item["name"]
            need(MAP.fullmatch(name) and sha(art[name])==item["sha256"],"global map digest differs")
            maps[name]=art[name]
        status=gs["status"]
        base={"map_scale":gs,"recurring_entity_dimensions":gp,"scope":"Declared common width/height/depth and units; camera projection is not actual object scale."}
        need(gp["status"]=="GLOBAL_PROPORTIONS_MATCH_PLAN_ONLY","global recurring identities/dimension roster incomplete")
        exception=c.get("blocking_global_scale_exception")
        if status in {"ONE_WORLD_SCALE_PLAN_ONLY","COMMON_METRIC_SCALE_PLAN_ONLY_SEPARATE_ORIGINS","COMMON_RELATIVE_SCALE_DECLARED_PLAN_ONLY_SEPARATE_ORIGINS"}:
            need(exception is None,"global scale exception is not applicable to comparable worlds")
            return {"status":status,**base}
        if status!="PER_WORLD_ONLY_NO_CROSS_WORLD_SCALE":
            return {"status":"GLOBAL_SCALE_UNVERIFIED",**base}
        if exception is None:
            return {"status":"GLOBAL_COMPARISON_NOT_CONFIGURED",**base}
        need(type(exception) is dict and set(exception)=={"world_ids","source_event_ids","author","reviewer","reason"},
             "global scale exception must independently lock world roster, source anchors, distinct roles and reason")
        world_shots={}
        for sh in p["shots"]:
            for wid in c["blocking_scope"].get(sh["id"],{}):
                world_shots.setdefault(wid,set()).update(sh["events"])
        worlds=exception["world_ids"];ev=exception["source_event_ids"]
        need(type(worlds) is list and len(worlds)==len(set(worlds)) and set(worlds)==set(world_shots),
             "global scale exception scope differs from mapped world roster")
        need(type(ev) is list and len(ev)==len(set(ev)) and set(ev)<=set.union(*world_shots.values()) and all(set(ev)&x for x in world_shots.values()),
             "global scale exception needs source anchors spanning every incomparable world")
        need(all(type(exception[k]) is str and exception[k].strip() for k in ("author","reviewer","reason")) and
             exception["author"].strip().casefold()!=exception["reviewer"].strip().casefold(),
             "global scale exception needs distinct independent reviewer and concrete reason")
        return {"status":"GLOBAL_COMPARISON_EXPLICITLY_INAPPLICABLE_DECLARATION","exception":exception,**base}
    record("global_scale",global_scale,{"ONE_WORLD_SCALE_PLAN_ONLY","COMMON_METRIC_SCALE_PLAN_ONLY_SEPARATE_ORIGINS",
           "COMMON_RELATIVE_SCALE_DECLARED_PLAN_ONLY_SEPARATE_ORIGINS","GLOBAL_COMPARISON_EXPLICITLY_INAPPLICABLE_DECLARATION"})
    def aesthetic_report():
        result=aesthetic.prepare_plan(contract_bytes,plan_bytes,style_bytes,intent_bytes,refs)
        need(result.get("criteria_status")=="CRITERIA_CONFIGURED_PLAN_ONLY",
             "aesthetic intent criteria not configured for actual clip roster")
        return result
    record("aesthetic_intent",aesthetic_report,{"AESTHETIC_INTENT_BOUND_PLAN_ONLY"})
    def transition_report():
        clips=list(dict.fromkeys(x["clip_id"] for x in p["shots"]))
        need(bool(clips),"no generation clip")
        routes={cid:continuity.route(contract_bytes,plan_bytes,policy_bytes,policy_sha256,cid) for cid in clips}
        need(all(type(r) is dict and r.get("mode") in {"start","carry","hard_cut"} for r in routes.values()), "transition route unresolved")
        return {"status":"TRANSITION_POLICY_BOUND_PLAN_ONLY","routes":routes,
                "scope":"Carry routes require exact independently accepted prior local frame and packet at actual handoff. No frame has been generated by this check."}
    record("transition_plan",transition_report,{"TRANSITION_POLICY_BOUND_PLAN_ONLY"})
    return ({"schema":"v14-checkpoint-plan/1","status":"BLOCKED" if blockers else ("DIAGNOSTIC_ONLY_NOT_RELEASE" if only is not None else READY),
             "unrun_gate_ids":[n for n in GATE_IDS if n not in selected],
             "binding":{"contract_sha256":sha(contract_bytes),"plan_sha256":sha(plan_bytes),
                        "style_sha256":sha(style_bytes) if style_bytes is not None else None,"transition_policy_sha256":policy_sha256,
                        "aesthetic_intent_sha256":sha(intent_bytes) if intent_bytes is not None else None,
                        "reference_sha256":{k:sha(v) for k,v in refs.items()},
                        "implementation_sha256":{n:sha(Path(__file__).with_name(n).read_bytes()) for n in IMPLEMENTATIONS}},
             "gates":gates,"blockers":blockers,"planned_map_sha256":{n:sha(b) for n,b in maps.items()},
             "text_review_status":"NOT_RUN","media_status":"NOT_RUN","actual_aesthetic_status":"NOT_ASSESSED",
             "scope":"Each gate concerns declared plan inputs only; source and actual candidate must receive distinct independent review. No media evidence or aesthetics score."},maps)


def validate_render_chain(routes, imported, edges):
    """Cross-check actual packet/media/observation pins of simultaneously imported predecessors.

    Each individual packet and edge must already have passed exact re-decode and
    wrapper verification. This adds set-level consistency, not media quality.
    """
    need(type(routes) is dict and bool(routes) and type(imported) is dict and type(edges) is dict,
         "malformed media chain input")
    need(set(imported)<=set(routes) and set(edges)=={cid for cid in imported if routes[cid]["mode"]=="carry"},
         "edge roster differs from actual carry import scope")
    fields={"packet","media","observation"}
    for cid,b in imported.items():
        need(type(b) is dict and set(b)==fields and all(type(x) is str and re.fullmatch(r"[0-9a-f]{64}",x) for x in b.values()),
             "invalid imported media pins: "+cid)
    checks={}; missing=[]
    for cid in sorted(edges):
        prior=routes[cid]["from_clip_id"]
        expected=edges[cid]
        need(prior in routes and type(expected) is dict and set(expected)==fields,
             "carry route lacks exact predecessor pin set")
        if prior in imported:
            need(imported[prior]==expected,"carry edge predecessor versions disagree with imported clip "+prior)
            checks[cid]={"from_clip_id":prior,"status":"EXACT_INCLUDED_PRIOR_PINS_MATCH"}
        else:
            checks[cid]={"from_clip_id":prior,"status":"PRIOR_EDGE_SOURCE_ONLY_NOT_INCLUDED"}
            missing.append(prior)
    unobserved=[cid for cid in routes if cid not in imported]
    return {"schema":"v14-media-chain-coverage/1",
            "status":"NO_IMPORTED_MEDIA" if not imported else "PARTIAL_LOCAL_CHAIN_NOT_VIDEO_ACCEPTANCE" if unobserved or missing else "ALL_LOCAL_CHAIN_PINS_MATCH_NOT_VIDEO_ACCEPTANCE",
            "edges":checks,"unobserved_clip_ids":unobserved,"edge_source_only_clip_ids":sorted(set(missing)),
            "whole_project_media_pins_consistent":bool(imported and not unobserved and not missing),
            "actual_visual_quality":"NOT_ASSESSED","provider_origin":"UNVERIFIED"}

def verify_aesthetic_review(report, candidate, review, review_sha256):
    import aesthetic
    need(report.get("schema")=="v14-checkpoint-plan/1" and report.get("status")==READY,"v14 planning checkpoints not ready")
    need(sha(review)==review_sha256,"aesthetic review pin mismatch")
    ans=aesthetic.validate_text_review(report["gates"]["aesthetic_intent"]["report"],candidate,review,review_sha256)
    need(ans.get("status")=="AESTHETIC_TEXT_REVIEW_DECLARED_NOT_RENDERED","independent aesthetic-text checkpoint not accepted")
    return ans


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    source_cmd=sub.add_parser("source",help="independent exact source byte/span diagnosis, not semantic approval")
    for k in ("source","contract"):
        source_cmd.add_argument("--"+k,type=Path,required=True)
        source_cmd.add_argument("--"+k+"-sha256",required=True)
    for name in ("plan","aesthetic-text"):
        cmd=sub.add_parser(name)
        for n in ("contract","plan","style","transition-policy","aesthetic-intent"):
            required=n in {"contract","plan"} or name=="aesthetic-text"
            cmd.add_argument("--"+n,required=required,type=Path)
            cmd.add_argument("--"+n+"-sha256",required=required)
        cmd.add_argument("--aesthetic-ref",action="append",default=[],metavar="ID=FILE")
        cmd.add_argument("--out-dir",type=Path)
        if name=="plan":
            cmd.add_argument("--only",choices=GATE_IDS,action="append",help="run only selected inspection(s); never authorizes release")
        if name=="aesthetic-text":
            cmd.add_argument("--candidate",type=Path,required=True)
            cmd.add_argument("--candidate-sha256",required=True)
            cmd.add_argument("--aesthetic-review",type=Path,required=True)
            cmd.add_argument("--aesthetic-review-sha256",required=True)
    a=p.parse_args()
    try:
        if a.command=="source":
            import validate_plan
            cb=read(a.contract);raw=read(a.source);c=parsed(cb)
            need(sha(cb)==a.contract_sha256 and sha(raw)==a.source_sha256,"source/contract external pin mismatch")
            need(c.get("quality_profile")=="v14" and c.get("source_text","").encode()==raw,
                 "exact source bytes differ from V14 contract")
            validate_plan.contract_of(c,None)
            print(json.dumps({"status":"SOURCE_BYTES_AND_SPANS_MATCH_NOT_SEMANTIC_REVIEW",
                              "source_sha256":sha(raw),"contract_sha256":sha(cb),
                              "scope":"Source byte and span diagnostic only; no coverage, text, or media approval."},ensure_ascii=False))
            return 0
        raw=[]
        for k in ("contract","plan","style","transition_policy","aesthetic_intent"):
            path,pin=getattr(a,k),getattr(a,k+"_sha256")
            need(bool(path)==bool(pin),k+": exact path and pin must be specified together")
            b=read(path) if path is not None else None
            if b is not None:need(sha(b)==pin,k+": external pin mismatch")
            raw.append(b)
        report,maps=evaluate_plan(*raw[:4], a.transition_policy_sha256, raw[4],load_reference_args(a.aesthetic_ref),only=getattr(a,"only",None))
        result=report
        if a.command=="aesthetic-text":
            b=read(a.candidate);need(sha(b)==a.candidate_sha256,"candidate pin mismatch")
            result={"status":"AESTHETIC_TEXT_CHECKPOINT_DECLARED_NOT_RENDERED",
                    "plan":report,"text":verify_aesthetic_review(report,b,read(a.aesthetic_review),a.aesthetic_review_sha256),
                    "scope":"Aesthetic-text checkpoint independently bound, not whole project or media acceptance."}
        if a.out_dir is not None:
            a.out_dir.mkdir(parents=True,exist_ok=False)
            (a.out_dir/"checkpoint-report.json").write_bytes(encoded(result))
            for n, data in maps.items():
                (a.out_dir/n).write_bytes(data)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False))
        return 0 if report["status"] in {READY,"DIAGNOSTIC_ONLY_NOT_RELEASE"} else 2
    except (ValueError,TypeError,ImportError,AttributeError,KeyError,IndexError,OSError,ArithmeticError,RecursionError) as err:
        print(json.dumps({"status":"BLOCKED","reason":str(err),"media_status":"NOT_RUN","actual_aesthetic_status":"NOT_ASSESSED"},ensure_ascii=False))
        return 2

if __name__=="__main__":
    sys.exit(main())
