#!/usr/bin/env python3
"""Local stage ledger. Never invokes a generation service or authenticates a reviewer."""
import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

STAGES = ("brief", "style", "assets", "shots", "prompts", "review", "render")
MODES = ("guided", "direct", "autonomous")
HERE = Path(__file__).resolve().parent
FILE_LIMIT = 128 * 1024 * 1024
JSON_LIMIT = 16 * 1024 * 1024
HEX = re.compile("[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")
SCHEMA = "production-workflow/1"
V13_SCHEMA = "production-workflow/2"
V14_SCHEMA = "production-workflow/3"
PROFILES = ("legacy-v12","v13","v14")
V14_CHECKS = {"blocking_alignment", "transition_alignment", "aesthetic_alignment"}
CHECKS = {"style_alignment", "assets_alignment", "shot_identity_visibility"}


class Gate(ValueError):
    pass


def require(ok, why):
    if not ok:
        raise Gate(why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def encoded(o):
    return (json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def pairs(rows):
    r = {}
    for k, v in rows:
        require(k not in r, "duplicate JSON key: " + k)
        r[k] = v
    return r


def parsed(b):
    require(len(b) <= JSON_LIMIT, "JSON exceeds project size limit")
    return json.loads(b.decode("utf-8"), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(Gate("invalid JSON constant")))


def exact(o, fields):
    require(type(o) is dict and set(o) == set(fields.split()), "expected exact fields: " + fields)


def textval(v, label):
    require(type(v) is str and bool(v.strip()), "missing " + label)
    return v


def load(p, limit=FILE_LIMIT):
    require(p.is_file() and p.stat().st_size <= limit, "required regular file missing or exceeds size limit")
    with p.open("rb") as f:
        data = f.read(limit + 1)
    require(len(data) <= limit, "input too large")
    return data


def pin(v, p, what):
    require(isinstance(v, str) and v == digest(p), what + ": frozen pin mismatch")


def put(db, data):
    sha = digest(data)
    db.execute("insert or ignore into objects values(?,?)", (sha, data))
    return sha


def get(db, sha):
    require(type(sha) is str and HEX.fullmatch(sha) is not None, "malformed object key")
    row = db.execute("select data from objects where sha=?", (sha,)).fetchone()
    require(row is not None and digest(row[0]) == sha, "stored bytes missing or changed: " + sha)
    return row[0]


def append(db, payload):
    seq, previous = db.execute("select seq,hash from events order by seq desc limit 1").fetchone() or (0, "0" * 64)
    seq += 1
    body = {"seq": seq, "previous": previous, **payload}
    b = encoded(body)
    db.execute("insert into events values(?,?,?)", (seq, digest(b), b))
    db.execute("insert or replace into checkpoint values(1,?,?)",(seq,digest(b)))
    return digest(b)


def replay(db):
    events, active, source, mode, previous = [], {}, None, None, "0" * 64
    for i, (seq, sha, b) in enumerate(db.execute("select seq,hash,body from events order by seq"), 1):
        e = parsed(b)
        require(seq == i == e["seq"] and previous == e["previous"] and digest(b) == sha, "broken project history")
        previous, op = sha, e["op"]
        if op == "init":
            require(seq == 1 and e["schema"] in (SCHEMA,V13_SCHEMA,V14_SCHEMA) and e["mode"] in MODES, "invalid project header")
            source, mode = e["source"], e["mode"]
        elif op == "submit":
            require(source is not None and current(active) == e["stage"] and e["stage"] not in active and e["dependencies"] == {k:v["pin"] for k,v in active.items()}, "invalid stage or dependencies in ledger")
            active[e["stage"]] = {"pin":sha, **{k:e[k] for k in ("artifact","inputs","outputs","evidence","state","decision","dependencies")}}
        elif op == "approve":
            a = active[e["stage"]]
            require(mode == "guided" and a["pin"] == e["pin"] and a["state"] == "awaiting_user" and e["by"] == "user", "invalid recorded approval")
            a["state"], a["decision"] = "accepted", "USER_DECLARATION_UNAUTHENTICATED"
        elif op == "back":
            require(e["stage"] in active, "invalid rollback")
            for k in STAGES[STAGES.index(e["stage"]):]:
                active.pop(k, None)
        elif op == "skip":
            require(e["stage"] == current(active) == "render" and "render" not in active, "invalid recorded skip")
            active["render"] = {"pin":sha, "state":"skipped", "evidence":"NOT_RUN", "decision":"SKIPPED_EXPLICITLY",
                                "inputs":{}, "outputs":{}, "dependencies":{k:v["pin"] for k,v in active.items()}}
        else:
            raise Gate("unknown event")
        events.append({"event_pin":sha, **e})
    require(source is not None, "uninitialized project")
    require(db.execute("select seq,hash from checkpoint where id=1").fetchone() == (len(events),previous), "project checkpoint and history differ")
    # Content-addressed objects are not a security boundary against their owner. Detect
    # accidentally edited or missing inputs, including for user-facing status/export.
    checked = {source}
    for a in active.values():
        checked.update(a["inputs"].values()); checked.update(a["outputs"].values())
        if "artifact" in a:
            checked.add(a["artifact"])
    for s in checked:
        get(db,s)
    return source, mode, active, events


def profile_of(events):
    return {SCHEMA:"legacy-v12",V13_SCHEMA:"v13",V14_SCHEMA:"v14"}[events[0]["schema"]]


def current(active):
    return next((s for s in STAGES if s not in active or active[s]["state"] == "awaiting_user"), None)


def status(source, mode, active, events):
    s = current(active)
    next_action = ("finished" if s is None else "approve" if s in active else "skip_or_import_observation" if s == "render" else "submit")
    reviewed = active.get("review", {}).get("state") == "accepted"
    textstatus = "TEXT_REVIEWED_NOT_RENDERED" if reviewed else active.get("prompts", {}).get("evidence", "NOT_PREPARED")
    video = active.get("render", {}).get("evidence", "NOT_RUN")
    return {"status":"OK_LOCAL_PROJECT","quality_profile":profile_of(events),"mode":mode,"source_sha256":source,"current":s,"next_action":next_action,
            "active":active,"text_status":textstatus,"video_status":video,"video_quality":"NOT_ASSESSED",
            "user_identity":"NOT_AUTHENTICATED","reviewer_identity":"NOT_AUTHENTICATED","audit_events":len(events)}


def files(rawlist):
    paths = {}
    for item in rawlist:
        name,sep,path = item.partition("=")
        require(sep and NAME.fullmatch(name) and name not in paths and path, "expected unique --input NAME=FILE")
        paths[name] = Path(path)
    require(len(paths) <= 100, "too many inputs")
    require(sum(p.stat().st_size for p in paths.values()) <= 300*1024*1024, "per-stage inputs exceed 300 MiB")
    return {k:load(p) for k,p in paths.items()}


def inputs(ins, mandatory="", optional=""):
    req = set(mandatory.split())
    require(req <= set(ins) <= req | set(optional.split()), "input names must include " + str(sorted(req)) + "; optional: " + optional)


def run_verifier(action, original, source, contract, plan, sr, candidate=None, tr=None, *, style=None, checkpoints=None):
    with tempfile.TemporaryDirectory(prefix="s2v-stage-") as tmp:
        d = Path(tmp)
        args = [sys.executable, "-B", str(HERE/"verified_plan.py"), action, "--require-identity"]
        data = {"contract":contract,"plan":plan,"source":source,"source-review":sr}
        if style is not None:
            args += ["--require-style","--style-sha256",digest(style)]
            data["style"] = style
        if checkpoints is not None:
            policy,intent,refs,aesthetic_review=checkpoints
            args += ["--require-checkpoints","--transition-policy-sha256",digest(policy),
                     "--aesthetic-intent-sha256",digest(intent)]
            data.update({"transition-policy":policy,"aesthetic-intent":intent})
            for i,(ident,b) in enumerate(sorted(refs.items())):
                file=d/("aesthetic-ref-"+str(i));file.write_bytes(b)
                args += ["--aesthetic-ref",ident+"="+str(file)]
            if action=="verify":
                require(aesthetic_review is not None,"v14 aesthetic review required")
                data["aesthetic-review"]=aesthetic_review
                args += ["--aesthetic-review-sha256",digest(aesthetic_review)]
        if source != original:
            data["original-source"] = original
        if action == "verify":
            data["prompt"], data["text-review"] = candidate, tr
            args += ["--text-review-sha256", digest(tr)]
        for n, b in data.items():
            p = d/n; p.write_bytes(b); args.extend(["--"+n,str(p)])
        args += ["--contract-sha256",digest(contract),"--source-review-sha256",digest(sr)]
        if action == "prepare":
            args += ["--out",str(d/"candidate"),"--report",str(d/"report")]
        r = subprocess.run(args, capture_output=True, timeout=90, check=False)
        if r.returncode:
            diagnostic = (r.stderr or r.stdout).decode("utf-8", errors="replace")
            try:
                err = parsed((r.stderr or r.stdout))
                diagnostic = str(err.get("reason") or err.get("blockers") or err.get("unverified") or err.get("status"))
            except (ValueError, KeyError, AttributeError):
                pass
            raise Gate("verified_plan " + action + " blocked: " + diagnostic[:1600])
        if action == "prepare":
            return load(d/"candidate"), load(d/"report")
        return r.stdout


def validate(stage, art_raw, ins, db, source_id, active, profile="legacy-v12"):
    art = parsed(art_raw)
    require(type(art) is dict, "stage artifact must be a JSON object")
    out = {}
    def at(s,n,group="inputs"):
        return get(db,active[s][group][n])
    def atext(s):
        return get(db,active[s]["artifact"])
    def base():
        orig = get(db,source_id)
        return orig, at("brief","derived") if "derived" in active["brief"]["inputs"] else orig, at("brief","contract"), at("shots","plan")
    def checkpoint_args(aesthetic_review=None):
        shot_inputs=active["shots"]["inputs"]
        return (get(db,shot_inputs["transition_policy"]),get(db,shot_inputs["aesthetic_intent"]),
                {k[len("aesthetic_ref."):]:get(db,v) for k,v in shot_inputs.items() if k.startswith("aesthetic_ref.")},
                aesthetic_review)
    def check_v14_report(report):
        require(report.get("quality_profile")=="v14" and
                report.get("checkpoint_plan_only")==parsed(at("shots","checkpoint_report","outputs")),
                "v14 checkpoint report missing or differs from current adopted shots")
    if stage == "brief":
        exact(art,"scope source_sha256 contract_sha256 source_policy")
        inputs(ins, "contract","derived")
        textval(art["scope"],"source scope")
        require(art["source_sha256"] == source_id and art["source_policy"] == "verbatim", "unapproved source change: initialize a new authorized project instead")
        pin(art["contract_sha256"],ins["contract"],"contract")
        orig = get(db,source_id)
        src = ins.get("derived",orig)
        c = parsed(ins["contract"])
        require((c.get("quality_profile")=="v14") == (profile=="v14"),
                "v14 project needs v14 contract marker; older profile cannot accept that marker")
        require(c["source_sha256"] == digest(src) and c["source_text"] == src.decode("utf-8"), "contract and exact source disagree")
        import validate_plan as legacy
        legacy.contract_of(c, None)  # Stage boundary: source spans, required events, scene/asset obligations, not a geometry/semantic claim.
        return "SOURCE_BOUND_NOT_SEMANTICALLY_REVIEWED",out
    if stage == "style":
        if profile in {"v13","v14"}:
            from style import validate_style
            inputs(ins)
            validate_style(art, parsed(at("brief","contract")))
            return "SCOPED_LOOK_ADOPTED_NOT_SEMANTICALLY_REVIEWED",out
        exact(art,"visual performance framing"); inputs(ins)
        for k in art:
            textval(art[k],k)
        return "DIRECTING_DESIGN_DECLARED",out
    if stage == "assets":
        from asset_handoff import validate_stage_manifest
        result = validate_stage_manifest(art_raw,ins)
        require(result["status"] == "ASSET_BYTES_BOUND_NOT_VISUALLY_REVIEWED", "asset manifest not valid")
        out["manifest_report"] = encoded(result)
        c = parsed(at("brief","contract"))
        mm = {row["id"]:row for row in art["assets"]}
        if profile in {"v13","v14"}:
            from asset_scope import declared_scope
            require(set(declared_scope(c)) == {key for key, row in mm.items() if row["mode"] == "file"},
                    "asset_shot_scope: registered file IDs must exactly match available contract assets")
        for row in c.get("assets",[]):
            require(row["id"] in mm, "contract asset absent from manifest: "+row["id"])
            ref = mm[row["id"]]
            require((row["role"],row["label"]) == (ref["role"],ref["label"]), "contract and registered asset role/label disagree")
            require((row["status"]=="available") == (ref["mode"]=="file"), "contract availability and actual manifest disagree")
            if "sha256" in row:
                require(row["sha256"] == ref.get("sha256"), "registered asset digest disagrees")
        return result["status"],out
    if stage == "shots":
        exact(art,"shot_ids duration_ms")
        if profile=="v14":
            aesthetic_refs={k[len("aesthetic_ref."):]:v for k,v in ins.items() if k.startswith("aesthetic_ref.")}
            require(all(NAME.fullmatch(k) for k in aesthetic_refs),"invalid aesthetic reference ID")
            inputs(ins,"plan transition_policy aesthetic_intent"," ".join("aesthetic_ref."+k for k in aesthetic_refs))
        else:
            inputs(ins,"plan")
        p = parsed(ins["plan"]); contract = at("brief","contract"); c = parsed(contract)
        pin(p["contract_sha256"],contract,"shot plan contract")
        require(type(art["duration_ms"]) is int and art["duration_ms"]>0 and art["duration_ms"] == c["duration_ms"], "duration differs from original contract")
        rows = p["shots"]; require(type(rows) is list and rows, "shot list required")
        ids = [r["id"] for r in rows]
        require(art["shot_ids"] == ids and len(set(ids)) == len(ids), "ordered unique shot ids differ from plan")
        ca = {r["id"]:r for r in c.get("assets",[])}
        ma = {r["id"]:r for r in parsed(atext("assets"))["assets"]}
        head = 0
        for r in rows:
            require(type(r["start_ms"]) is int and type(r["end_ms"]) is int and r["start_ms"] == head < r["end_ms"],"shot timeline discontinuity")
            head = r["end_ms"]
            textval(r.get("visual"), "shot visual")
            for field in ("framing","position","looking","movement"):
                textval(r["camera"].get(field), "shot camera " + field)
            refs = r.get("refs",[])
            require(type(refs) is list and len(set(refs)) == len(refs), "invalid shot references")
            for name in refs:
                require(name in ca and name in ma and ca[name]["status"] == "available" and ma[name]["mode"] == "file"
                        and name in active["assets"]["inputs"] and active["assets"]["inputs"][name] == ma[name]["sha256"],
                        "shot references missing/unavailable bytes: "+str(name))
        require(head == art["duration_ms"], "final shot does not meet locked duration")
        import validate_plan as legacy
        structural = legacy.validate(c,contract,p,digest(contract))
        out["structural_report"]=encoded(structural)
        if profile in {"v13","v14"}:
            from style import compile_style
            from asset_scope import validate_asset_scope
            out["asset_scope_report"] = encoded(validate_asset_scope(c, p))
            _, report = compile_style(parsed(atext("style")), c, p)
            out["style_copy_report"]=encoded(report)
        if profile=="v14":
            from checkpoints import evaluate_plan, READY
            ck,maps=evaluate_plan(contract,ins["plan"],atext("style"),ins["transition_policy"],
                                  digest(ins["transition_policy"]),ins["aesthetic_intent"],aesthetic_refs)
            require(ck["status"]==READY,"v14 independent planning checkpoint blocked: "+str(ck["blockers"]))
            require(not ({row["sha256"] for row in ma.values() if row["mode"]=="file"} & set(ck["planned_map_sha256"].values())),
                    "blocking QA map cannot be a visual generator attachment")
            out["checkpoint_report"]=encoded(ck)
            for name,b in maps.items():
                out["blocking_map."+name]=b
        return "SHOTS_BOUND_NOT_RENDERED",out
    if stage == "prompts":
        exact(art,"source_review_sha256"); inputs(ins,"source_review","candidate")
        pin(art["source_review_sha256"],ins["source_review"],"source review")
        out["candidate"],out["report"] = run_verifier("prepare",*base(),ins["source_review"],style=atext("style") if profile in {"v13","v14"} else None,checkpoints=checkpoint_args() if profile=="v14" else None)
        report = parsed(out["report"])
        if profile in {"v13","v14"}:
            require(report.get("quality_profile")==profile and report["binding"].get("style_sha256")==active["style"]["artifact"] and
                    report["style_copy_plan_only"]==parsed(at("shots","style_copy_report","outputs")) and
                    report["asset_scope_plan_only"]==parsed(at("shots","asset_scope_report","outputs")),
                    "strict scoped style transfer not bound to adopted bytes and shot roster")
        if profile=="v14":
            check_v14_report(report)
        require(report.get("identity_mode") == "strict_v12" and report["binding"]["candidate_sha256"] == digest(out["candidate"]), "strict compiled bytes not bound to report")
        if "candidate" in ins:
            require(ins["candidate"] == out["candidate"],"supplied prompt differs from compiled candidate")
        require(report["status"] in {"DRAFT_AWAITING_TEXT_REVIEW","DRAFT_UNVERIFIED"}, "preflight did not generate a draft")
        return report["status"],out
    if stage == "review":
        extra=" aesthetic_review" if profile=="v14" else ""
        extra_sha=" aesthetic_review_sha256" if profile=="v14" else ""
        exact(art,"text_review_sha256 stage_review_sha256"+extra_sha)
        inputs(ins,"text_review stage_review"+extra)
        for k in ins:
            pin(art[k+"_sha256"],ins[k],k)
        d = parsed(ins["stage_review"])
        exact(d,"schema reviewer author status unresolved stage_pins candidate_sha256 checks")
        require(d["schema"] == "production-stage-review/1" and d["status"] == "accepted" and d["unresolved"] == [], "stage review not accepted")
        author,reviewer=textval(d["author"],"author").strip().casefold(),textval(d["reviewer"],"reviewer").strip().casefold()
        require(author != reviewer, "same declared author and reviewer")
        checks=CHECKS | V14_CHECKS if profile=="v14" else CHECKS
        require(type(d["checks"]) is list and len(d["checks"]) == len(checks) and set(d["checks"]) == checks, "missing or repeated cross-stage review checks")
        require(d["stage_pins"] == {k:v["pin"] for k,v in active.items()}, "stale or incomplete stage review")
        cand = at("prompts","candidate","outputs")
        pin(d["candidate_sha256"],cand,"stage review candidate")
        out["report"] = run_verifier("verify",*base(),at("prompts","source_review"),candidate=cand,tr=ins["text_review"],style=atext("style") if profile in {"v13","v14"} else None,checkpoints=checkpoint_args(ins.get("aesthetic_review")) if profile=="v14" else None)
        q = parsed(out["report"])
        if profile in {"v13","v14"}:
            require(q.get("quality_profile")==profile and q["binding"].get("style_sha256")==active["style"]["artifact"] and
                    q["style_copy_plan_only"]==parsed(at("shots","style_copy_report","outputs")) and
                    q["asset_scope_plan_only"]==parsed(at("shots","asset_scope_report","outputs")),
                    "strict verify lost adopted scoped style binding")
        if profile=="v14":
            check_v14_report(q)
            require(q["aesthetic_review_sha256"]==digest(ins["aesthetic_review"]) and
                    q["aesthetic_text_review"]["status"]=="AESTHETIC_TEXT_REVIEW_DECLARED_NOT_RENDERED",
                    "v14 independent aesthetic-text gate not accepted")
        require(q.get("identity_mode")=="strict_v12" and q["shot_identity_plan_only"]["status"] in {"PASS","NOT_REQUESTED"} and q["status"]=="TEXT_REVIEWED_NOT_RENDERED" and q["binding"]["candidate_sha256"] == digest(cand), "actual verify did not accept the bound candidate")
        return "TEXT_REVIEWED_NOT_RENDERED",out
    if stage == "render":
        if profile=="v14":
            from asset_handoff_v14 import validate_local_observation, validate_packet_against_inputs
            policy,_,_,_ = checkpoint_args()
            # Do not accept a stale checkpoint or a changed implementation at media intake.
            stored_review = at("review","report","outputs")
            regenerated = run_verifier("verify",*base(),at("prompts","source_review"),
                                       candidate=at("prompts","candidate","outputs"),
                                       tr=at("review","text_review"),style=atext("style"),
                                       checkpoints=checkpoint_args(at("review","aesthetic_review")))
            require(regenerated==stored_review,"v14 review/checkpoints differ from current exact replay")
        else:
            from asset_handoff import validate_local_observation, validate_packet_against_inputs
        multi = set(art) == {"observations"}
        rows=art["observations"] if multi else [art]
        require(type(rows) is list and 1 <= len(rows) <= 30, "expected one to thirty local clip observations")
        expected = {"candidate_sha256":active["prompts"]["outputs"]["candidate"],"contract_sha256":active["brief"]["inputs"]["contract"],
                    "plan_sha256":active["shots"]["inputs"]["plan"],"verify_report_sha256":active["review"]["outputs"]["report"],
                    "manifest_sha256":active["assets"]["artifact"]}
        expected_args=(at("review","report","outputs"),at("brief","contract"),at("shots","plan"),
                       at("prompts","candidate","outputs"),atext("assets"),{k:get(db,v) for k,v in active["assets"]["inputs"].items()})
        seen=set(); probes={}; imported={}; edges={}
        for row in rows:
            exact(row,("clip_id " if multi else "")+"packet_sha256 media_sha256 observation_sha256"+(" continuity_pins" if profile=="v14" else ""))
            suffix=""
            if multi:
                cid=textval(row["clip_id"],"clip ID"); require(NAME.fullmatch(cid),"invalid clip ID"); suffix="."+cid
            group={}
            for k in ("packet","media","observation"):
                key=k+suffix
                require(key in ins and key not in seen,"missing/duplicate clip input: "+key)
                seen.add(key);group[k]=ins[key];pin(row[k+"_sha256"],group[k],k)
            if profile=="v14":
                cpins=row["continuity_pins"]
                names={"prior_packet","prior_media","prior_observation","prior_assessment","frame","receipt","frame_review"}
                require(type(cpins) is dict and set(cpins) in (set(),names),"v14 continuity_pins must cover all seven actual edge files or explicitly none")
                edge={}
                for name,required_pin in cpins.items():
                    key="continuity."+name+suffix
                    require(key in ins and key not in seen,"missing or duplicate V14 continuity input: "+key)
                    seen.add(key)
                    pin(required_pin,ins[key],key)
                    edge[name]=ins[key]
                    if name in {"prior_packet","prior_media","prior_assessment","receipt","frame_review"}:
                        edge[name+"_sha256"]=required_pin
                validate_packet_against_inputs(group["packet"],*expected_args,policy=policy,policy_sha256=digest(policy),continuity_inputs=edge or None)
            else:
                validate_packet_against_inputs(group["packet"],*expected_args)
            q = validate_local_observation(group["observation"],group["media"],group["packet"])
            require(all(q["binding"].get(k)==v for k,v in expected.items()) and
                    q.get("status")=="LOCAL_VIDEO_CONTAINER_PROBED_ORIGIN_UNVERIFIED","local observation bound to a different package or project")
            clip=q["clip_id"]
            require(clip not in probes and (not multi or clip==row["clip_id"]),"duplicate or wrong observed clip")
            probes[clip]=q
            if profile=="v14":
                imported[clip]={k:digest(group[k]) for k in ("packet","media","observation")}
                if edge:
                    edges[clip]={k:digest(edge["prior_"+k]) for k in ("packet","media","observation")}
            out["local_probe"+suffix]=encoded(q)
        require(set(ins)==seen,"unexpected observation group files")
        if profile=="v14":
            from checkpoints import validate_render_chain
            routes=parsed(stored_review)["checkpoint_plan_only"]["gates"]["transition_plan"]["report"]["routes"]
            out["continuity_chain_report"]=encoded(validate_render_chain(routes,imported,edges))
        return "LOCAL_VIDEO_CONTAINER_PROBED_ORIGIN_UNVERIFIED",out
    raise Gate("unknown stage")


def pars():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="cmd", required=True)
    s=subs.add_parser("schema"); s.add_argument("stage",choices=STAGES,nargs="?")
    for n in ("init","status","history","submit","approve","back","skip","export"):
        s=subs.add_parser(n); s.add_argument("project",type=Path)
        if n in {"submit","approve","back","skip","export"}:
            s.add_argument("stage",choices=(*STAGES,"source") if n=="export" else STAGES)
        if n=="init":
            s.add_argument("--source",type=Path,required=True); s.add_argument("--mode",choices=MODES,required=True); s.add_argument("--profile",choices=PROFILES,default="legacy-v12")
        if n=="submit":
            s.add_argument("--artifact",type=Path,required=True); s.add_argument("--input",action="append",default=[])
        if n=="approve":
            s.add_argument("--pin",required=True); s.add_argument("--by",choices=("user","agent"),required=True); s.add_argument("--note",required=True)
        if n in {"back","skip"}:
            s.add_argument("--reason",required=True)
        if n=="export":
            s.add_argument("--name",default="artifact"); s.add_argument("--out",type=Path,required=True); s.add_argument("--revision",help="exact accepted or archived submission event pin")
    return p


def workflow(a):
    if a.cmd=="schema":
        f = HERE.parent/"references"/"production-contract.md"
        spec = load(f).decode("utf-8")
        if a.stage:
            spec="\n".join(l for l in spec.splitlines() if l.startswith("- "+a.stage+":"))
        return {"status":"SCHEMA","schema":SCHEMA,"profiles":list(PROFILES),"v13_schema":V13_SCHEMA,"v14_schema":V14_SCHEMA,"stages":list(STAGES),"specification":spec}
    directory=a.project.resolve()
    if a.cmd=="init":
        original=load(a.source, JSON_LIMIT)
        require(bool(original.decode("utf-8").strip()),"original source is empty")
        directory.mkdir(parents=True,exist_ok=True)
    file=directory/"workflow.sqlite3"
    if not file.is_file():
        require(a.cmd=="init" and not any(directory.iterdir()),"use an existing production project or a new empty directory")
    require(not file.is_symlink(),"project DB may not be a symlink")
    db=sqlite3.connect(str(file) if a.cmd=="init" else file.as_uri()+"?mode=rw",uri=a.cmd!="init",timeout=10,isolation_level=None)
    try:
        if a.cmd in {"status","history","export"}:
            db.execute("pragma query_only=on"); db.execute("begin")
        else:
            db.execute("begin immediate")
        if a.cmd=="init":
            tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            if not tables:
                db.execute("create table checkpoint(id integer primary key check(id=1), seq integer not null, hash text not null)")
                db.execute("create table objects(sha text primary key, data blob not null)")
                db.execute("create table events(seq integer primary key, hash text unique not null, body blob not null)")
                import uuid
                append(db, {"op":"init","project_id":uuid.uuid4().hex,"schema":{"legacy-v12":SCHEMA,"v13":V13_SCHEMA,"v14":V14_SCHEMA}[a.profile],"mode":a.mode,"source":put(db,original)})
            else:
                require(tables == {"objects","events","checkpoint"}, "not a production workflow DB")
        source,mode,act,ev = replay(db)
        s = getattr(a,"stage",None)
        if a.cmd=="init":
            require(mode==a.mode and source==digest(original) and profile_of(ev)==a.profile,"existing project has a different source/mode/profile; unchanged")
        elif a.cmd=="submit":
            raw = load(a.artifact,JSON_LIMIT); ins = files(a.input)
            frozen = {k:digest(v) for k,v in ins.items()}
            if s in act:
                require("artifact" in act[s] and act[s]["artifact"]==digest(raw) and act[s]["inputs"]==frozen,"stage already has different content; back first")
            else:
                require(s==current(act), "wrong stage: expected "+str(current(act)))
                evidence, out = validate(s,raw,ins,db,source,act,profile_of(ev))
                decision = {"guided":"AWAITING_USER_DECLARATION","direct":"AGENT_LOCAL_VALIDATION",
                            "autonomous":"AUTONOMOUS_LOCAL_VALIDATION"}[mode]
                append(db, {"op":"submit","stage":s,"state":"awaiting_user" if mode=="guided" else "accepted",
                        "evidence":evidence,"decision":decision,"dependencies":{k:v["pin"] for k,v in act.items()},
                        "artifact":put(db,raw),"inputs":{k:put(db,v) for k,v in ins.items()},"outputs":{k:put(db,v) for k,v in out.items()}})
        elif a.cmd=="approve":
            textval(a.note,"approval reason")
            require(mode=="guided" and a.by=="user","only a separate declared user decision resolves a guided stage")
            require(s in act and a.pin == act[s]["pin"],"missing stage or stale approval pin")
            if act[s]["state"]=="accepted":
                previous = next((e for e in reversed(ev) if e["op"]=="approve" and e["stage"]==s and e["pin"]==a.pin),None)
                # approval event's public hash is event_pin; "pin" for approve points to the submission.
                require(previous and previous["note"]==a.note and previous["by"]==a.by,"already approved under a different decision")
            else:
                require(s==current(act) and act[s]["state"]=="awaiting_user","stage not awaiting approval")
                append(db,{"op":"approve","stage":s,"pin":a.pin,"by":a.by,"note":a.note})
        elif a.cmd=="back":
            textval(a.reason,"rollback reason")
            require(s in act,"can only return to an existing stage")
            append(db,{"op":"back","stage":s,"reason":a.reason,"invalidated":{k:act[k]["pin"] for k in STAGES[STAGES.index(s):] if k in act}})
        elif a.cmd=="skip":
            textval(a.reason,"skip reason")
            require(s=="render","only render is optional")
            if s in act:
                require(act[s]["state"]=="skipped" and ev[-1]["op"]=="skip" and ev[-1]["reason"]==a.reason,"stage already resolved; back first")
            else:
                require(s==current(act),"cannot skip prerequisites")
                append(db,{"op":"skip","stage":s,"reason":a.reason,"evidence":"NOT_RUN"})
        elif a.cmd=="export":
            if s=="source":
                require(a.name=="artifact" and not a.revision,"source export has no named output or revisions")
                sha=source
            else:
                if a.revision:
                    aa=next((e for e in ev if e["op"]=="submit" and e["event_pin"]==a.revision and e["stage"]==s),None)
                    require(aa is not None,"unknown stage revision")
                else:
                    require(s in act and "artifact" in act[s],"no active artifact for this stage")
                    aa=act[s]
                if a.name=="artifact":
                    sha=aa["artifact"]
                elif a.name in aa["outputs"]:
                    sha=aa["outputs"][a.name]
                else:
                    require(a.name in aa["inputs"],"unknown input/output name")
                    sha=aa["inputs"][a.name]
            data=get(db,sha)
            with a.out.open("xb") as f:
                f.write(data)
            db.commit();return {"status":"EXPORTED_LOCAL_BYTES","stage":s,"name":a.name,"sha256":sha,"bytes":len(data)}
        if a.cmd=="history":
            # Check also archived evidence, while status checks active evidence only.
            for e in ev:
                if e["op"]=="submit":
                    for sha in {e["artifact"],*e["inputs"].values(),*e["outputs"].values()}:
                        get(db,sha)
            res={"status":"LOCAL_AUDIT_LOG","events":ev}
        else:
            res=status(*replay(db))
            res["project_id"]=ev[0]["project_id"]
            rstage=res["active"].get("render",{})
            observed={}; planned=[]; durations={}; media={}
            if "shots" in res["active"]:
                shot_plan=parsed(get(db,res["active"]["shots"]["inputs"]["plan"]))
                planned=list(dict.fromkeys(r["clip_id"] for r in shot_plan["shots"]))
                for r in shot_plan["shots"]:
                    durations[r["clip_id"]]=durations.get(r["clip_id"],0)+r["end_ms"]-r["start_ms"]
            for k,v in rstage.get("outputs",{}).items():
                if k=="local_probe" or k.startswith("local_probe."):
                    q=parsed(get(db,v)); cid=q["clip_id"]; observed[cid]=q["shot_ids"]
                    media[cid]={"planned_ms":durations[cid],"observed_ms":q["metadata"]["duration_ms"],"media_sha256":q["media_sha256"]}
            missing=[c for c in planned if c not in observed]
            res["media_coverage"]={"observed_clip_ids":list(observed),"unobserved_clip_ids":missing,
                "status":"NONE" if not observed else "PARTIAL_LOCAL_CONTAINERS_UNVERIFIED" if missing else "ALL_LOCAL_CONTAINERS_UNVERIFIED",
                "whole_project_assessed":False,"clip_measures":media,
                "duration_mismatch_clip_ids":[cid for cid in media if media[cid]["planned_ms"]!=media[cid]["observed_ms"]],
                "reused_media_bytes_across_clips":len({m["media_sha256"] for m in media.values()})<len(media)}
            res["local_media_scope"]={"clip_id":next(iter(observed)) if len(observed)==1 else None,
                                     "shot_ids":[x for group in observed.values() for x in group],
                                     "whole_project_assessed":False} if observed else None
            if res["quality_profile"]=="v14":
                cstatus={"planning":"NOT_RUN","gates":{},"aesthetic_text":"NOT_RUN","actual_visual_quality":"NOT_ASSESSED",
                         "media_status":res["video_status"],"real_continuity_edges":"NOT_RUN"}
                if "shots" in res["active"]:
                    ck=parsed(get(db,res["active"]["shots"]["outputs"]["checkpoint_report"]))
                    cstatus.update(planning=ck["status"],gates={k:v["status"] for k,v in ck["gates"].items()},
                                   checkpoint_report_sha256=res["active"]["shots"]["outputs"]["checkpoint_report"])
                    cstatus["transition_routes"]=ck["gates"]["transition_plan"]["report"]["routes"]
                if "review" in res["active"] and res["active"]["review"]["state"]=="accepted":
                    rv=parsed(get(db,res["active"]["review"]["outputs"]["report"]))
                    cstatus["aesthetic_text"]=rv["aesthetic_text_review"]["status"]
                if observed:
                    chain=parsed(get(db,rstage["outputs"]["continuity_chain_report"]))
                    cstatus["real_continuity_edges"]=chain["status"]
                    cstatus["continuity_chain"]=chain
                res["independent_checkpoints"]=cstatus
            if rstage.get("state")=="accepted" and observed and missing and res["current"] is None:
                res["next_action"]="partial_media_optional_back_render_to_add"
        db.commit()
        return res
    finally:
        db.close()


def main():
    args=pars().parse_args()
    try:
        print(json.dumps(workflow(args), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        return 0
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError,OSError,
            ImportError,sqlite3.Error,subprocess.SubprocessError) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"video_quality":"NOT_ASSESSED"},ensure_ascii=False), file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
