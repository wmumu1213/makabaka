"""V1.3 scoped adopted look -> exact visual copy per clip; no prose semantics inferred."""
from __future__ import annotations
import hashlib
import re
import unicodedata

FIELDS = {"schema", "global_look", "scene_looks", "clip_looks"}
VERSION = "production-style/2"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
MAX_LOOK = 180
MAX_SCOPE = 12000


def need(ok, msg):
    if not ok:
        raise ValueError("style scope: " + msg)


def ident(s):
    need(type(s) is str and ID.fullmatch(s) is not None, "invalid scene/clip ID")
    return s


def look(s, label, allow_empty=False):
    need(type(s) is str and len(s) <= MAX_LOOK and s == s.strip(),
         label + " must be exact concise single-line text (max 180 characters)")
    need(allow_empty or bool(s), label + " cannot be empty")
    # It is a prompt, not markup or verified media. The compiler must never
    # accidentally introduce an unattached handle or an extra copy block.
    need(not any(ch in "@＠`" or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in s),
         label + " contains a handle, markup delimiter or hidden control")
    return s


def validate_style(style, contract):
    need(type(style) is dict and set(style) == FIELDS and style["schema"] == VERSION,
         "expected production-style/2 (global_look, scene_looks, clip_looks); legacy style cannot serve V1.3")
    need(type(contract["scenes"]) is list and bool(contract["scenes"]), "no frozen scenes")
    scenes = {ident(s["id"]) for s in contract["scenes"]}
    need(len(scenes) <= MAX_SCOPE and len(scenes) == len(contract["scenes"]), "invalid frozen scene set")
    common = look(style["global_look"], "global_look")
    locals_ = style["scene_looks"]
    need(type(locals_) is dict and set(locals_) == scenes,
         "scene_looks must cover exactly frozen scene IDs, use empty string explicitly when no local invariant")
    for sid, x in locals_.items():
        v = look(x, "scene " + sid, True)
        need(v != common, sid + ": redundant global look in scene choice")
    clips = style["clip_looks"]
    need(type(clips) is list and len(clips) <= MAX_SCOPE, "clip_looks must be a bounded list")
    overrides = {}
    for r in clips:
        need(type(r) is dict and set(r) == {"clip_id", "scene_id", "look"}, "invalid clip_looks record")
        k, scene = ident(r["clip_id"]), ident(r["scene_id"])
        need(scene in scenes and k not in overrides, k + ": unknown clip scene or repeated clip")
        v = look(r["look"], "clip " + k, True)
        need(v != common, k + ": redundant global look in clip choice")
        overrides[k] = (scene, v)
    return common, locals_, overrides


def compile_style(style, contract, plan):
    common, locals_, overrides = validate_style(style, contract)
    roster = {}
    for row in plan["shots"]:
        clip, scene = ident(row["clip_id"]), ident(row["scene"])
        need(scene in locals_, clip + ": unknown frozen scene")
        need(clip not in roster or roster[clip] == scene,
             clip + ": mixed scenes cannot share a scoped look; plan separate generation segments and re-review")
        roster[clip] = scene
    need(bool(roster) and len(roster) <= MAX_SCOPE, "missing or oversized clip roster")
    need(set(overrides) <= set(roster), "unused clip style choice; re-adopt style after changing planned segmentation")
    need(set(roster.values()) == set(locals_), "unplanned scene style; review authorized scope")
    evidence, copies = [], {}
    for clip, scene in roster.items():
        if clip in overrides:
            bound_scene, local = overrides[clip]
            need(bound_scene == scene, clip + ": scoped style bound to wrong scene")
            scope = "clip_override"
        else:
            local = locals_[scene]
            scope = "scene_default"
        # The entire local choice is replaced, not concatenated, by a clip override.
        # An explicit blank suppresses a scene-level choice for that clip.
        lines = ["全片视觉基调：" + common]
        if local:
            lines.append("本段视觉基调：" + local)
        copies[clip] = "\n".join(lines)
        evidence.append({"clip_id":clip, "scene_id":scene, "local_scope":scope,
                         "global_look":common, "local_look":local,
                         "copy_prefix_sha256":hashlib.sha256(copies[clip].encode("utf-8")).hexdigest()})
    return copies, {"status":"SCOPED_STYLE_COPY_BOUND_PLAN_ONLY", "clips":evidence,
                    "scope":"Exact adopted look bytes selected by frozen scene/clip ID; not semantic or aesthetic proof. Review source alignment, universal/local scope, free prose, asset and actual visual block independently."}
