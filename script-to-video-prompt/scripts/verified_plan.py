#!/usr/bin/env python3
"""V1.1 preparation and pinned text review; never a render/physical sign-off.

The external review pins are inputs of a separate reviewing workflow. This tool
does not authenticate reviewers or prove that they read the source or prompt.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import validate_plan as legacy
from geometry import validate_geometry
from temporal import validate_temporal
from compiler import prepare_with_identity as compile_candidate

ROOT = Path(__file__).resolve().parent
MODULES = ("verified_plan.py", "validate_plan.py", "geometry.py", "temporal.py", "compiler.py", "identity.py")
HEX = re.compile(r"[0-9a-f]{64}\Z")
OBSERVED_CHECKS = frozenset({
    "source_obligations", "actual_prompt_bytes", "spatial_and_continuity",
    "audio_dialogue_timing", "no_new_facts", "engine_and_missing_assets",
})
SOURCE_FIELDS = frozenset({
    "schema", "source_kind", "source_sha256", "original_source_sha256", "contract_sha256",
    "required_event_ids", "required_geometry_ids", "required_temporal_ids",
    "source_coverage", "geometry_coverage", "temporal_coverage", "scope_note", "unresolved",
})
SOURCE_FIELDS_V2 = SOURCE_FIELDS | {"required_identity_ids", "identity_coverage"}
TEXT_FIELDS = frozenset({"schema", "binding", "status", "scope_note", "observed_checks", "unresolved"})


def require(ok, message):
    if not ok:
        raise legacy.Invalid(message)


def raw_bytes(path, label):
    # Same bounded input policy as the legacy parser, without implicitly
    # normalizing line endings or Unicode. The prompt can slightly exceed a
    # plan's size; give compiled bytes a separate explicit limit.
    limit = 12 * 1024 * 1024 if label == "prompt" else legacy.LIMIT
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    require(len(raw) <= limit, f"{label}: file too large")
    return raw


def read_json(path, label):
    raw = raw_bytes(path, label)
    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=legacy.pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(legacy.Invalid("invalid JSON number")),
    ), raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def checked_pin(raw, pin, label):
    require(type(pin) is str and HEX.fullmatch(pin) is not None and sha(raw) == pin, f"{label}: external pin mismatch")


def id_set(value, label, pattern=legacy.ID):
    require(type(value) is list and all(type(x) is str and pattern.fullmatch(x) for x in value), f"{label}: expected id list")
    require(len(value) == len(set(value)), f"{label}: duplicate id")
    return set(value)


def nonempty_text(value, label):
    require(type(value) is str and bool(value.strip()), f"{label}: expected nonempty text")


def text_list(value, label):
    require(type(value) is list and all(type(x) is str and x.strip() for x in value), f"{label}: expected list of nonempty text")
    return value


def required_rows(c, parent, field):
    """A missing module is not an empty list of reviewed obligations."""
    obj = c.get(parent)
    if obj is None:
        return {}
    require(type(obj) is dict and type(obj.get(field)) is list, f"{parent}.{field}: expected list")
    rows = legacy.lookup(legacy.table(obj[field], f"{parent}.{field}"), parent)
    for key, row in rows.items():
        require(type(row.get("required")) is bool, f"{parent}.{key}: required must be explicit boolean")
    return {i: row["required"] for i, row in rows.items()}


def locked_source_review(args, c, contract_raw, source_raw, original_raw, expected, strict_identity=False):
    if args.source_review is None:
        require(args.source_review_sha256 is None, "source review pin without review file")
        return None, None, ["independently pinned source review missing"]
    sr, raw = read_json(args.source_review, "source-review")
    checked_pin(raw, args.source_review_sha256, "source-review")
    fields=SOURCE_FIELDS_V2 if strict_identity else SOURCE_FIELDS
    schema="script-video-source-review/2" if strict_identity else "script-video-source-review/1"
    require(type(sr) is dict and set(sr)==fields and sr["schema"]==schema,
            "source-review: unsupported/incomplete fields; strict shot identity requires /2")
    require(sr["source_sha256"] == sha(source_raw) and sr["contract_sha256"] == sha(contract_raw), "source-review: source/contract digest mismatch")
    require(sr["source_kind"] in ("original", "derived"), "source-review: invalid source_kind")
    if sr["source_kind"] == "derived":
        require(original_raw is not None, "source-review: derived source requires original bytes (--original-source)")
    else:
        require(original_raw is None or original_raw == source_raw, "source-review: original source mismatch")
    require(sr["original_source_sha256"] == sha(source_raw if original_raw is None else original_raw), "source-review: original source digest mismatch")
    nonempty_text(sr["scope_note"], "source-review.scope_note")
    unresolved = text_list(sr["unresolved"], "source-review.unresolved")
    pending = ["source-review unresolved: " + x for x in unresolved]
    for label, ids in expected.items():
        require(id_set(sr[f"required_{label}_ids"], f"source-review.required_{label}_ids") == ids,
                f"source-review: required_{label}_ids must match every frozen required obligation (no omissions or optional substitutions)")
    require(sr["source_coverage"] in ("reviewed", "incomplete"), "source-review: invalid source_coverage")
    if sr["source_coverage"] != "reviewed":
        pending.append("original source obligation coverage incomplete")
    for label in (("geometry","temporal","identity") if strict_identity else ("geometry","temporal")):
        value = sr[f"{label}_coverage"]
        require(value in ("required", "not_applicable", "unknown"), f"source-review: invalid {label}_coverage")
        require(value != "required" or bool(expected[label]), f"source-review: {label} marked required without any required obligation")
        require(value != "not_applicable" or not expected[label], f"source-review: {label} marked not applicable despite required obligations")
        if value == "unknown":
            pending.append(label + " applicability/coverage unknown")
    return sr, sha(raw), pending


def assess_module(report, rows, label):
    """Don't let an overall success label stand in for each locked predicate."""
    require(type(report) is dict and type(report.get("status")) is str and type(report.get("checks")) is list, f"{label}: validator returned malformed report")
    status = report["status"]
    if label == "geometry":
        allowed_status = {"GEOMETRY_OK_PLAN_ONLY", "GEOMETRY_FAIL", "GEOMETRY_UNVERIFIED", "GEOMETRY_NOT_REQUESTED"}
        hard_status = {"GEOMETRY_FAIL"}
        green_status = "GEOMETRY_OK_PLAN_ONLY"
        none_status = "GEOMETRY_NOT_REQUESTED"
    else:
        allowed_status = {"PASS_STRUCTURED", "BLOCKED", "NOT_REQUIRED", "UNVERIFIED"}
        hard_status = {"BLOCKED"}
        green_status = "PASS_STRUCTURED"
        none_status = "NOT_REQUIRED"
    require(status in allowed_status, f"{label}: unknown aggregate status {status}")
    blocked, pending = [], []
    seen = set()
    for row in report["checks"]:
        require(type(row) is dict and type(row.get("id")) is str and type(row.get("required")) is bool and row.get("status") in {"PASS", "FAIL", "BLOCKED", "UNVERIFIED"}, f"{label}: malformed check result")
        key, outcome = row["id"], row["status"]
        require(key not in seen, f"{label}: duplicate check result {key}")
        seen.add(key)
        if key in rows:
            require(row["required"] == rows[key], f"{label}: validator changed required flag {key}")
        else:
            # Validators may emit structural diagnostics outside the declared list,
            # but cannot add a successful obligation or pretend it was required.
            require(outcome != "PASS", f"{label}: unexpected PASS {key}")
        if outcome in {"FAIL", "BLOCKED"}:
            blocked.append(f"{label}: {key} {outcome}")
        elif outcome != "PASS" and (rows.get(key, row["required"]) or key not in rows):
            pending.append(f"{label}: {key} {outcome}")
    absent = set(rows) - seen
    if absent:
        pending.append(f"{label}: missing result(s) {', '.join(sorted(absent))}")
    if status in hard_status:
        blocked.append(f"{label}: {status}")
    any_required = any(rows.values())
    if any_required and status != green_status:
        pending.append(f"{label}: required scope is not affirmed ({status})")
    if status == none_status and rows:
        pending.append(f"{label}: obligations present but module reports no scope")
    if status == green_status and any_required and (blocked or pending):
        blocked.append(f"{label}: inconsistent aggregate success")
    return blocked, pending


