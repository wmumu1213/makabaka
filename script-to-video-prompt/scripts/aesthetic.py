#!/usr/bin/env python3
"""V1.4 aesthetics evidence sidecar. Local bindings, not a visual model or a renderer.

An adopted intent, actual lookbook bytes (if any), actual compiled visual copy,
an independent textual declaration, and an independently observed media result
are distinct evidences. No network, provider action, or identity authentication.
"""
from __future__ import annotations
import argparse
import hashlib
import ipaddress
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from asset_handoff import visual_blocks, media_header, parse_packet, probe_video, MAX_IMG, MAX_MEDIA, MAX_PACKET
from style import compile_style

M = 1024 * 1024
MAX_JSON = 12 * M
MAX_CLIPS = 128
MAX_REFS = 64
MAX_TOTAL = 128 * M
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
DIMS = ("story_focus", "composition", "light_color", "texture_style", "motion_edit", "continuity")
SHOT_DIMS = {"story_focus", "composition", "motion_edit", "continuity"}
PLAN_SCHEMA = "aesthetic-plan-report/1"
TEXT_SCHEMA = "aesthetic-text-review/1"
TEXT_REPORT = "aesthetic-text-review-report/1"
PLAN_OK = "AESTHETIC_INTENT_BOUND_PLAN_ONLY"
TEXT_OK = "AESTHETIC_TEXT_REVIEW_DECLARED_NOT_RENDERED"
TEXT_REVISE = "AESTHETIC_TEXT_REVIEW_REVISE"
LIMITS = ("No network, media generation, provider receipt or aesthetic classifier. "
          "A digest binds a statement to local bytes, not provenance, real reviewer identity, "
          "source permission, semantics, visual quality or actual viewing.")


def need(ok, why):
    if not ok:
        raise ValueError("aesthetic: " + why)


def sha(b):
    need(type(b) is bytes, "raw bytes required")
    return hashlib.sha256(b).hexdigest()


