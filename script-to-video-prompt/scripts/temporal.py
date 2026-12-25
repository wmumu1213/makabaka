"""Validate explicitly locked temporal, audio and overlay obligations.

This is a deterministic plan validator. It does not parse visual/audio prose,
render media, confirm assets, measure actor tempo, read lips, or hear audio.
Source-review must independently pin which obligations are required.
"""
from __future__ import annotations

import re
from typing import Any

KINDS = {"phase", "cue", "silence", "overlay", "action"}
TRACKS = {"dialogue", "sound", "ambience", "music"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
MAX_ITEMS = 2000


class Invalid(ValueError):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise Invalid(message)


def ident(value: Any, label: str) -> str:
    need(type(value) is str and bool(ID.fullmatch(value)), f"{label}: invalid id")
    return value


def text(value: Any, label: str) -> str:
    need(type(value) is str and bool(value.strip()), f"{label}: nonempty text required")
    return value


def window(value: Any, label: str) -> tuple[int, int]:
    need(type(value) is list and len(value) == 2
         and all(type(x) is int for x in value)
         and 0 <= value[0] < value[1], f"{label}: expected nonempty absolute millisecond window")
    return value[0], value[1]


def rows(value: Any, label: str) -> list[dict]:
    need(type(value) is list and len(value) <= MAX_ITEMS
         and all(type(x) is dict for x in value), f"{label}: expected bounded object array")
    return value


def fields(value: dict, permitted: set[str], label: str) -> None:
    need(not (set(value) - permitted),
         f"{label}: unsupported field(s): {', '.join(sorted(set(value)-permitted))}")


def binding(record: dict, label: str, required: bool) -> list[str] | None:
    need(not ("shot_id" in record and "shot_ids" in record),
         f"{label}: choose shot_id OR shot_ids")
    if "shot_id" in record:
        return [ident(record["shot_id"], label+".shot_id")]
    if "shot_ids" in record:
        values = record["shot_ids"]
        need(type(values) is list and bool(values) and len(values) <= MAX_ITEMS,
             f"{label}: empty or oversized shot_ids")
        result = [ident(x, label+".shot_ids") for x in values]
        need(len(set(result)) == len(result), f"{label}: duplicate shot ids")
        return result
    need(not required, f"{label}: missing actual shot binding")
    return None


def kind_fields(record: dict, kind: str, label: str) -> dict:
    if kind == "phase":
        subject, motion = record.get("subject"), record.get("motion")
        need(subject in ("actor", "camera", "image"), f"{label}: invalid phase subject")
        need(motion in ("static", "active", "freeze"), f"{label}: invalid phase motion")
        need(motion != "freeze" or subject == "image",
             f"{label}: freeze is an image phase, not an actor/camera command")
        result = {"subject": subject, "motion": motion}
        if "subject_id" in record:
            need(subject == "actor", f"{label}: subject_id only scopes actor phase")
            result["subject_id"] = text(record["subject_id"], label+".subject_id")
        return result
    if kind == "cue":
        track = record.get("track")
        need(track in ("dialogue", "sound", "ambience", "music"), f"{label}: invalid audio track")
        result = {"track": track, "source_id": text(record.get("source_id"), label+".source_id")}
        if "text" in record:
            result["text"] = text(record["text"], label+".text")
        return result
    if kind == "silence":
        tracks = record.get("tracks")
        need(type(tracks) is list and bool(tracks)
             and all(type(x) is str and x in TRACKS | {"all"} for x in tracks)
             and len(tracks) == len(set(tracks)), f"{label}: invalid silence track list")
        need("all" not in tracks or len(tracks) == 1, f"{label}: all must stand alone")
        return {"tracks": sorted(tracks)}
    if kind == "overlay":
        typ = record.get("overlay_type")
        need(typ in ("diegetic", "caption", "title"), f"{label}: invalid overlay type")
        return {"object_id": text(record.get("object_id"), label+".object_id"),
                "text": text(record.get("text"), label+".text"),
                "overlay_type": typ,
                "target": text(record.get("target"), label+".target")}
    if kind == "action":
        count = record.get("count")
        need(type(count) is int and 0 < count <= MAX_ITEMS, f"{label}: positive bounded action count required")
        return {**{k: text(record.get(k), label+"."+k)
                   for k in ("actor_id", "effector", "verb", "target_id")}, "count": count}
    raise Invalid(f"{label}: unsupported temporal obligation kind")


DETAIL_KEYS = {
    "phase": {"subject", "motion", "subject_id"},
    "cue": {"track", "source_id", "text"},
    "silence": {"tracks"},
    "overlay": {"object_id", "text", "overlay_type", "target"},
    "action": {"actor_id", "effector", "verb", "target_id", "count"},
}


def item(identifier: str, required: bool, status: str,
         reason: str, evidence: dict | None = None) -> dict:
    return {"id": identifier, "required": required, "status": status,
            "reason": reason, "evidence": evidence or {}}


def result(checks: list[dict], empty: bool = False) -> dict:
    counts = {
        "required": sum(x["required"] for x in checks),
        "passed": sum(x["status"] == "PASS" for x in checks),
        "blocked": sum(x["status"] == "BLOCKED" for x in checks),
        "unverified": sum(x["status"] == "UNVERIFIED" for x in checks),
    }
    if counts["blocked"]:
        status = "BLOCKED"
    elif empty:
        status = "NOT_REQUIRED"
    elif any(x["required"] and x["status"] == "UNVERIFIED" for x in checks) or (counts["unverified"] and not counts["required"]):
        status = "UNVERIFIED"
    else:
        status = "PASS_STRUCTURED"
    return {
        "status": status, "checks": checks, "counts": counts,
        "scope": ("Locked declarations and planned windows/bindings only. "
                  "No free-prose, geometry, real actor timing, media, sound, compositing "
                  "or received model inputs have been verified.")
    }


def scope_shots(plan: dict) -> tuple[dict, dict, dict]:
    shots, order, raw = {}, {}, {}
    previous_end = 0
    for i, s in enumerate(rows(plan.get("shots"), "plan.shots")):
        sid = ident(s.get("id"), "shot.id")
        need(sid not in shots, f"duplicate shot id: {sid}")
        a, b = window([s.get("start_ms"), s.get("end_ms")], sid)
        need(a == previous_end, f"{sid}: shot time axis has gap/overlap")
        previous_end = b
        shots[sid] = (a, b, s.get("motion"))
        order[sid] = i
        raw[sid] = s
    need(bool(shots), "temporal obligations require shot time axis")
    return shots, order, raw


def overlap(a: list, b: list) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def conflict(x: dict, y: dict) -> str | None:
    if not overlap(x["window_ms"], y["window_ms"]):
        return None
    if {x["kind"], y["kind"]} == {"silence", "cue"}:
        silence, cue = (x, y) if x["kind"] == "silence" else (y, x)
        if ("all" in silence["tracks"] or cue["track"] in silence["tracks"]) and any(
                overlap(silence["window_ms"], part) for part in cue.get("utterance_windows", [cue["window_ms"]])):
            return f"cue {cue['id']} overlaps locked silence {silence['id']}"
    if x["kind"] == y["kind"] == "overlay" and x["object_id"] == y["object_id"]:
        if x["text"] != y["text"]:
            return f"different exact text overlaps on object {x['object_id']}"
    if {x["kind"], y["kind"]} == {"action", "phase"}:
        action, phase = (x,y) if x["kind"] == "action" else (y,x)
        blocked = (phase["subject"] == "image" and phase["motion"] == "freeze"
                   or phase["subject"] == "actor" and phase["motion"] == "static"
                   and (not phase.get("subject_id") or phase["subject_id"] == action["actor_id"]))
        if blocked and any(overlap(phase["window_ms"], part) for part in action["instances_ms"]):
            return f"action {action['id']} overlaps required static/frozen phase {phase['id']}"
    if x["kind"] == y["kind"] == "phase":
        same_subject = (x["subject"] == y["subject"]
                        and (not x.get("subject_id") or not y.get("subject_id")
                             or x.get("subject_id") == y.get("subject_id")))
        if same_subject and x["motion"] != y["motion"]:
            return f"incompatible motion phases for {x['subject']}"
        if (x["subject"] == "image" and x["motion"] == "freeze" and y["motion"] == "active"
                or y["subject"] == "image" and y["motion"] == "freeze" and x["motion"] == "active"):
            return "active movement overlaps frozen image"
    return None


def source_index(value: Any, label: str) -> dict:
    out = {}
    for row in rows(value, label):
        eid = ident(row.get("id"), label)
        need(eid not in out, f"{label}: duplicate id {eid}")
        out[eid] = row
    return out


def source_binding(o: dict, evidence: dict, shot_raw: dict,
                   events: dict, scenes: dict) -> str | None:
    """Cross-check the independently frozen legacy event and planned shot.
    Unproven spoken times remain unverified, even where cue prose agrees.
    """
    oid, eid, kind = o["id"], o["event_id"], o["kind"]
    need(eid in events, f"{oid}: unknown frozen source event {eid}")
    e = events[eid]
    scene = e.get("scene")
    need(scene in scenes, f"{oid}: source event has no scene")
    assigned = [shot_raw[s] for s in evidence["shot_ids"]]
    need(all(s.get("scene") == scene for s in assigned),
         f"{oid}: cue/phase/overlay scene differs from source event")
    anchors = [s for s in assigned if eid in s.get("events", [])]
    need(bool(anchors), f"{oid}: bound planned shots do not contain its source event")
    need(anchors[0] is assigned[0], f"{oid}: claim starts before its bound source-event shot")
    ek = e.get("kind")
    u, v = evidence["window_ms"]
    if "window_ms" in e:
        a, b = window(e["window_ms"], eid)
        need(a <= u < v <= b, f"{oid}: claim outside event's own locked window")
    if "min_ms" in e:
        need(v-u >= e["min_ms"], f"{oid}: claim shorter than source event minimum")
    if kind == "phase":
        need(ek in ("hold", "action", "reveal", "setting"),
             f"{oid}: phase must bind visual/hold source event")
        if ek == "hold":
            need(evidence["motion"] == e.get("hold_type"), f"{oid}: phase disagrees with source hold type")
    elif kind == "action":
        need(ek == "action", f"{oid}: action count must bind a source action event")
    elif kind == "overlay":
        need(ek == "subtitle" and evidence["text"] == e.get("text"),
             f"{oid}: overlay must reproduce exact frozen subtitle/visual text event")
        records = rows(anchors[0].get("subtitles", []), oid+".planned_subtitles")
        source_rows = [z for z in records if z.get("event_id") == eid]
        need(len(source_rows) == 1 and source_rows[0].get("text") == evidence["text"],
             f"{oid}: overlay needs exactly one matching planned subtitle with the source event and literal")
    elif kind == "cue":
        track = evidence["track"]
        policy = scenes[scene].get("audio_policy", "as_script")
        need(policy != "silent", f"{oid}: audio cue conflicts with silent scene")
        need(policy != "no_dialogue" or track != "dialogue",
             f"{oid}: dialogue cue conflicts with no_dialogue scene")
        if track == "dialogue":
            need(ek == "dialogue" and evidence.get("text") == e.get("text"),
                 f"{oid}: dialogue cue must reproduce exact source dialogue event")
            need(len(anchors) == len(assigned), f"{oid}: dialogue event missing in a bound shot")
            utterances = []
            for s in assigned:
                parts = [z for z in s.get("spoken", []) if z.get("event_id") == eid]
                need(bool(parts), f"{oid}: no corresponding planned spoken part")
                for z in parts:
                    need(z.get("speaker") == e.get("speaker"), f"{oid}: speaker differs from source")
                utterances.extend(parts)
            need("".join(z.get("text", "") for z in utterances) == evidence["text"],
                 f"{oid}: spoken parts do not match frozen dialogue text")
            if any("start_ms" not in z or "end_ms" not in z for z in utterances):
                return "planned spoken time is incomplete; exact audio cue is unverified"
            times = [list(window([z["start_ms"],z["end_ms"]], oid+".spoken")) for z in utterances]
            need([min(a for a,b in times), max(b for a,b in times)] == [u,v],
                 f"{oid}: cue envelope differs from existing planned spoken time")
            evidence["utterance_windows"] = times
            evidence["speaker"] = e.get("speaker")
            return None
        need(ek == "sound", f"{oid}: non-dialogue cue must bind source sound event")
        if "text" in evidence:
            locked_text = e.get("text")
            if locked_text is not None:
                need(evidence["text"] == locked_text, f"{oid}: cue text differs from source sound text")
            else:
                need(type(e.get("quote")) is str and evidence["text"] in e["quote"],
                     f"{oid}: cue text not literal in source sound quote")
    else:
        need(ek in ("sound", "hold"), f"{oid}: silence must bind source sound/hold event")
        if "all" in evidence["tracks"] or "dialogue" in evidence["tracks"]:
            uncertain = False
            for s in assigned:
                for z in s.get("spoken", []):
                    if "start_ms" in z and "end_ms" in z:
                        times = list(window([z["start_ms"],z["end_ms"]], oid+".spoken"))
                        need(not overlap(evidence["window_ms"], times),
                             f"{oid}: static silence overlaps already planned speech")
                    elif u <= s["start_ms"] and s["end_ms"] <= v:
                        raise Invalid(f"{oid}: full shot silence conflicts with planned dialogue")
                    else:
                        uncertain = True
            if uncertain:
                return "partial silence vs untimed spoken part; audible overlap unverified"
    # Respect any explicit non-dialogue event timing already present in the
    # legacy plan. Audio may carry across a cut; the event's actual anchor
    # interval must still be included. Visual phases/overlays are one shot.
    for s in anchors:
        for ew in s.get("event_windows", []):
            if ew.get("event_id") != eid:
                continue
            a,b = window([ew.get("start_ms"),ew.get("end_ms")], oid+".event_window")
            if len(assigned) == 1 or kind in ("phase", "overlay"):
                need([a,b] == [u,v], f"{oid}: cue/phase differs from explicit source event time")
            else:
                need(u <= a < b <= v, f"{oid}: multi-shot cue drops its source event anchor")
    return None


def validate_temporal(c: dict, p: dict) -> dict:
    """Return a deterministic obligation report; malformed/extra claims block.

    Required omissions block; missing explicitly optional obligations remain
    UNVERIFIED. No declaration exists only when the pinned source review says
    this module is not required. NOT_REQUIRED never implies media validation.
    """
    checks: list[dict] = []
    try:
        need(type(c) is dict and type(p) is dict, "contract and plan must be objects")
        ct, pt = c.get("temporal", {}), p.get("temporal", {})
        need(type(ct) is dict and type(pt) is dict, "temporal must be object")
        fields(ct, {"obligations"}, "contract.temporal")
        fields(pt, {"claims"}, "plan.temporal")
        need("temporal" not in c or "obligations" in ct, "missing obligations array")
        need("temporal" not in p or "claims" in pt, "missing claims array")
        obligations = rows(ct.get("obligations", []), "obligations")
        claims = rows(pt.get("claims", []), "claims")
        locked: dict[str, dict] = {}
        for o in obligations:
            oid = ident(o.get("id"), "obligation.id")
            need(oid not in locked, f"duplicate obligation: {oid}")
            kind = o.get("kind")
            need(type(kind) is str and kind in KINDS, f"{oid}: unknown kind")
            fields(o, {"id", "kind", "event_id", "required", "window_ms", "window_mode",
                       "min_ms", "shot_id", "shot_ids", "after_ids"} | DETAIL_KEYS[kind], oid)
            need(type(o.get("required")) is bool, f"{oid}: explicit required boolean missing")
            a, b = window(o.get("window_ms"), oid)
            mode = o.get("window_mode", "exact")
            need(mode in ("exact", "within"), f"{oid}: invalid window mode")
            if "min_ms" in o:
                m = o["min_ms"]
                need(type(m) is int and 0 < m <= b-a, f"{oid}: invalid min_ms")
            refs = binding(o, oid, False)
            need(refs is None or len(refs) == 1 or kind in ("cue", "silence"),
                 f"{oid}: overlay/phase requires one editorial shot")
            ident(o.get("event_id"), oid+".event_id")
            after = o.get("after_ids", [])
            need(type(after) is list and len(after) <= MAX_ITEMS
                 and all(type(a) is str and a != oid and a in locked for a in after)
                 and len(after) == len(set(after)),
                 f"{oid}: after_ids must name distinct already-declared obligations")
            locked[oid] = {"record": o, "detail": kind_fields(o, kind, oid), "shots": refs}

        asserted = {}
        for claim in claims:
            oid = ident(claim.get("id"), "claim.id")
            need(oid in locked, f"orphan/unapproved claim: {oid}")
            need(oid not in asserted, f"duplicate claim: {oid}")
            asserted[oid] = claim
        if not obligations:
            return result([], empty=True)
        shot_map, shot_order, shot_raw = scope_shots(p)
        source_events = source_index(c.get("events"), "contract.events")
        source_scenes = source_index(c.get("scenes"), "contract.scenes")
        max_time = max(x[1] for x in shot_map.values())
        valid: dict[str, dict] = {}
        check_index = {}

        for oid, lock in locked.items():
            o = lock["record"]
            req, kind = o["required"], o["kind"]
            check_index[oid] = len(checks)
            try:
                a, b = window(o["window_ms"], oid)
                need(b <= max_time, f"{oid}: locked window exceeds planned film")
                # Even an omitted optional obligation must be a valid source
                # declaration. Unknown source references are schema defects,
                # not harmless optional omissions.
                eid = o["event_id"]
                need(eid in source_events and source_events[eid].get("scene") in source_scenes,
                     f"{oid}: unknown frozen source event/scene")
                se = source_events[eid]
                sk = se.get("kind")
                if kind=="cue":
                    d=lock["detail"]; tr=d["track"]
                    pol=source_scenes[se["scene"]].get("audio_policy","as_script")
                    need(pol!="silent" and not (pol=="no_dialogue" and tr=="dialogue"),
                         f"{oid}: source audio policy forbids cue")
                    need(sk==("dialogue" if tr=="dialogue" else "sound"),
                         f"{oid}: source event kind incompatible with cue track")
                    if tr=="dialogue":
                        need(d.get("text")==se.get("text"),f"{oid}: source dialogue text mismatch")
                    elif "text" in d:
                        need(d["text"]==se["text"] if "text" in se else
                             type(se.get("quote")) is str and d["text"] in se["quote"],
                             f"{oid}: source sound text mismatch")
                elif kind=="overlay":
                    need(sk=="subtitle" and lock["detail"]["text"]==se.get("text"),
                         f"{oid}: source overlay text mismatch")
                elif kind=="action":
                    need(sk=="action",f"{oid}: source action event kind required")
                elif kind=="silence":
                    need(sk in ("sound","hold"),f"{oid}: source silence event kind required")
                elif kind=="phase":
                    need(sk in ("hold","action","setting","reveal"),f"{oid}: source phase event kind required")
                    if sk=="hold":
                        need(lock["detail"]["motion"]==se.get("hold_type"),f"{oid}: source hold type mismatch")
                if oid not in asserted:
                    checks.append(item(oid, req, "BLOCKED" if req else "UNVERIFIED",
                                       "missing required claim" if req else "optional claim absent"))
                    continue
                cl = asserted[oid]
                fields(cl, {"id", "kind", "event_id", "window_ms", "shot_id", "shot_ids"}
                       | DETAIL_KEYS[kind] | ({"instances_ms"} if kind == "action" else set()), oid+".claim")
                need(cl.get("kind", kind) == kind, f"{oid}: claim kind drift")
                u, v = window(cl.get("window_ms"), oid+".claim")
                need(a <= u < v <= b, f"{oid}: claim outside locked window")
                need(o.get("window_mode", "exact") == "within" or [u, v] == [a, b],
                     f"{oid}: exact time window changed")
                need(v-u >= o.get("min_ms", 1), f"{oid}: required duration shortened")
                sids = binding(cl, oid+".claim", True)
                need(lock["shots"] is None or sids == lock["shots"], f"{oid}: locked shot binding changed")
                need(len(sids) == 1 or kind in ("cue", "silence"),
                     f"{oid}: overlay/phase requires one editorial shot")
                need(all(s in shot_map for s in sids), f"{oid}: missing shot binding")
                need([shot_order[s] for s in sids] == list(range(shot_order[sids[0]],
                          shot_order[sids[0]]+len(sids))), f"{oid}: nonadjacent/reversed shot bindings")
                need(shot_map[sids[0]][0] <= u < shot_map[sids[0]][1]
                     and shot_map[sids[-1]][0] < v <= shot_map[sids[-1]][1],
                     f"{oid}: window outside bound shots or unused boundary shot")
                detail = kind_fields(cl, kind, oid+".claim")
                need(detail == lock["detail"], f"{oid}: locked subject/motion/source/text/track/object changed")
                if kind == "phase" and detail["motion"] == "active":
                    need(shot_map[sids[0]][2] not in ("freeze", "static"),
                         f"{oid}: active temporal phase contradicts whole-shot static/freeze")
                need(cl.get("event_id")==o["event_id"], f"{oid}: locked source event changed")
                evidence = {"id": oid, "kind": kind, "event_id": o["event_id"],
                            "window_ms": [u,v], "shot_ids": sids, "after_ids": o.get("after_ids", []), **detail}
                if kind == "action":
                    plan_instances = cl.get("instances_ms")
                    need(type(plan_instances) is list and len(plan_instances)==detail["count"],
                         f"{oid}: action count differs from number of planned instances")
                    previous_end = u
                    normalized = []
                    for k, pair in enumerate(plan_instances):
                        a,b = window(pair, oid+f".instances_ms[{k}]")
                        need(u <= previous_end <= a < b <= v,
                             f"{oid}: action instance outside claim or overlaps/repeats/reorders")
                        previous_end = b
                        normalized.append([a,b])
                    need(shot_map[sids[0]][2] not in ("freeze", "static"),
                         f"{oid}: active action contradicts whole-shot static/freeze")
                    evidence["instances_ms"] = normalized
                uncertain = source_binding(o, evidence, shot_raw, source_events, source_scenes)
                valid[oid] = evidence
                checks.append(item(oid, req, "UNVERIFIED" if uncertain else "PASS",
                                   uncertain or "explicit planned obligation matched", evidence))
            except Invalid as err:
                checks.append(item(oid, req, "BLOCKED", str(err)))

        ordered = list(valid.values())
        for i, x in enumerate(ordered):
            for y in ordered[i+1:]:
                cause = conflict(x, y)
                if cause:
                    for z in (x, y):
                        row = checks[check_index[z["id"]]]
                        row["status"] = "BLOCKED"
                        row["reason"] = (cause if row["reason"] == "explicit planned obligation matched"
                                         else (row["reason"]+"; "+cause)[:2000])
        # Explicit, source-reviewed temporal predecessor edges only.
        # Adjacent unrelated audio, actor and compositing tracks may overlap.
        for oid, lock in locked.items():
            row = checks[check_index[oid]]
            deps = lock["record"].get("after_ids", [])
            if oid not in valid:
                continue
            for previous in deps:
                pre = checks[check_index[previous]]
                if previous not in valid or pre["status"] != "PASS":
                    row["status"] = "BLOCKED"
                    row["reason"] = f"{oid}: predecessor {previous} not verified"
                    break
                if valid[previous]["window_ms"][1] > valid[oid]["window_ms"][0]:
                    row["status"] = "BLOCKED"
                    row["reason"] = f"{oid}: begins before locked predecessor {previous} finishes"
                    break
        return result(checks)

    except (Invalid, TypeError, ValueError, KeyError) as err:
        checks.append(item("__schema__", True, "BLOCKED", str(err)))
        return result(checks)