# Cross-check independently validated declarations against one another.
# These tolerances are numerical equality tolerances, not accepted real-world
# motion/yaw allowances. Never infer an actor/entity correspondence from a name.
POSITION_EPS = 1e-6
ANGLE_EPS_DEG = 1e-4
ANGLE_EPS_VECTOR = 2 * math.sin(math.radians(ANGLE_EPS_DEG) / 2)


def _vec(v):
    if type(v) is not list or len(v) != 3 or any(type(n) not in (int, float) or not math.isfinite(n) for n in v):
        return None
    return tuple(v)


def _sub(a, b):
    return tuple(x-y for x,y in zip(a,b))


def _unit(v):
    n = math.hypot(*v)
    return tuple(x/n for x in v) if n > 1e-12 else None


def _cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _camera_sample(frame):
    cam = frame.get("camera")
    if type(cam) is not dict:
        return None,None
    pos, target, up = (_vec(cam.get(k)) for k in ("pos","target","up"))
    fw = _unit(_sub(target,pos)) if pos is not None and target is not None else None
    up = _unit(up) if up is not None else None
    right = _unit(_cross(fw,up)) if fw is not None and up is not None else None
    return pos, (fw,right) if fw is not None and right is not None else None


def cross_phase_geometry(c, p, geom_report, time_report, sr):
    """Compare only same-world samples within a declared static actor/camera phase."""
    cg, pg = c.get("geometry"), p.get("geometry")
    geometry_declared = cg is not None or pg is not None or (sr is not None and sr["geometry_coverage"] == "required")
    invalid_geometry = geom_report["status"] == "GEOMETRY_FAIL"
    frames = pg.get("frames", []) if type(pg) is dict and not invalid_geometry else []
    entities = cg.get("entities", {}) if type(cg) is dict and not invalid_geometry else {}
    worlds = cg.get("worlds", {}) if type(cg) is dict and not invalid_geometry else {}
    checks = []
    for item in time_report["checks"]:
        e = item.get("evidence", {})
        if item["status"] != "PASS" or e.get("kind") != "phase" or e.get("motion") != "static" or e.get("subject") not in ("actor","camera"):
            continue
        oid, subject = item["id"], e["subject"]
        lo, hi = e["window_ms"]
        sid = e["shot_ids"][0]
        row = {"id":oid, "required":bool(item["required"] and geometry_declared),
               "subject":subject, "subject_id":e.get("subject_id"), "shot_id":sid,
               "window_ms":[lo,hi], "status":"UNVERIFIED", "samples":[]}
        if not geometry_declared:
            row["reason"]="geometry not requested; this is a temporal declaration, not a measured static pose"
        elif invalid_geometry:
            row["reason"]="geometry invalid; cross-phase comparison unavailable"
        elif subject == "actor" and (e.get("subject_id") not in entities or entities[e.get("subject_id")].get("basis") == "unknown"):
            row["reason"]="actor static phase has no explicit trusted entity-id mapping"
        else:
            # A camera in a different or untrusted world cannot attest to this
            # shot. Derive the mapping only from this shot's required, passed
            # geometry predicates and their frozen world revisions. Never infer
            # a camera's scene from the mere existence of camera frames.
            related_worlds={g.get("world") for g in geom_report["checks"]
                if g.get("required") is True and g.get("status") == "PASS" and sid in g.get("shot_ids",[])
                and g.get("world") in worlds and worlds[g["world"]].get("basis") != "unknown"
                and g.get("world_revision") == worlds[g["world"]].get("revision")}
            target = e.get("subject_id")
            if subject == "actor":
                wanted_world = entities[target]["world"]
                if wanted_world not in related_worlds:
                    row["reason"]="mapped actor world has no trusted required geometry binding for this shot"
                    checks.append(row)
                    continue
            else:
                if len(related_worlds) != 1:
                    row["reason"]="camera world is not uniquely bound by trusted required geometry for this shot"
                    checks.append(row)
                    continue
                wanted_world=next(iter(related_worlds))
            row["world"]=wanted_world
            relevant = {}
            for f in frames:
                if f["shot_id"] != sid or not lo <= f["time_ms"] <= hi:
                    continue
                if wanted_world is not None and f["world"] != wanted_world:
                    continue
                relevant.setdefault(f["world"], []).append(f)
            if subject == "camera":
                # A world used only for prop geometry and with no camera samples
                # does not attest to a camera transform. Require at least one
                # explicitly modelled camera world, not an arbitrary world.
                relevant={w: ff for w,ff in relevant.items() if any(f.get("camera") is not None for f in ff)}
            unknown=not bool(relevant)
            moved=[]
            for world, ff in sorted(relevant.items()):
                ff=sorted(ff,key=lambda f:f["time_ms"])
                complete={lo,hi}<={f["time_ms"] for f in ff}
                anchor_pos=None
                anchor_orientation=None
                samples=[]
                for f in ff:
                    if subject == "camera":
                        pos, orientation = _camera_sample(f)
                    else:
                        pose=f.get("poses",{}).get(target)
                        pos=_vec(pose.get("pos")) if type(pose) is dict else None
                        orientation=pose.get("yaw_deg") if type(pose) is dict else None
                        if type(orientation) not in (int,float) or not math.isfinite(orientation):
                            orientation=None
                    if pos is None or orientation is None:
                        complete=False
                    samples.append({"time_ms":f["time_ms"],"position":pos,"orientation":orientation})
                    if pos is not None:
                        if anchor_pos is None:
                            anchor_pos=(f["time_ms"],pos)
                        elif math.dist(pos,anchor_pos[1]) > POSITION_EPS:
                            moved.append({"world":world,"from_ms":anchor_pos[0],"to_ms":f["time_ms"],"component":"position"})
                    if orientation is not None:
                        if anchor_orientation is None:
                            anchor_orientation=(f["time_ms"],orientation)
                        else:
                            ref=anchor_orientation[1]
                            differs = (abs((orientation-ref+180)%360-180)>ANGLE_EPS_DEG if subject=="actor" else
                                       any(math.dist(a,b)>ANGLE_EPS_VECTOR for a,b in zip(orientation,ref)))
                            if differs:
                                moved.append({"world":world,"from_ms":anchor_orientation[0],"to_ms":f["time_ms"],"component":"orientation"})
                row["samples"].append({"world":world,"complete_boundary_samples":complete,"samples":samples})
                unknown = unknown or not complete
            if moved:
                row["status"]="FAIL"
                row["reason"]="declared static phase contradicts movement in same-world planned keyframes"
                row["counterexamples"]=moved
            elif unknown:
                row["reason"]="same-world mapped position/orientation or exact boundary sample missing"
            else:
                row["status"]="PASS"
                row["reason"]="same-world mapped static pose agrees at declared temporal boundary and intermediate keyframes"
        checks.append(row)
    blocked=[f"cross geometry/temporal: {r['id']} static phase contradicts planned pose" for r in checks if r["status"]=="FAIL"]
    pending=[f"cross geometry/temporal: {r['id']} {r['reason']}" for r in checks if r["required"] and r["status"]=="UNVERIFIED"]
    status=("CROSS_GEOMETRY_TEMPORAL_FAIL" if blocked else
            "CROSS_GEOMETRY_TEMPORAL_UNVERIFIED" if any(r["status"]=="UNVERIFIED" for r in checks) else
            "CROSS_GEOMETRY_TEMPORAL_OK_PLAN_ONLY" if checks else "CROSS_GEOMETRY_TEMPORAL_NOT_REQUESTED")
    return {"status":status,"checks":checks,"position_equality_tolerance_world_units":POSITION_EPS,
            "orientation_equality_tolerance_degrees":ANGLE_EPS_DEG,
            "scope":"Declared sampled actor/camera transforms only; no actual pixels, between-keyframe motion, lens/focus, background movement, or image freeze observation."},blocked,pending


