#!/usr/bin/env python3
"""Local-only material binding, per-clip visual packet and evidence intake. No generation or network."""
import argparse, hashlib, io, json, math, re, shutil, subprocess, sys, tempfile, wave, zipfile
from pathlib import Path

M = 1024 * 1024
MAX_IMG, MAX_MEDIA, MAX_PACKET, MAX_TEXT = 20*M, 128*M, 128*M, 12*M
MAX_ENTRIES = 128
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
ROLES = {"character","scene","prop","style","continuity","audio","other"}
EXT = {"image/png":"png","image/jpeg":"jpg","image/webp":"webp","audio/wav":"wav"}
LIMITS = ("No network, clipboard or renderer call. Local byte matches are not content, "
          "reviewer identity, platform receipt or video acceptance.")
SHA_FIELDS = {"candidate_sha256","contract_sha256","plan_sha256","verify_report_sha256","manifest_sha256"}

def need(test,msg):
    if not test: raise ValueError(msg)
def h(b): return hashlib.sha256(b).hexdigest()
def dump(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
def obj(pairs):
    d=dict(pairs); need(len(d)==len(pairs),"duplicate JSON key"); return d
def loads(b):
    return json.loads(b.decode("utf-8"),object_pairs_hook=obj,parse_constant=lambda _:need(False,"nonfinite number"))
def keys(x,ks):
    need(type(x) is dict and set(x)==set(ks),"missing or unsupported object fields")
def ident(v):
    need(type(v) is str and ID.fullmatch(v),"invalid id");return v
def pin(v):
    need(type(v) is str and HEX.fullmatch(v),"invalid SHA-256 pin");return v
def ishash(b,s): need(h(b)==pin(s),"byte digest disagrees with expected pin")
def st(v):
    need(type(v) is str and 0<len(v.strip())<=1200 and not any(ord(c)<32 for c in v),"invalid text field");return v
def read(p,limit):
    p=Path(p); need(not p.is_symlink() and p.is_file(),"input must be a regular local file")
    need(p.stat().st_size<=limit,"file too large")
    with p.open("rb") as f:b=f.read(limit+1)
    need(len(b)<=limit,"input size limit");return b
def emit(p,b):
    with Path(p).open("xb") as f: f.write(b)
def input_map(pairs):
    out={}; total=0
    for item in pairs:
        aid,sep,path=item.partition("=");ident(aid)
        need(sep and aid not in out,"duplicate or malformed file ID")
        out[aid]=read(path,MAX_IMG);total+=len(out[aid]);need(total<=MAX_PACKET,"too many reference bytes")
    return out
def media_header(b,mt):
    # Signature is type routing, not a decode or visual inspection.
    need(0<len(b)<=MAX_IMG,"reference size invalid")
    ok= ((mt=="image/png" and len(b)>=33 and b[:8]==b'\x89PNG\r\n\x1a\n' and b[12:16]==b'IHDR')
         or (mt=="image/jpeg" and b.startswith(b'\xff\xd8\xff') and b.endswith(b'\xff\xd9'))
         or (mt=="image/webp" and len(b)>=20 and b[:4]==b'RIFF' and b[8:12]==b'WEBP')
         or (mt=="audio/wav" and len(b)>=44 and b[:4]==b'RIFF' and b[8:12]==b'WAVE'))
    need(ok,"asset media signature does not match declared type")
    if mt=="audio/wav":
        try:
            with wave.open(io.BytesIO(b)) as w:
                need(w.getnframes()>0 and w.getnchannels()>0 and w.getframerate()>0,"invalid WAV header")
                need(w.getnframes()*w.getnchannels()*w.getsampwidth()<=len(b),"truncated WAV frames")
                need(len(w.readframes(w.getnframes()))==w.getnframes()*w.getnchannels()*w.getsampwidth(),"missing WAV sample bytes")
        except (wave.Error,EOFError) as e: raise ValueError("unreadable PCM WAV") from e
        return
    try:from PIL import Image
    except ImportError as e:raise ValueError("Pillow required to validate image references; empty/text-only inventories do not require it") from e
    for verify in [True,False]:
        try:
            with Image.open(io.BytesIO(b)) as im:
                need(im.format=={"image/png":"PNG","image/jpeg":"JPEG","image/webp":"WEBP"}[mt],"decoded type mismatch")
                need(0<im.width*im.height<=24_000_000 and not getattr(im,"is_animated",False),"single still image up to 24 MP required")
                if verify: im.verify()
                else: im.load()
        except (Image.DecompressionBombError,OSError,SyntaxError,EOFError) as e:raise ValueError("unreadable reference image") from e

def validate_stage_manifest(manifest_bytes, files):
    need(type(manifest_bytes) is bytes and len(manifest_bytes)<=MAX_TEXT and type(files) is dict,"manifest or file map invalid")
    m=loads(manifest_bytes);keys(m,{"schema","assets"})
    need(m["schema"]=="local-reference-manifest/1" and type(m["assets"]) is list and len(m["assets"])<=1000,"invalid manifest")
    bound=[];unbound=[];roles={};total=0
    for a in m["assets"]:
        need(type(a) is dict,"invalid asset")
        k={"id","role","label","mode"}
        mode=a.get("mode");need(mode in ("file","text_only","missing"),"unknown asset mode")
        keys(a,k|({"media_type","sha256"} if mode=="file" else {"reason"}))
        aid=ident(a["id"]); need(aid not in roles,"duplicate asset id")
        role=a["role"]; need(role in ROLES,"unknown asset role");roles[aid]=role;st(a["label"])
        if mode=="file":
            mt=a["media_type"]; need(mt in EXT and ((mt=="audio/wav")==(role=="audio")),"invalid role/media pairing")
            need(aid in files and type(files[aid]) is bytes,"required reference bytes missing")
            b=files[aid];total+=len(b);need(total<=MAX_PACKET,"too many reference bytes")
            ishash(b,a["sha256"]);media_header(b,mt);bound.append(aid)
        else:st(a["reason"]);unbound.append(aid)
    need(set(bound)==set(files),"extra or missing asset files")
    return {"status":"ASSET_BYTES_BOUND_NOT_VISUALLY_REVIEWED","manifest_sha256":h(manifest_bytes),
            "bound_ids":bound,"unbound_ids":unbound,"roles_by_id":roles}
def visual_blocks(cand):
    # Parse fence boundaries, not a global regex over generation/post/QA text. Preserve exact block bytes (one terminal LF).
    lines=cand.splitlines(keepends=True);section=None;opened=None;cap=None;out=[];saw=set()
    expected=[b"## "+s.encode()+b"\n" for s in ("画面轨｜按生成段复制","配音、拟音与后期叠字｜不送画面生成模型","审阅轨｜不投喂")]
    for line in lines:
        if opened is not None:
            if line.rstrip(b'\n')==opened:
                if cap is not None:out.append(b''.join(cap))
                cap=opened=None
            elif cap is not None:cap.append(line)
            continue
        if line in expected:
            idx=expected.index(line);need(idx==len(saw),"duplicate/out-of-order track");saw.add(idx);section=idx
        elif (m:=re.fullmatch(rb'(`{3,})text\n',line)):
            opened=m.group(1);cap=[] if section==0 else None
    need(opened is None and saw=={0,1,2} and out,"missing/unclosed/wrong candidate tracks")
    return out
def packet_data(v,c,p,cand,m,files,clip,*,allow_v14=False):
    need(v.get("schema")=="script-video-preflight-report/1" and v.get("status")=="TEXT_REVIEWED_NOT_RENDERED" and v.get("rendered_video_status")=="NOT_RUN"
         and v.get("blockers")==[] and v.get("unverified")==[],"verified text report required (no draft/unknown)")
    need(v.get("text_review_status")=="EXTERNAL_PIN_DECLARATION_NOT_AUTHENTICATED" and
         HEX.fullmatch(v.get("text_review_sha256","")) and v.get("reviewer_identity_status")=="NOT_AUTHENTICATED",
         "missing independent text review fields")
    bind=v["binding"];need(bind["candidate_sha256"]==h(cand) and bind["contract_sha256"]==h(c) and bind["plan_sha256"]==h(p),"review inputs do not match")
    cd,pd=loads(c),loads(p); need(pd["contract_sha256"]==h(c),"plan is not bound to this contract")
    need(allow_v14 or (cd.get("quality_profile")!="v14" and v.get("quality_profile")!="v14"), "V1.4 contract/report requires strict asset_handoff_v14; legacy pack blocked")
    validate_stage_manifest(m,files);reg={a['id']:a for a in loads(m)['assets']}
    all_assets={a["id"]:a for a in cd.get("assets",[])}; clips={}
    for shot in pd["shots"]:clips.setdefault(ident(shot["clip_id"]),[]).append(shot)
    need(clip in clips,"unknown generation clip_id")
    parts=visual_blocks(cand);need(len(parts)==len(clips),"one visual block per clip required")
    payload=parts[list(clips).index(clip)]; need(bool(payload.strip()),"empty visual block")
    shots=clips[clip]; refs=[]; records={}; shot_ids=[]
    for shot in shots:
        sid=ident(shot["id"]);need(sid not in shot_ids,"duplicate shot"); shot_ids.append(sid)
        for aid in shot.get("refs",[]):
            a=all_assets.get(aid,{});b=reg.get(aid,{})
            need(a.get("status")=="available" and b.get("mode")=="file","shot requires actual file; missing or text substitute is not an attachment")
            need(a["role"]==b["role"] and a["label"]==b["label"],"reference identity/role mismatch")
            if "sha256" in a:need(a["sha256"]==b["sha256"],"reference digest differs from contract")
            need(a['role']!='audio',"audio belongs in separate post workflow, not the visual packet")
            if aid not in records:
                name=f"refs/{len(refs)+1:03d}."+EXT[b["media_type"]]
                r={"id":aid,"role":a["role"],"label":a["label"],"sha256":b["sha256"],"member":name,
                   "media_type":b["media_type"],"shot_ids":[]};refs.append(r);records[aid]=r
            need(sid not in records[aid]['shot_ids'],"duplicate shot reference");records[aid]['shot_ids'].append(sid)
    # A clip-level generator cannot hide attachments until a later shot reliably. No silent cross-shot exposure.
    need(all(r["shot_ids"]==shot_ids for r in refs),"reference scope is narrower than this clip: split the clip and review again, or use text only")
    return payload,refs,shot_ids
def write_zip(parts):
    bio=io.BytesIO()
    with zipfile.ZipFile(bio,"w") as z:
        for name,b in parts.items():
            info=zipfile.ZipInfo(name,(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_STORED; info.external_attr=0o600<<16;z.writestr(info,b)
    return bio.getvalue()
def built_packet(va,c,p,ca,m,f,clip,*,allow_v14=False):
    pay,refs,shots=packet_data(loads(va),c,p,ca,m,f,clip,allow_v14=allow_v14)
    binding={"candidate_sha256":h(ca),"contract_sha256":h(c),"plan_sha256":h(p),"verify_report_sha256":h(va),"manifest_sha256":h(m)}
    meta={"schema":"local-shot-packet/1","clip_id":clip,"shot_ids":shots,"status":"HANDOFF_PREPARED_NOT_SENT","binding":binding,
          "prompt_sha256":h(pay),"references":refs}
    z=write_zip({"packet.json":dump(meta),"visual.txt":pay,**{r["member"]:f[r["id"]] for r in refs}})
    need(len(z)<=MAX_PACKET,"packet exceeds size limit");return z,meta
def validate_packet_against_inputs(packet_bytes, verified_report_bytes, contract_bytes, plan_bytes, cand_bytes, manifest_bytes, files,*,allow_v14=False):
    md=parse_packet(packet_bytes)
    expected,_=built_packet(verified_report_bytes,contract_bytes,plan_bytes,cand_bytes,manifest_bytes,files,md["clip_id"],allow_v14=allow_v14)
    need(packet_bytes==expected,"packet is not the exact packet reproduced from current approved text, plan, references and review")
    return md
def make_packet(a):
    va=read(a.report,MAX_TEXT);ishash(va,a.report_sha256)
    m=read(a.manifest,MAX_TEXT);ishash(m,a.manifest_sha256);f=input_map(a.file)
    c,p,ca=read(a.contract,MAX_TEXT),read(a.plan,MAX_TEXT),read(a.candidate,MAX_TEXT)
    z,meta=built_packet(va,c,p,ca,m,f,a.clip)
    parse_packet(z);emit(a.out,z);return {"status":meta["status"],"packet_sha256":h(z),"clip_id":a.clip,"reference_count":len(meta["references"]),"renderer":"NOT_RUN"}
def parse_packet(b):
    need(len(b)<=MAX_PACKET,"packet too large")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        infos=z.infolist();names=[i.filename for i in infos]; need(len(infos)<=MAX_ENTRIES and len(names)==len(set(names)),"packet count/duplicate")
        need(all(i.compress_type==zipfile.ZIP_STORED and (i.flag_bits&1)==0 and i.file_size==i.compress_size and i.file_size<=max(MAX_IMG,MAX_TEXT) for i in infos),"unsupported packet member")
        need("packet.json" in names and "visual.txt" in names,"missing packet fields")
        md=loads(z.read('packet.json'));keys(md,{"schema","clip_id","shot_ids","status","binding","prompt_sha256","references"})
        need(md["schema"]=="local-shot-packet/1" and md["status"]=="HANDOFF_PREPARED_NOT_SENT","unsupported packet")
        keys(md["binding"],SHA_FIELDS);[pin(t) for t in md["binding"].values()];ident(md["clip_id"])
        s=md["shot_ids"];need(type(s) is list and s and len(s)==len(set(s)),"invalid shot list");[ident(x) for x in s]
        pay=z.read("visual.txt");ishash(pay,md["prompt_sha256"]);need(0<len(pay)<=MAX_TEXT and bool(pay.decode("utf-8").strip()),"invalid payload")
        refs=md["references"];need(type(refs) is list,"invalid refs")
        paths={"packet.json","visual.txt"};ids=set()
        for n,r in enumerate(refs,1):
            keys(r,{"id","role","label","sha256","member","media_type","shot_ids"})
            aid=ident(r["id"]);need(aid not in ids and r["role"] in ROLES-{"audio"},"bad ref identity");ids.add(aid);st(r["label"])
            mt=r["media_type"];need(mt in EXT and mt!="audio/wav" and r["member"]==f"refs/{n:03d}."+EXT[mt] and r["shot_ids"]==s,"attachment scope/path")
            name=r["member"];paths.add(name);rb=z.read(name);ishash(rb,r["sha256"]);media_header(rb,mt)
        need(paths==set(names),"unlisted or missing packet members")
        return md
def probe_video(b):
    need(type(b) is bytes and 12<=len(b)<=MAX_MEDIA,"missing/oversize media")
    # Only standalone ISO-BMFF (MP4/MOV) or EBML WebM/MKV. No playlists/remote resources.
    fmt="mov" if b[4:8]==b'ftyp' else "matroska" if b[:4]==b'\x1a\x45\xdf\xa3' else None
    need(fmt is not None,"unsupported video container; MP4/MOV/WebM/MKV only")
    cmd=shutil.which('ffprobe');need(cmd is not None,"ffprobe unavailable: local video not probed")
    # Seekable input needed for MOV with tail metadata. Protocols disabled except local file. MOV external drefs disabled.
    with tempfile.TemporaryDirectory() as t:
        f=Path(t)/"input";f.write_bytes(b)
        args=[cmd,"-v","error","-protocol_whitelist","file","-f",fmt]
        if fmt=="mov":args+=["-enable_drefs","0","-use_absolute_path","0"]
        args+=["-print_format","json","-show_entries","stream=codec_type,codec_name,width,height:stream_disposition=attached_pic:format=duration",str(f)]
        r=subprocess.run(args,cwd=t,stdin=subprocess.DEVNULL,capture_output=True,timeout=20,check=False)
    need(r.returncode==0 and len(r.stdout)<M,"video container not probeable")
    info=loads(r.stdout);dur=float(info.get("format",{}).get("duration","0"));need(math.isfinite(dur) and dur>0,"no measurable duration")
    video=next((x for x in info.get("streams",[]) if x.get("codec_type")=="video" and x.get("disposition",{}).get("attached_pic",0)==0),None)
    need(video and type(video.get("width")) is int and video["width"]>0 and type(video.get("height")) is int and video["height"]>0,"no actual video stream")
    ms=int(round(dur*1000));need(ms>0,"zero duration")
    return {"container":fmt,"video_codec":video["codec_name"],"width":video["width"],"height":video["height"],"duration_ms":ms}
def observation(packet,media):
    md=parse_packet(packet)
    return {"schema":"local-video-observation/1","status":"LOCAL_VIDEO_CONTAINER_PROBED_ORIGIN_UNVERIFIED",
            "packet_sha256":h(packet),"media_sha256":h(media),"binding":md["binding"],"clip_id":md["clip_id"],
            "shot_ids":md["shot_ids"],"metadata":probe_video(media),"visual_review":"NOT_RUN","renderer_origin":"UNVERIFIED"}
def validate_local_observation(report_bytes, media_bytes, packet_bytes):
    actual=observation(packet_bytes,media_bytes);need(dump(loads(report_bytes))==dump(actual),"report disagrees with local result/container/packet")
    return actual
def loadpkt(a):
    b=read(a.packet,MAX_PACKET); ishash(b,a.packet_sha256);return b,parse_packet(b)
def main(args=None):
    p=argparse.ArgumentParser(description=__doc__); subs=p.add_subparsers(required=True,dest="op")
    for op in ['assets','pack','check','receipt','observe','review']:
        s=subs.add_parser(op)
        if op in ('assets','pack'):
            for k in ('manifest','manifest-sha256'):s.add_argument('--'+k,required=True)
            s.add_argument('--file',action='append',default=[],metavar="ID=FILE")
        if op=='pack':
            for k in ['contract','plan','candidate','report','report-sha256','clip']:s.add_argument('--'+k,required=True)
        if op not in ('assets','pack'):
            s.add_argument('--packet',required=True);s.add_argument('--packet-sha256',required=True)
        if op=='receipt':
            s.add_argument('--readback',required=True,help="exact independently read-back text bytes")
            s.add_argument('--attachment',action='append',default=[],help="independently read-back files, in observed order")
        if op in ('observe','review'): s.add_argument('--media',required=True)
        if op=='review':
            for k in ['observation','assessment','assessment-sha256']:s.add_argument('--'+k,required=True)
        if op in ('pack','observe','receipt','review'):s.add_argument('--out',required=True)
    a=p.parse_args(args)
    try:
        if a.op=='assets':
            b=read(a.manifest,MAX_TEXT);ishash(b,a.manifest_sha256);r=validate_stage_manifest(b,input_map(a.file))
        elif a.op=='pack':r=make_packet(a)
        else:
            packet,md=loadpkt(a)
            if a.op=='check':r={"status":"LOCAL_PACKET_MATCHES_PIN_NOT_SENT","packet_sha256":h(packet),"binding":md["binding"],"clip_id":md["clip_id"]}
            elif a.op=='receipt':
                ishash(read(a.readback,MAX_TEXT),md["prompt_sha256"]);refs=md['references']
                need(len(a.attachment)==len(refs),"read-back attachment count differs")
                for path,ref in zip(a.attachment,refs):ishash(read(path,MAX_IMG),ref["sha256"])
                r={"status":"LOCAL_READBACK_BYTES_MATCH","packet_sha256":h(packet),"prompt_sha256":md["prompt_sha256"],
                   "ordered_ref_sha256":[z['sha256'] for z in refs],"platform_receipt":"UNVERIFIED","renderer":"NOT_RUN"};emit(a.out,dump(r))
            else:
                media=read(a.media,MAX_MEDIA)
                if a.op=='observe':r=observation(packet,media)
                else:
                    obs_b=read(a.observation,MAX_TEXT);obs=validate_local_observation(obs_b,media,packet)
                    ab=read(a.assessment,MAX_TEXT);ishash(ab,a.assessment_sha256);a0=loads(ab)
                    keys(a0,{"schema","packet_sha256","media_sha256","observation_sha256","reviewer","verdict","checks"})
                    need(a0['schema']=='local-scoped-assessment/1' and a0['packet_sha256']==h(packet)
                         and a0['media_sha256']==h(media) and a0['observation_sha256']==h(obs_b),"review binding mismatch")
                    st(a0['reviewer']);v=a0['verdict'];need(v in ('revise','accept_scope'),"only scoped verdicts supported")
                    cs=a0['checks'];need(type(cs) is list and 0<len(cs)<=500,"specific checks required")
                    fixes=[]
                    for q in cs:
                        keys(q,{'start_ms','end_ms','outcome','observation','next_action'})
                        s,e=q['start_ms'],q['end_ms'];need(type(s) is int and type(e) is int and 0<=s<e<=obs['metadata']['duration_ms'],"invalid clip-relative check interval")
                        st(q['observation']);need(q['outcome'] in ('met','not_met','unknown'),"bad scoped outcome")
                        if q['outcome']=='met':need(q['next_action'] is None,"unexpected repair on met item")
                        else:st(q['next_action']);fixes.append(q)
                    need((v=='revise')==bool(fixes),"verdict conflicts with actual checks")
                    r={"status":"REVISION_REQUEST_RECORDED" if fixes else "SCOPED_ACCEPTANCE_RECORDED_NOT_GLOBAL",
                       "packet_sha256":h(packet),"media_sha256":h(media),"observation_sha256":h(obs_b),"assessment_sha256":h(ab),
                       "clip_id":obs["clip_id"],"checks":cs,"repair_items":fixes,"reviewer_identity":"NOT_AUTHENTICATED","renderer_origin":"UNVERIFIED","global_video_acceptance":"NOT_ASSESSED"}
                emit(a.out,dump(r))
        print(dump(r).decode(),end="");return 0
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,UnicodeError,OSError,zipfile.BadZipFile,RuntimeError,subprocess.SubprocessError,OverflowError) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e),"global_video_acceptance":"NOT_ASSESSED"},ensure_ascii=False),file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