def encode(o):
    return (json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode("utf-8")


def _pairs(rows):
    d = {}
    for k, v in rows:
        need(k not in d, "duplicate JSON key")
        d[k] = v
    return d


def parse(b):
    need(type(b) is bytes and 0 < len(b) <= MAX_JSON, "JSON size limit")
    return json.loads(b.decode("utf-8"), object_pairs_hook=_pairs,
                      parse_constant=lambda _: need(False, "nonfinite JSON constant"))


def keys(o, fields):
    need(type(o) is dict and set(o) == set(fields.split()), "expected exact fields: " + fields)


def ident(v):
    need(type(v) is str and ID.fullmatch(v), "invalid ID")
    return v


def digest(v):
    need(type(v) is str and HEX.fullmatch(v), "invalid SHA-256")
    return v


def pinned(b, pin):
    need(sha(b) == digest(pin), "frozen input SHA mismatch")


def txt(v, label, limit=1100, empty=False, multiline=False):
    need(type(v) is str and len(v) <= limit and (empty or bool(v.strip())), label + ": text required")
    need(v == v.strip(), label + ": leading/trailing whitespace")
    need(not any(unicodedata.category(c) in ("Cc","Cf") and not (multiline and c=="\n") for c in v),
         label + ": control or hidden character")
    return v


def role(name):
    # The declaration label is not an authenticated identity.
    return txt(name, "declared role", 160).casefold()


def public_citation(url):
    txt(url, "public citation URL", 1000)
    try:
        u = urlsplit(url)
        host = u.hostname
        port = u.port
    except ValueError:
        need(False, "malformed citation URL")
    need(u.scheme == "https" and bool(host) and "." in host and u.username is None and u.password is None
         and port in (None,443) and not u.query, "use clean public HTTPS citation, no credentials or tracking tokens")
    need(host.lower() not in {"localhost"} and not host.lower().endswith((".local",".internal",".localhost",".test",".invalid")),
         "public citation must not reference a local or private service")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        need(False, "public citation needs a named publication, not an IP address")
    return url


def _string_list(v, name, limit=128, empty=True):
    need(type(v) is list and len(v) <= limit and (empty or bool(v)), "invalid " + name)
    for x in v:
        txt(x, name, 1100)
    return v


def parse_intent(intent_bytes, reference_files=None):
    """Check an explicitly adopted draft intent and reference bytes before plan binding.
    Return parsed intent, never semantic or adoption certification.
    """
    need(intent_bytes is not None, "no adopted aesthetic intent; use explicit no-reference intent if appropriate")
    refs_raw = {} if reference_files is None else reference_files
    need(type(refs_raw) is dict and len(refs_raw) <= MAX_REFS and all(type(b) is bytes for b in refs_raw.values()),
         "reference file map must contain local raw bytes")
    need(sum(len(b) for b in refs_raw.values()) <= MAX_TOTAL, "reference byte budget")
    d = parse(intent_bytes)
    keys(d, "schema author adopted_by adoption_note reference_note references clips")
    need(d["schema"] == "aesthetic-intent/1", "wrong intent schema")
    role(d["author"]); role(d["adopted_by"])
    txt(d["adoption_note"], "basis of declared adoption")
    txt(d["reference_note"], "reference policy or reason none")
    refs = d["references"]
    need(type(refs) is list and len(refs) <= MAX_REFS, "reference list limit")
    rr = {}; actual_files = set()
    for r in refs:
        need(type(r) is dict, "invalid reference")
        k = r.get("kind")
        if k == "method":
            keys(r, "id kind title url locator observable_traits reason")
            public_citation(r["url"])
        elif k == "document":
            keys(r, "id kind title locator sha256 line_start line_end locator_sha256 permission_note observable_traits reason")
            txt(r["permission_note"], "declared permitted use of cited local document")
            digest(r["sha256"]); digest(r["locator_sha256"])
            need(type(r["line_start"]) is int and type(r["line_end"]) is int and 1<=r["line_start"]<=r["line_end"] and r["line_end"]-r["line_start"]<=100,
                 "document locator requires a bounded inclusive 1-based line range")
        elif k == "visual":
            keys(r, "id kind title locator sha256 media_type permission_note observable_traits reason")
            txt(r["permission_note"], "declared allowed local usage")
            digest(r["sha256"])
            need(r["media_type"] in ("image/png","image/jpeg","image/webp"), "visual lookbook must be a supported still image; no media clip or audio")
        else:
            need(False, "reference is a public method citation, pinned local literary/method document, or actual still image bytes")
        rid = ident(r["id"])
        need(rid not in rr, "duplicate reference ID")
        for name in ("title","locator","observable_traits","reason"):
            txt(r[name], "reference " + name)
        rr[rid] = r
        if k == "visual":
            need(rid in refs_raw, "actual visual reference bytes missing: " + rid)
            pinned(refs_raw[rid], r["sha256"])
            media_header(refs_raw[rid], r["media_type"])
            actual_files.add(rid)
        elif k == "document":
            need(rid in refs_raw, "actual cited document bytes missing: " + rid)
            doc=refs_raw[rid];pinned(doc,r["sha256"])
            need(0<len(doc)<=M, "cited document size limit")
            # The citation is a bounded exact UTF-8 line span; no extraction of supplied protected text into report.
            lines=doc.splitlines(keepends=True); a,z=r["line_start"],r["line_end"]
            need(z<=len(lines),"document locator line range does not exist")
            doc.decode("utf-8")
            need(r["locator"] in lines[a-1].decode("utf-8"),"document locator literal missing at selected first line")
            pinned(b"".join(lines[a-1:z]),r["locator_sha256"])
            actual_files.add(rid)
    need(set(refs_raw) == actual_files, "extra or unbound reference files; public citations do not imply downloaded bytes")

    clips = d["clips"]
    need(type(clips) is list and 1 <= len(clips) <= MAX_CLIPS, "need one bounded intent per generation clip")
    seen=set(); used=set()
    for c in clips:
        keys(c, "clip_id criteria")
        cid=ident(c["clip_id"])
        need(cid not in seen, "duplicate intent clip"); seen.add(cid)
        cs=c["criteria"]
        need(type(cs) is list and len(cs)==len(DIMS), "six explicit criteria per clip required")
        dims=set()
        for rr_c in cs:
            keys(rr_c, "dimension applicability intent fail_if basis_note reference_ids")
            dim=rr_c["dimension"]
            need(type(dim) is str and dim in DIMS and dim not in dims, "unknown or duplicate aesthetic dimension")
            dims.add(dim)
            a=rr_c["applicability"]
            need(a in ("required","not_applicable"), "invalid applicability")
            # Fixed camera/no humans are legitimate motion and composition choices.
            # A single-clip project alone may declare that cross-clip continuity does not apply.
            need(a=="required" or (dim=="continuity" and len(clips)==1), "cannot waive a required aesthetic dimension")
            for k in ("intent","fail_if","basis_note"):
                txt(rr_c[k], k, 1200)
            need(rr_c["intent"].casefold()!=rr_c["fail_if"].casefold(), "intent and rejection criterion must be distinct")
            ids=rr_c["reference_ids"]
            need(type(ids) is list and len(ids)<=MAX_REFS, "invalid criterion reference list")
            ids=[ident(x) for x in ids]
            need(len(set(ids))==len(ids) and set(ids)<=set(rr), "unknown or duplicate criterion reference")
            need(a=="required" or not ids, "not-applicable criterion may not consume a reference")
            used.update(ids)
        need(dims==set(DIMS), "incomplete aesthetic dimensions")
    need(used==set(rr), "reference not tied to an applicable segment criterion; no gratuitous lookbook imports")
    return d


def prepare_plan(contract_bytes, plan_bytes, style_bytes, intent_bytes, reference_files=None):
    """Recompute the binding from frozen actual inputs. Referenced source claims are declarations."""
    b={"contract_sha256":sha(contract_bytes),"plan_sha256":sha(plan_bytes),"style_sha256":sha(style_bytes),
       "intent_sha256":None if intent_bytes is None else sha(intent_bytes)}
    if intent_bytes is None:
        need(not reference_files, "no-intent mode cannot include undeclared reference bytes")
        return {"schema":PLAN_SCHEMA,"status":"NOT_CONFIGURED","criteria_status":"NOT_CONFIGURED",
                "reference_status":"NOT_CONFIGURED","binding":b,"author":None,"adopted_by":None,
                "adoption_note":None,"reference_note":None,"references":[],"clips":[],"limits":LIMITS}
    d=parse_intent(intent_bytes,reference_files)
    c,p,s=map(parse,(contract_bytes,plan_bytes,style_bytes))
    need(p.get("contract_sha256")==b["contract_sha256"], "plan not pinned to contract")
    look_copies, look_report=compile_style(s,c,p)
    # Build an independent exact ordered clip roster from real plan, not the author's review denominator.
    clips={}; current=None; completed=set(); head=0; shotids=set()
    for row in p["shots"]:
        cid,sid=ident(row["clip_id"]),ident(row["id"])
        sc=ident(row["scene"])
        a,z=row["start_ms"],row["end_ms"]
        need(sid not in shotids,"duplicate plan shot ID");shotids.add(sid)
        need(type(a) is int and type(z) is int and a==head<z,"invalid plan timeline")
        head=z
        if cid!=current:
            need(cid not in completed,"clip IDs may not re-enter the plan")
            if current is not None:completed.add(current)
            current=cid
            clips[cid]={"clip_id":cid,"scene_id":sc,"shot_ids":[],"start_ms":a,"end_ms":z}
        item=clips[cid]
        need(item["scene_id"]==sc,"mixed-scene clip")
        item["shot_ids"].append(sid);item["end_ms"]=z
    need(head==c.get("duration_ms") and 1<=len(clips)<=MAX_CLIPS,"invalid total timeline or clip count")
    need(list(clips)==[r["clip_id"] for r in d["clips"]], "aesthetic clip roster/order differs from actual plan; revise/adopt intent and recheck")
    e={row["clip_id"]:row for row in look_report["clips"]}
    for authored in d["clips"]:
        cid=authored["clip_id"]
        clips[cid].update({"criteria":authored["criteria"],"style_prefix":look_copies[cid],
                           "style_prefix_sha256":e[cid]["copy_prefix_sha256"],
                           "style_scope":e[cid]["local_scope"]})
    refs=d["references"]
    refstat=("VISUAL_REFERENCE_BYTES_BOUND_NOT_VISUALLY_REVIEWED" if any(r["kind"]=="visual" for r in refs) else
             "DOCUMENT_REFERENCE_LOCATORS_BOUND_NOT_VISUALLY_REVIEWED" if any(r["kind"]=="document" for r in refs) else
             "METHOD_REFERENCE_CITATIONS_DECLARED_NOT_VERIFIED_BY_TOOL" if refs else "NOT_CONFIGURED")
    return {"schema":PLAN_SCHEMA,"status":PLAN_OK,"criteria_status":"CRITERIA_CONFIGURED_PLAN_ONLY",
            "reference_status":refstat,"binding":b,"author":d["author"],"adopted_by":d["adopted_by"],
            "adoption_note":d["adoption_note"],"reference_note":d["reference_note"],"references":refs,
            "clips":list(clips.values()),"limits":LIMITS}


def _blocks(report,candidate_bytes):
    need(report.get("schema")==PLAN_SCHEMA and report.get("status")==PLAN_OK and
         report.get("criteria_status")=="CRITERIA_CONFIGURED_PLAN_ONLY","no configured adopted criteria")
    need(type(candidate_bytes) is bytes and 0<len(candidate_bytes)<=MAX_JSON,"candidate size limit")
    blocks=visual_blocks(candidate_bytes)
    clips=report["clips"]
    need(len(blocks)==len(clips),"actual visual block count differs from aesthetic criteria")
    result={}
    for row,raw in zip(clips,blocks):
        s=raw.decode("utf-8")
        pref=row["style_prefix"]
        need(s.startswith(pref+"\n\n") and s.count(pref)==1,"current adopted scoped style missing/duplicated in actual copy: "+row["clip_id"])
        result[row["clip_id"]]=(raw,s,s[len(pref)+2:])
    return result


def text_binding(plan_report,candidate_bytes):
    blocks=_blocks(plan_report,candidate_bytes)
    return {**plan_report["binding"],"aesthetic_plan_sha256":sha(encode(plan_report)),
            "candidate_sha256":sha(candidate_bytes),
            "clip_copy_sha256":{cid:sha(x[0]) for cid,x in blocks.items()}}


def _criteria(report):
    return {(c["clip_id"],a["dimension"]):a for c in report["clips"] for a in c["criteria"]}


def _review_roles(d, report):
    need(role(d["author"])==role(report["author"]), "review author differs from declared intent author")
    need(role(d["author"])!=role(d["reviewer"]), "author cannot be declared independent reviewer")


def validate_text_review(plan_report,candidate_bytes,review_bytes,expected_review_sha256):
    """Binds an actual externally supplied declaration to the exact candidate, not automatic appraisal."""
    pinned(review_bytes,expected_review_sha256)
    d=parse(review_bytes)
    keys(d,"schema author reviewer binding status unresolved checks")
    need(d["schema"]==TEXT_SCHEMA,"wrong text review schema")
    _review_roles(d,plan_report)
    bind=text_binding(plan_report,candidate_bytes)
    need(d["binding"]==bind,"stale or different aesthetic/candidate/style/clip binding")
    blocks=_blocks(plan_report,candidate_bytes); criteria=_criteria(plan_report)
    checks=d["checks"]
    need(type(checks) is list and len(checks)==len(criteria),"review every predeclared clip/dimension")
    seen=set(); statuses={}; problems=[]
    for q in checks:
        keys(q,"clip_id dimension outcome finding evidence next_action")
        cid=ident(q["clip_id"]);dim=q["dimension"]
        need(type(dim) is str,"invalid review dimension")
        k=(cid,dim)
        need(k in criteria and k not in seen,"unknown or repeated review criterion");seen.add(k)
        crit=criteria[k]; req=crit["applicability"]
        outcome=q["outcome"]
        need(outcome in ("met","not_met","unknown","not_applicable"),"invalid text review outcome")
        need((req=="not_applicable")==(outcome=="not_applicable"),"cannot waive a required clip criterion or fill unadopted N/A")
        txt(q["finding"],"independent observed finding",1400)
        ev=q["evidence"]
        need(type(ev) is list and len(ev)<=5,"quote actual visual copy, at most five excerpts")
        for quote in ev:
            txt(quote,"exact visual excerpt",400,multiline=True)
            need(len(quote.strip())>=4 and quote in blocks[cid][1],"excerpt missing from that clip's visual copy")
        need(len(ev)==len(set(ev)),"duplicate evidence quote")
        if outcome=="met":
            need(ev and q["next_action"] is None,"met requires copy evidence and no open repair")
            # A style header alone cannot prove that a planned action/composition/cut carries the required intent.
            if dim in SHOT_DIMS:
                need(any(x in blocks[cid][2] for x in ev),"shot task needs actual shot-body evidence, not only scoped-look prefix")
        elif outcome=="not_applicable":
            need(not ev and q["next_action"] is None,"N/A must not borrow unrelated evidence")
        else:
            txt(q["next_action"],"specific minimal correction or evidence needed")
            problems.append({"clip_id":cid,"dimension":dim,"outcome":outcome,"finding":q["finding"],"next_action":q["next_action"]})
        statuses[cid+":"+dim]=outcome
    need(seen==set(criteria),"review coverage differs from adopted denominator")
    unresolved=_string_list(d["unresolved"],"unresolved items",256)
    need(d["status"] in ("accepted","rejected"),"invalid review declaration status")
    ok=(not problems and not unresolved)
    need((d["status"]=="accepted")==ok,"review declaration conflicts with criterion outcomes or lacks rejection reason")
    return {"schema":TEXT_REPORT,"status":TEXT_OK if ok else TEXT_REVISE,"binding":bind,
            "reference_status":plan_report["reference_status"],"criteria_status":plan_report["criteria_status"],
            "review_sha256":sha(review_bytes),"reviewer_identity":"NOT_AUTHENTICATED",
            "author":d["author"],"reviewer":d["reviewer"],"outcomes":statuses,"problems":problems,
            "unresolved":unresolved,"actual_media_status":"NOT_RUN","limits":LIMITS}

def observe_media(plan_report,candidate_bytes,packet_files=None,media_files=None,*,strict_v14=True):
    """Record which actual local clips exist and re-probe their containers.
    Never use this as a visual verdict or proof of renderer origin.
    """
    binding=text_binding(plan_report,candidate_bytes)
    packets={} if packet_files is None else packet_files
    files={} if media_files is None else media_files
    need(type(packets) is dict and type(files) is dict and set(packets)==set(files),"actual local media and packet IDs must match")
    clips={c["clip_id"]:c for c in plan_report["clips"]}
    need(set(files)<=set(clips),"media refers to an unknown clip")
    need(len(files)<=MAX_CLIPS and all(type(b) is bytes for b in list(files.values())+list(packets.values())),"actual packet/media bytes required")
    need(sum(len(v) for v in files.values())+sum(len(v) for v in packets.values())<=2*MAX_TOTAL,"local evidence input budget")
    rows=[]
    for cid,c in clips.items():
        planned=c["end_ms"]-c["start_ms"]
        if cid not in files:
            rows.append({"clip_id":cid,"status":"NOT_RUN","planned_duration_ms":planned})
            continue
        if strict_v14:
            try:from asset_handoff_v14 import parse_packet as parse_v14_packet
            except ImportError as e:raise ValueError("aesthetic: V14 packet parser required for actual V14 media") from e
            md=parse_v14_packet(packets[cid])
            need(md.get("schema")=="local-shot-packet/2","formal V14 media requires actual V14 packet/2, not legacy packet/1")
        else:
            # Legacy packet controls are explicitly isolated; CLI never enables this option.
            md=parse_packet(packets[cid])
        need(md["clip_id"]==cid and md["shot_ids"]==c["shot_ids"],"packet is for a different clip/shot scope")
        need(md["prompt_sha256"]==binding["clip_copy_sha256"][cid],"packet visual copy does not match exact candidate")
        for n in ("contract_sha256","plan_sha256","candidate_sha256"):
            need(md["binding"][n]==binding[n],"packet frozen input differs: "+n)
        meta=probe_video(files[cid])
        rows.append({"clip_id":cid,"status":"LOCAL_CONTAINER_PROBED_VISUAL_REVIEW_NOT_RUN",
                     "planned_duration_ms":planned,"metadata":meta,"duration_matches_plan":meta["duration_ms"]==planned,
                     "packet_sha256":sha(packets[cid]),"media_sha256":sha(files[cid]),"packet_schema":md["schema"],
                     "renderer_origin":"UNVERIFIED"})
    return {"schema":"aesthetic-media-observation/1","status":"NOT_RUN" if not files else "LOCAL_MEDIA_EVIDENCE_BOUND_NOT_VISUALLY_REVIEWED",
            "binding":binding,"clips":rows,"packet_profile":"v14" if strict_v14 else "legacy-control-only","whole_film_assessed":False,"limits":LIMITS}


def media_binding(plan_report,candidate_bytes,text_review_bytes,text_review_pin,packet_files=None,media_files=None,*,strict_v14=True):
    tr=validate_text_review(plan_report,candidate_bytes,text_review_bytes,text_review_pin)
    need(tr["status"]==TEXT_OK,"declared textual aesthetic review must be accepted before claiming matched output media")
    ob=observe_media(plan_report,candidate_bytes,packet_files,media_files,strict_v14=strict_v14)
    return {**tr["binding"],"aesthetic_text_review_sha256":sha(text_review_bytes),
            "media_observation_sha256":sha(encode(ob))},ob


def validate_media_review(plan_report,candidate_bytes,text_review_bytes,text_review_pin,
                          packet_files,media_files,review_bytes,review_pin,*,strict_v14=True):
    """Bind independently declared visual observations to actual local media intervals.
    Evidence is the reviewer report, not a machine's film grade or proof a human watched.
    """
    pinned(review_bytes,review_pin)
    binding,ob=media_binding(plan_report,candidate_bytes,text_review_bytes,text_review_pin,packet_files,media_files,strict_v14=strict_v14)
    d=parse(review_bytes)
    keys(d,"schema author reviewer binding status unresolved viewing checks revision_priorities protected_strength")
    need(d["schema"]=="aesthetic-media-review/1","wrong media review schema")
    _review_roles(d,plan_report)
    need(d["binding"]==binding,"media or reviewed candidate was changed")
    criteria=_criteria(plan_report)
    rows={c["clip_id"]:c for c in ob["clips"]}
    ids=list(rows)
    present={cid for cid,r in rows.items() if r["status"]!="NOT_RUN"}
    neighbors={cid:set(ids[max(0,i-1):i]+ids[i+1:i+2]) for i,cid in enumerate(ids)}
    viewing=d["viewing"]
    need(type(viewing) is list and len(viewing)==len(present),"declare viewing only for each supplied real clip")
    views={}
    for v in viewing:
        keys(v,"clip_id normal_speed_viewed muted_adjacent_compared sound_note")
        cid=ident(v["clip_id"])
        need(cid in present and cid not in views and type(v["normal_speed_viewed"]) is bool,"invalid/missing local playback declaration")
        a=v["muted_adjacent_compared"]
        need(type(a) is list,"adjacency list required")
        a=[ident(x) for x in a]
        need(len(a)==len(set(a)) and set(a)<=neighbors[cid]&present,"no claimed adjacent observation for missing/unrelated media")
        txt(v["sound_note"],"sound separately observed, unknown or not reviewed")
        views[cid]=v
    need(set(views)==present,"incomplete media viewing declarations")
    checks=d["checks"]
    need(type(checks) is list and len(checks)==len(criteria),"media review denominator must include every planned criterion, missing clips marked NOT_RUN")
    seen=set(); outcomes={}; issues=[]
    for q in checks:
        keys(q,"clip_id dimension outcome finding effect evidence next_action")
        cid,dim=ident(q["clip_id"]),q["dimension"]
        need(type(dim) is str and (cid,dim) in criteria and (cid,dim) not in seen,"unknown or duplicate media criterion")
        k=(cid,dim);seen.add(k)
        out=q["outcome"]; need(out in ("met","not_met","unknown","not_run","not_applicable"),"invalid media review outcome")
        na=criteria[k]["applicability"]=="not_applicable"
        need((out=="not_applicable")==na,"required media criterion cannot be waived")
        need(na or (out=="not_run")== (cid not in present),"missing real media is NOT_RUN; present inspected/unknown media must not be called missing")
        txt(q["finding"],"observed phenomenon or missing evidence",1400);txt(q["effect"],"effect on the adopted visual intent",1400)
        ev=q["evidence"]
        need(type(ev) is list and len(ev)<=8,"media observations must be bounded clip-local intervals")
        linked=set()
        for item in ev:
            keys(item,"clip_id start_ms end_ms observation")
            e=ident(item["clip_id"])
            need(e in present and (e==cid or dim=="continuity" and e in neighbors[cid]),
                 "evidence from missing/unrelated output")
            a,z=item["start_ms"],item["end_ms"]
            need(type(a) is int and type(z) is int and 0<=a<z<=rows[e]["metadata"]["duration_ms"],
                 "observation outside actual clip duration; time is clip-relative")
            txt(item["observation"],"concrete observed local media phenomenon")
            linked.add(e)
        if out=="met":
            need(cid in linked and q["next_action"] is None,"met needs actual clip observation and no open repair")
            need(views[cid]["normal_speed_viewed"] is True,"normal-speed whole clip viewing declaration required")
            if dim=="continuity":
                # Never infer all-film continuity from a single output or missing neighbor.
                need(neighbors[cid] <= linked and neighbors[cid] <= set(views[cid]["muted_adjacent_compared"]),
                     "continuity met requires real adjacent clips and independently declared muted comparison")
        elif out=="not_applicable":
            need(not ev and q["next_action"] is None,"N/A must not borrow evidence")
        else:
            need(out!="not_run" or not ev,"NOT_RUN cannot cite observations")
            if out=="not_met":need(cid in linked,"failure needs concrete observed evidence, otherwise report unknown")
            txt(q["next_action"],"minimal change or evidence needed")
            issues.append({"clip_id":cid,"dimension":dim,"outcome":out,"finding":q["finding"],
                           "effect":q["effect"],"next_action":q["next_action"]})
        outcomes[cid+":"+dim]=out
    need(seen==set(criteria),"media review omitted a planned criterion")
    unresolved=_string_list(d["unresolved"],"unresolved items",256)
    priorities=d["revision_priorities"]
    need(type(priorities) is list and len(priorities)<=3,"name at most three useful revision priorities")
    iset={(q["clip_id"],q["dimension"]) for q in issues}
    ps=[]
    for q in priorities:
        keys(q,"clip_id dimension")
        k=(ident(q["clip_id"]),q["dimension"])
        need(k in iset and k not in ps,"priority must identify an actual unresolved criterion")
        ps.append(k)
    ps0=d["protected_strength"]
    if ps0 is not None:
        txt(ps0,"one observed strength to preserve",1400)
        need("met" in outcomes.values(),"cannot claim protected strength without any met observed criterion")
    duration_diff=[cid for cid in present if not rows[cid]["duration_matches_plan"]]
    accepted=(not issues and not unresolved and not duration_diff and present==set(rows))
    need(d["status"] in ("accepted_scope","revise"),"invalid media declaration")
    need((d["status"]=="accepted_scope")==accepted,"media declaration would overclaim missing, uncertain, conflicting or duration-drift output")
    stat=("NOT_RUN" if not present else "AESTHETIC_MEDIA_REVIEW_DECLARED_NOT_GLOBAL" if accepted else
          "AESTHETIC_MEDIA_REVIEW_REVISE" if any(q["outcome"]=="not_met" for q in issues) else
          "AESTHETIC_MEDIA_REVIEW_INCOMPLETE_OR_UNVERIFIED")
    return {"schema":"aesthetic-media-review-report/1","status":stat,"binding":binding,"review_sha256":sha(review_bytes),
            "reference_status":plan_report["reference_status"],"outcomes":outcomes,"issues":issues,"unresolved":unresolved,
            "revision_priorities":priorities,"protected_strength":ps0,"observed_clip_ids":[cid for cid in ids if cid in present],
            "not_run_clip_ids":[cid for cid in ids if cid not in present],"duration_mismatch_clip_ids":sorted(duration_diff),
            "reviewer_identity":"NOT_AUTHENTICATED","platform_origin":"UNVERIFIED",
            "whole_film_assessed":False,"limits":LIMITS}


def _read(p,max_size=MAX_JSON):
    p=Path(p);need(not p.is_symlink() and p.is_file(),"use a regular local input file")
    need(p.stat().st_size<=max_size,"input file too large")
    with p.open("rb") as f:
        b=f.read(max_size+1)
    need(len(b)<=max_size,"input size changed");return b


def _files(seq,limit=MAX_IMG,total_limit=MAX_TOTAL):
    result={};total=0
    for pair in seq:
        key,sep,path=pair.partition("=")
        ident(key);need(sep and path and key not in result,"file mapping must be unique ID=PATH")
        b=_read(path,limit); total+=len(b)
        need(total<=total_limit,"total local file budget");result[key]=b
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="op",required=True)
    for op in ("plan","text-binding","text-review","media-observe","media-binding","media-review"):
        q=subs.add_parser(op)
        for key in ("contract","plan","style","intent","intent-sha256"):q.add_argument("--"+key,required=True)
        q.add_argument("--reference","--aesthetic-ref",action="append",default=[],metavar="ID=FILE")
        if op!="plan":q.add_argument("--candidate",required=True)
        if op in ("text-review","media-binding","media-review"):
            q.add_argument("--review",required=True);q.add_argument("--review-sha256",required=True)
        if op.startswith("media-"):
            q.add_argument("--packet",action="append",default=[],metavar="CLIP=FILE")
            q.add_argument("--media",action="append",default=[],metavar="CLIP=FILE")
        if op=="media-review":
            q.add_argument("--media-review",required=True);q.add_argument("--media-review-sha256",required=True)
        q.add_argument("--out",required=True)
    a=p.parse_args(argv)
    try:
        i=_read(a.intent);pinned(i,a.intent_sha256)
        report=prepare_plan(*[_read(getattr(a,k)) for k in ("contract","plan","style")],i,_files(a.reference))
        if a.op=="plan":r=report
        else:
            candidate=_read(a.candidate)
            if a.op=="text-binding":r=text_binding(report,candidate)
            elif a.op=="text-review":r=validate_text_review(report,candidate,_read(a.review),a.review_sha256)
            else:
                packets=_files(a.packet,MAX_PACKET);files=_files(a.media,MAX_MEDIA)
                if a.op=="media-observe":r=observe_media(report,candidate,packets,files)
                else:
                    tr=_read(a.review)
                    if a.op=="media-binding":
                        b,ob=media_binding(report,candidate,tr,a.review_sha256,packets,files)
                        r={"binding":b,"observation":ob}
                    else:r=validate_media_review(report,candidate,tr,a.review_sha256,packets,files,_read(a.media_review),a.media_review_sha256)
        with Path(a.out).open("xb") as f:f.write(encode(r))
        print(json.dumps({"status":r.get("status","BINDING_PREPARED_NOT_REVIEWED"),"sha256":sha(encode(r)),"media_generated":False},ensure_ascii=False))
        return 0
    except (ValueError,KeyError,TypeError,OSError,UnicodeError,IndexError,AttributeError,TimeoutError) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"media_generated":False},ensure_ascii=False),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