def prepare_inputs(args):
    c, contract_raw = read_json(args.contract, "contract")
    p, plan_raw = read_json(args.plan, "plan")
    checked_pin(contract_raw, args.contract_sha256, "contract")
    source_raw = raw_bytes(args.source, "source")
    original_raw = raw_bytes(args.original_source, "original-source") if args.original_source else None
    require(type(c) is dict and type(c.get("source_text")) is str and c["source_text"].encode("utf-8") == source_raw, "exact source bytes differ from frozen contract")
    # The legacy validator checks all its existing ledger, time and literal
    # invariants. Its status is not a geometric or linguistic approval.
    ledger = legacy.validate(c, contract_raw, p, args.contract_sha256, args.source)
    events = {e["id"] for e in c["events"] if e.get("required", True)}
    geometry_rows = required_rows(c, "geometry", "constraints")
    temporal_rows = required_rows(c, "temporal", "obligations")
    expected = {"event":events, "geometry":{i for i,v in geometry_rows.items() if v}, "temporal":{i for i,v in temporal_rows.items() if v}}
    style_path, style_pin = getattr(args,"style",None), getattr(args,"style_sha256",None)
    # Explicit opt-in cannot be dropped just by passing or omitting a style file.
    strict_style=bool(getattr(args,"require_style",False))
    require(bool(style_path) == bool(style_pin) == strict_style,
            "V1.3 requires --require-style --style and --style-sha256 together")
    style_sha, style_copies = None, None
    style_report = {"status":"LEGACY_STYLE_NOT_BOUND","clips":[],
                    "scope":"Legacy profile: no automatic scoped look transfer or style pin."}
    strict_v14 = bool(getattr(args,"require_checkpoints",False))
    require((c.get("quality_profile") == "v14") == strict_v14,
            "v14 contract must use --require-checkpoints; v14 cannot run on an older contract")
    pol_path, pol_pin = getattr(args,"transition_policy",None), getattr(args,"transition_policy_sha256",None)
    require(bool(pol_path) == bool(pol_pin) == strict_v14 and (not strict_v14 or strict_style),
            "v14 needs --require-checkpoints, strict scoped style and exact transition policy pin")
    intent_path,intent_pin=getattr(args,"aesthetic_intent",None),getattr(args,"aesthetic_intent_sha256",None)
    aest_refs=getattr(args,"aesthetic_ref",[])
    require(bool(intent_path) == bool(intent_pin) == strict_v14 and (strict_v14 or not aest_refs),
            "v14 requires pinned design intent and explicit optional aesthetic reference files")
    quality_profile = "v14" if strict_v14 else "v13" if strict_style else "legacy-v12"
    if strict_style:
        from style import compile_style
        style, style_raw = read_json(style_path, "style")
        checked_pin(style_raw, style_pin, "style")
        style_sha = sha(style_raw)
        from asset_scope import validate_asset_scope
        asset_scope_report = validate_asset_scope(c, p)
        style_copies, style_report = compile_style(style, c, p)
    strict_identity=bool(strict_style or args.require_identity or "shot_identities" in c)
    if strict_identity:
        identity_rows=legacy.lookup(legacy.table(c.get("shot_identities",[]),"shot_identities"),"shot identity id")
        expected["identity"]=set(identity_rows)
    sr, sr_sha, source_pending = locked_source_review(args, c, contract_raw, source_raw, original_raw, expected, strict_identity)
    if strict_identity and "shot_identities" not in c:
        source_pending.append("strict shot identity requires explicit contract.shot_identities list (may be empty when not applicable)")

    geom = validate_geometry(c.get("geometry"), p.get("geometry"), p["shots"], c["events"])
    temporal = validate_temporal(c, p)
    geom_blocked, geom_pending = assess_module(geom, geometry_rows, "geometry")
    time_blocked, time_pending = assess_module(temporal, temporal_rows, "temporal")
    cross, cross_blocked, cross_pending = cross_phase_geometry(c, p, geom, temporal, sr)
    blocked = geom_blocked + time_blocked + cross_blocked
    pending = source_pending + geom_pending + time_pending + cross_pending

    # Same compiler and validator implementation in both commands. No "alternate"
    # approved prose path; edit the plan and regenerate if a reviewer asks for edits.
    prompt, identity = compile_candidate(c, p, ledger, geom, temporal, strict=strict_identity, quality_profile="v13" if strict_v14 else quality_profile, style_copies=style_copies)
    if identity["status"]=="BLOCKED":
        blocked.append("shot identity: invalid or unauthorized display mapping")
    elif identity["status"]=="UNVERIFIED":
        pending.append("shot identity: missing/uncertain source-bound appearance mapping")
    if strict_identity and identity["status"] not in ("PASS","NOT_REQUESTED","UNVERIFIED","BLOCKED"):
        blocked.append("shot identity: no strict validation result")
    require(type(prompt) is str and bool(prompt.strip()), "compiler produced no candidate")
    prompt_raw = prompt.encode("utf-8")
    require(len(prompt_raw) <= 12 * 1024 * 1024, "compiled candidate exceeds prompt size limit")
    binding = {
        "schema":"script-video-review-binding/1",
        "contract_sha256":sha(contract_raw), "plan_sha256":sha(plan_raw),
        "source_sha256":sha(source_raw), "original_source_sha256":sha(original_raw if original_raw is not None else source_raw),
        "source_review_sha256":sr_sha,
        "legacy_report_sha256":digest(ledger), "geometry_report_sha256":digest(geom),
        "temporal_report_sha256":digest(temporal),
        "cross_geometry_temporal_report_sha256":digest(cross),
        "shot_identity_report_sha256":digest(identity),
        "identity_mode":"strict_v12" if strict_identity else "legacy_compatibility",
        "candidate_sha256":sha(prompt_raw),
        "implementation_sha256":{n:sha((ROOT / n).read_bytes()) for n in MODULES},
    }
    if strict_style:
        binding.update({"quality_profile":quality_profile,"style_sha256":style_sha,
                        "style_report_sha256":digest(style_report)})
        binding["asset_scope_report_sha256"] = digest(asset_scope_report)
        for module in ("style.py", "asset_scope.py"):
            binding["implementation_sha256"][module] = sha((ROOT / module).read_bytes())
    if strict_v14:
        from checkpoints import evaluate_plan, load_reference_args, IMPLEMENTATIONS, READY
        policy_raw=raw_bytes(pol_path,"transition-policy")
        checked_pin(policy_raw,pol_pin,"transition-policy")
        intent_raw=raw_bytes(intent_path,"aesthetic-intent")
        checked_pin(intent_raw,intent_pin,"aesthetic-intent")
        checkpoint_report,_=evaluate_plan(contract_raw, plan_raw, style_raw, policy_raw, pol_pin,
                                          intent_raw, load_reference_args(aest_refs))
        if checkpoint_report["status"] != READY:
            blocked.append("v14 independent planning checkpoints not ready: "+str(checkpoint_report["blockers"]))
        binding.update({"checkpoint_plan_report_sha256":digest(checkpoint_report),
                        "transition_policy_sha256":sha(policy_raw),"aesthetic_intent_sha256":sha(intent_raw)})
        for module in IMPLEMENTATIONS:
            binding["implementation_sha256"][module] = sha((ROOT / module).read_bytes())
    report = {
        "schema":"script-video-preflight-report/1",
        "quality_profile":quality_profile, "style_mode":"strict_v13_scoped" if strict_style else "legacy_v12_not_bound",
        "style_copy_plan_only":style_report,
        "status":"BLOCKED" if blocked else "DRAFT_UNVERIFIED" if pending else "DRAFT_AWAITING_TEXT_REVIEW",
        "binding":binding,
        "blockers":blocked, "unverified":pending,
        "legacy_structure_only":ledger, "geometry_plan_only":geom, "temporal_plan_only":temporal,
        "cross_geometry_temporal_plan_only":cross,
        "shot_identity_plan_only":identity,
        "identity_mode":"strict_v12" if strict_identity else "legacy_compatibility",
        "source_review": {
            "status":"EXTERNAL_PIN_DECLARATION_NOT_AUTHENTICATED" if sr else "NOT_PROVIDED",
            "scope_note":sr["scope_note"] if sr else None,
            "source_kind":sr["source_kind"] if sr else "UNREVIEWED",
            "geometry_coverage":sr["geometry_coverage"] if sr else "unknown",
            "temporal_coverage":sr["temporal_coverage"] if sr else "unknown",
            "identity_coverage":sr.get("identity_coverage","legacy_compatibility") if sr else "unknown",
            "required_counts":{k:len(v) for k,v in expected.items()},
        },
        "text_review_status":"NOT_PERFORMED_BY_TOOL",
        "rendered_video_status":"NOT_RUN",
        "reviewer_identity_status":"NOT_AUTHENTICATED",
        "scope":"Candidate text and declared plan only; source/visual completeness needs independent source and actual-prompt review. Geometry predicates are for a planned model, not pixels, real physics, or engine output.",
    }
    if strict_style:
        report["asset_scope_plan_only"] = asset_scope_report
    if strict_v14:
        report["checkpoint_plan_only"] = checkpoint_report
    return prompt_raw, report


def check_text_review(args, expected_raw, report):
    actual_raw = raw_bytes(args.prompt, "prompt")
    require(actual_raw == expected_raw, "actual final prompt bytes differ from compiled candidate; regenerate/review exact output")
    require(not report["blockers"] and not report["unverified"], "required review coverage, geometry, or temporal check blocked/unverified; no text approval")
    review, raw = read_json(args.text_review, "text-review")
    checked_pin(raw, args.text_review_sha256, "text-review")
    require(type(review) is dict and set(review) == TEXT_FIELDS and review["schema"] == "script-video-text-review/1", "text-review: unsupported or incomplete fields")
    # Require an exact binding of prompt bytes, every frozen input, implementation,
    # and every derived report. JSON canonical encoding prevents value coercion.
    require(digest(review["binding"]) == digest(report["binding"]), "text-review: candidate/input/implementation/report binding mismatch")
    require(review["status"] == "accepted", "independent text review not accepted")
    nonempty_text(review["scope_note"], "text-review.scope_note")
    require(not text_list(review["unresolved"], "text-review.unresolved"), "text-review: unresolved findings")
    review_checks=OBSERVED_CHECKS | ({"scoped_style_alignment"} if report["quality_profile"] in {"v13","v14"} else set())
    if report["quality_profile"]=="v14":
        review_checks=review_checks | {"blocking_and_transition_plan","aesthetic_text_intent"}
    require(id_set(review["observed_checks"], "text-review.observed_checks") == review_checks,
            "text-review: required source/actual-prompt/geometry/sound/engine and profile-specific style checks must be reviewed")
    if report["quality_profile"] == "v14":
        from checkpoints import verify_aesthetic_review
        review_path,review_pin=getattr(args,"aesthetic_review",None),getattr(args,"aesthetic_review_sha256",None)
        require(review_path is not None and review_pin is not None,"v14 needs separate independent aesthetic-text review")
        aest_raw=raw_bytes(review_path,"aesthetic-review")
        checked_pin(aest_raw,review_pin,"aesthetic-review")
        report["aesthetic_text_review"] = verify_aesthetic_review(report["checkpoint_plan_only"],actual_raw,aest_raw,review_pin)
        report["aesthetic_review_sha256"] = review_pin
    else:
        require(not getattr(args,"aesthetic_review",None) and not getattr(args,"aesthetic_review_sha256",None),
                "aesthetic review is part of v14 only")
    report["status"] = "TEXT_REVIEWED_NOT_RENDERED"
    report["text_review_status"] = "EXTERNAL_PIN_DECLARATION_NOT_AUTHENTICATED"
    report["text_review_sha256"] = sha(raw)
    report["text_review_scope_note"] = review["scope_note"]
    # The compiler file is not rewritten after review.
    return report


def out_bytes(path, data):
    with path.open("xb") as f:
        f.write(data)


def main(argv=None):
    pa = argparse.ArgumentParser(description=__doc__)
    commands = pa.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify"):
        child = commands.add_parser(action, help="compile a review-only candidate" if action == "prepare" else "bind independently accepted exact prompt bytes")
        child.add_argument("--contract", required=True, type=Path)
        child.add_argument("--plan", required=True, type=Path)
        child.add_argument("--source", required=True, type=Path, help="exact UTF-8 source used by the frozen contract")
        child.add_argument("--original-source", type=Path, help="original screenplay bytes if --source is a derived brief")
        child.add_argument("--contract-sha256", required=True, help="external frozen-contract pin")
        child.add_argument("--source-review", required=action=="verify", type=Path)
        child.add_argument("--source-review-sha256", required=action=="verify")
        child.add_argument("--require-identity", action="store_true",
                           help="strict V1.2 shot identity and source-review/2; no legacy text release")
        child.add_argument("--require-style",action="store_true",help="V1.3 scoped style, strict identity and exact style pin")
        child.add_argument("--require-checkpoints",action="store_true",help="V1.4 mandatory plan checkpoints and transition policy")
        child.add_argument("--transition-policy",type=Path)
        child.add_argument("--transition-policy-sha256")
        child.add_argument("--aesthetic-intent",type=Path)
        child.add_argument("--aesthetic-intent-sha256")
        child.add_argument("--aesthetic-ref",action="append",default=[],metavar="ID=FILE")
        child.add_argument("--style",type=Path,help="exact adopted production-style/2 bytes")
        child.add_argument("--style-sha256",help="external exact adopted style pin")
        if action == "prepare":
            child.add_argument("--out", required=True, type=Path, help="review-only candidate; exclusive create")
            child.add_argument("--report", required=True, type=Path, help="preparation binding report; exclusive create")
        else:
            child.add_argument("--prompt", required=True, type=Path, help="actual candidate bytes inspected by the reviewer")
            child.add_argument("--text-review", required=True, type=Path)
            child.add_argument("--text-review-sha256", required=True, help="external independent text review pin")
            child.add_argument("--aesthetic-review",type=Path)
            child.add_argument("--aesthetic-review-sha256")
    args = pa.parse_args(argv)
    try:
        prompt_raw, report = prepare_inputs(args)
        if args.action == "prepare":
            require(args.out.resolve() != args.report.resolve(), "candidate and report paths must differ")
            require(not args.out.exists() and not args.report.exists(), "prepare refuses to overwrite candidate or report")
            out_bytes(args.out, prompt_raw)
            out_bytes(args.report, (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))
        else:
            if report["blockers"] or report["unverified"]:
                # Preserve exact diagnostics; fail closed before assessing a review.
                report["status"] = "BLOCKED"
                report["text_review_status"] = "REFUSED_PREREQUISITES"
                print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
                return 2
            check_text_review(args, prompt_raw, report)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if report["status"] == "BLOCKED" else 0
    except (ValueError, TypeError, KeyError, OSError, ArithmeticError, RecursionError) as e:
        print(json.dumps({"status":"BLOCKED", "reason":str(e), "text_review_status":"NOT_APPROVED", "rendered_video_status":"NOT_RUN"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
