#!/usr/bin/env python3
"""Actual last-decoded local video frame, never a guessed shot image or platform receipt."""
import argparse, hashlib, json, math, os, re, selectors, shutil, struct, subprocess, sys, tempfile, time, zlib
from pathlib import Path
from fractions import Fraction
import asset_handoff as ah

MAX_DIM_PIXELS=3840*2160
MAX_FRAMES=3600
MAX_DECODED=8*1024**3
MAX_DURATION_MS=60_000
DECODE_TIMEOUT=100
STATUS="POSITIONING_REFERENCE_READY_NOT_SENT"
def need(ok,msg): ah.need(ok,msg)
def h(b): return ah.h(b)
def same(b,p): ah.ishash(b,p)
def obj(b):
    need(type(b) is bytes and 0<len(b)<=ah.MAX_TEXT,"invalid/missing bounded JSON input")
    v=ah.loads(b);need(type(v) is dict,"expected JSON object");return v
def identifier(text): return ah.ident(text)
def text(s): return ah.st(s)

def route(contract,plan,policy,policy_sha256,next_clip_id):
    """Reviewed, complete adjacency table. Exact pins are externally adopted, not self-authenticating."""
    same(policy,policy_sha256);c,p,t=map(obj,(contract,plan,policy))
    ah.keys(t,{"schema","contract_sha256","plan_sha256","author","reviewer","transitions"})
    need(t["schema"]=="production-transition-policy/1" and t["contract_sha256"]==h(contract)
         and t["plan_sha256"]==h(plan) and p["contract_sha256"]==h(contract),"transition policy bound to another contract or plan")
    need(text(t["author"]).strip().casefold()!=text(t["reviewer"]).strip().casefold(),"transition policy requires separate declared reviewer")
    need(type(p["shots"]) is list and 0<len(p["shots"])<=10000,"missing/oversize editorial shots")
    ev={e["id"]:e["scene"] for e in c["events"]};need(len(ev)==len(c["events"]),"duplicate source event")
    scene={s["id"] for s in c["scenes"]}; clips={}; seen=set();end=0;last=None
    for s in p["shots"]:
        sid, cid, sc=(identifier(s[k]) for k in ("id","clip_id","scene"))
        need(sid not in seen and sc in scene,"wrong or repeated shot"); seen.add(sid)
        need(type(s["start_ms"]) is int and type(s["end_ms"]) is int and s["start_ms"]==end<s["end_ms"],"non-contiguous editorial timeline")
        end=s["end_ms"];need(type(s["events"]) is list and s["events"] and all(ev.get(x)==sc for x in s["events"]),"shot not anchored to source scene")
        if cid!=last:need(cid not in clips,"non-contiguous clip grouping");clips[cid]=[];last=cid
        need(not clips[cid] or clips[cid][-1]["scene"]==sc,"mixed-scene generation clip")
        clips[cid].append(s)
    ids=list(clips);identifier(next_clip_id);need(next_clip_id in clips,"unknown next clip")
    rows=t["transitions"];need(type(rows) is list and len(rows)==len(ids)-1,"every adjacency must have exactly one reviewed transition")
    routes={}
    for row,old,new in zip(rows,ids,ids[1:]):
        ah.keys(row,{"from_clip_id","to_clip_id","mode","reason","source_event_ids"})
        need(row["from_clip_id"]==old and row["to_clip_id"]==new,"transition must be exact adjacent pair in order")
        a,b=clips[old][-1],clips[new][0]; mode=row["mode"]
        need(mode in ("carry","hard_cut"),"transition cannot substitute a plan screenshot or unknown mode"); text(row["reason"])
        es=row["source_event_ids"];need(type(es) is list and es and len(es)==len(set(es)) and
             all(x in set(a["events"])|set(b["events"]) for x in es) and bool(set(es)&set(b["events"])),
             "transition needs literal source-event IDs at its next shot boundary")
        same_scene=a["scene"]==b["scene"]
        need(same_scene or mode=="hard_cut","do not pass old-scene image into a different scene")
        routes[new]={**row,"from_shot_id":a["id"],"to_shot_id":b["id"],"from_scene":a["scene"],"to_scene":b["scene"],
                     "same_scene":same_scene,"previous_duration_ms":a["end_ms"]-clips[old][0]["start_ms"],"to_start_ms":b["start_ms"]}
    if next_clip_id==ids[0]:
        return dict(mode="start",from_clip_id=None,to_clip_id=next_clip_id,from_shot_id=None,to_shot_id=clips[next_clip_id][0]["id"],
                    policy_sha256=h(policy),status="FIRST_CLIP_NO_PREDECESSOR")
    r=routes[next_clip_id];return {**r,"policy_sha256":h(policy),"status":"ACTUAL_PRIOR_LAST_FRAME_REQUIRED" if r["mode"]=="carry" else "REVIEWED_CUT_NO_CARRIED_FRAME"}

def _source_durations(p,route):
    need(0<route["previous_duration_ms"]<=MAX_DURATION_MS,"previous clip outside supported local decode duration")
def _tools():
    x={p:shutil.which(p) for p in ("ffmpeg","ffprobe")}
    need(all(x.values()),"ffmpeg and ffprobe required; actual endpoint unavailable")
    return x
def _probe(path,media,tools,d):
    fmt="mov" if media[4:8]==b"ftyp" else "matroska" if media[:4]==b'\x1a\x45\xdf\xa3' else None
    need(fmt is not None,"only standalone ISO-BMFF or Matroska local video supported")
    fm=["-protocol_whitelist","file","-f",fmt]
    if fmt=="mov":fm+=["-enable_drefs","0","-use_absolute_path","0"]
    e="stream=index,codec_type,codec_name,width,height,sample_aspect_ratio,time_base:stream_disposition=attached_pic:stream_tags=rotate:stream_side_data=rotation:format=duration,start_time"
    q=subprocess.run([tools["ffprobe"],"-v","error",*fm,"-show_entries",e,"-of","json",str(path)],cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
    need(q.returncode==0 and 0<len(q.stdout)<=ah.M,"could not safely probe standalone video")
    j=ah.loads(q.stdout); dur=float(j["format"]["duration"]);need(math.isfinite(dur) and 0<dur<=MAX_DURATION_MS/1000,"unsupported duration")
    rows=[s for s in j["streams"] if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic",0)]
    need(len(rows)==1,"exactly one actual video stream is required (no ambiguity or posters)")
    s=rows[0];w,ht,idx=s["width"],s["height"],s["index"]
    need(type(w) is int and type(ht) is int and type(idx) is int and 0<w*ht<=MAX_DIM_PIXELS and w>0 and ht>0,"unsupported resolution")
    need(s.get("sample_aspect_ratio","1:1") in ("1:1","N/A","0:1"),"non-square-pixel video needs separately reviewed normalization")
    need(float(s.get("tags",{}).get("rotate",0))==0 and all(float(x.get("rotation",0))==0 for x in s.get("side_data_list",[])),"rotated display needs separately reviewed normalization")
    return fm,w,ht,idx,s["codec_name"],round(dur*1000),Fraction(s["time_base"]),Fraction(j["format"]["start_time"]),Fraction(j["format"]["duration"])
def _bounded_capture(cmd, cwd, deadline, limit=4*1024**2):
    p=subprocess.Popen(cmd,cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    out=bytearray()
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ)
            while True:
                left=deadline-time.monotonic();need(left>0 and bool(sel.select(timeout=left)),"frame timestamp probe timeout")
                b=os.read(p.stdout.fileno(),65536)
                if not b:break
                out.extend(b);need(len(out)<=limit,"frame timestamp output cap exceeded")
        need(p.wait(timeout=max(.1,deadline-time.monotonic()))==0,"frame timestamp probe failed")
    finally:
        if p.poll() is None:p.kill();p.wait()
        if p.stdout is not None:p.stdout.close()
    return bytes(out)

def _frame_endpoint(src,d,tools,fm,idx,w,ht,timebase,format_start,format_duration):
    # Inspect full decoded frame presentation order, not container/audio duration alone.
    q=[tools["ffprobe"],"-v","error","-max_alloc",str(128*1024**2),"-max_pixels",str(MAX_DIM_PIXELS),"-err_detect","explode",
       "-threads","1",*fm,"-select_streams",str(idx),"-show_frames","-show_entries","frame=media_type,pts,best_effort_timestamp,duration,pkt_duration,width,height","-of","json",str(src)]
    j=ah.loads(_bounded_capture(q,d,time.monotonic()+DECODE_TIMEOUT)); rows=j.get("frames")
    need(type(rows) is list and 2<=len(rows)<=MAX_FRAMES,"no bounded multi-frame presentation timestamp evidence")
    need(timebase>0,"invalid video stream time base"); first=None;prev=None;end=None;last_duration=None
    for f in rows:
        need(f.get("media_type")=="video" and f.get("width")==w and f.get("height")==ht,"dynamic resolution/unknown decoded frame type")
        t=f.get("pts"); b=f.get("best_effort_timestamp"); dur=f.get("duration",f.get("pkt_duration"))
        need(type(t) is int and b==t and type(dur) is int and dur>0,"missing/ambiguous decoded frame PTS or duration")
        need(prev is None or t>prev,"nonmonotonic/duplicate video presentation times")
        if first is None:first=t
        prev=t;last_duration=dur;end=t+dur
    tol=Fraction(1,1000); start=first*timebase; finish=end*timebase; span=finish-start
    need(abs(start-format_start)<=tol,"video starts after/before editorial container start")
    need(abs(span-format_duration)<=tol,"last displayed video endpoint differs from clip duration (audio tail/truncated video)")
    return dict(decoded_video_frames=len(rows),video_time_base=str(timebase),first_presented_pts=first,last_presented_pts=prev,
                last_presented_duration_ticks=last_duration,video_presented_end_pts=end,video_span_seconds_exact=str(span),
                video_span_ms_rounded=round(span*1000),endpoint_tolerance_ms=1)

def _png(rgb,w,ht):
    def ck(tag,data):return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    z=zlib.compressobj(6);blocks=[]
    for i in range(ht):
        b=z.compress(b'\0'+rgb[i*w*3:(i+1)*w*3])
        if b: blocks.append(b)
    blocks.append(z.flush());out=b'\x89PNG\r\n\x1a\n'+ck(b"IHDR",struct.pack(">IIBBBBB",w,ht,8,2,0,0,0))+ck(b"IDAT",b''.join(blocks))+ck(b"IEND",b"")
    ah.media_header(out,"image/png");return out

def decode_last(media):
    """Whole EOF decode, one stream, passthrough frame order, no end seek or frame guess."""
    need(type(media) is bytes and 12<=len(media)<=ah.MAX_MEDIA,"actual bounded media bytes required")
    tools=_tools()
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/"local_input";src.write_bytes(media)
        fm,w,ht,idx,codec,duration,tb,fs,fd=_probe(src,media,tools,d)
        endpoint=_frame_endpoint(src,d,tools,fm,idx,w,ht,tb,fs,fd)
        size=w*ht*3; deadline=time.monotonic()+DECODE_TIMEOUT; n=0; total=0; buf=bytearray();final=None
        cmd=[tools["ffmpeg"],"-hide_banner","-loglevel","error","-nostdin","-xerror","-max_alloc",str(128*1024**2),
             "-max_pixels",str(MAX_DIM_PIXELS),"-err_detect","explode","-threads","1","-filter_threads","1",
             *fm,"-noautorotate","-i",str(src),"-map",f"0:{idx}","-an","-sn","-dn",
             "-vf",f"scale={w}:{ht}:flags=neighbor,format=rgb24","-fps_mode","passthrough","-c:v","rawvideo","-threads","1","-f","rawvideo","pipe:1"]
        proc=subprocess.Popen(cmd,cwd=d,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                while True:
                    left=deadline-time.monotonic();need(left>0,"decode deadline exceeded")
                    need(bool(sel.select(timeout=left)),"decode timed out")
                    b=os.read(proc.stdout.fileno(),65536)
                    if not b:break
                    total+=len(b);need(total<=MAX_DECODED,"decoded-byte budget exceeded")
                    buf.extend(b)
                    while len(buf)>=size:
                        final=bytes(buf[:size]);del buf[:size];n+=1
                        need(n<=MAX_FRAMES,"decoded-frame budget exceeded")
                # In unusual low-res files one read can contain many whole frames;
                # drain *all* complete buffered frames, including last.
                while len(buf)>=size:
                    final=bytes(buf[:size]);del buf[:size];n+=1
                    need(n<=MAX_FRAMES,"decoded-frame budget exceeded")
            need(proc.wait(timeout=max(0.1,deadline-time.monotonic()))==0,"full decoded-video stream did not terminate successfully")
            need(not buf and final is not None and n>=2 and total==n*size and n==endpoint["decoded_video_frames"],"not a full multi-frame video decode")
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            if proc.stdout is not None:proc.stdout.close()
        png=_png(final,w,ht)
    return png,dict(width=w,height=ht,source_video_stream_index=idx,codec=codec,container_duration_ms=duration,
                    decoded_frame_count=n,last_decoded_frame_index=n-1,rgb24_sha256=h(final),
                    method="FFMPEG_FULL_EOF_PASSTHROUGH_RGB24_NO_SEEK",encoded_png="RGB24_NONANIMATED_LOSSLESS",presentation_timestamps=endpoint)

def _validate_prior_review(assessment,assessment_sha256,observation,video,packet,obs):
    same(assessment,assessment_sha256);a=obj(assessment)
    ah.keys(a,{"schema","packet_sha256","media_sha256","observation_sha256","reviewer","verdict","checks"})
    need(a["schema"]=="local-scoped-assessment/1" and a["packet_sha256"]==h(packet)
         and a["media_sha256"]==h(video) and a["observation_sha256"]==h(observation),"prior scoped acceptance does not bind actual video/packet/observation")
    text(a["reviewer"]);need(a["verdict"]=="accept_scope","previous actual clip not accepted")
    checks=a["checks"];need(type(checks) is list and 0<len(checks)<=500,"prior clip assessment missing checks")
    dur=obs["metadata"]["duration_ms"];touches_end=False
    for q in checks:
        ah.keys(q,{"start_ms","end_ms","outcome","observation","next_action"});s,e=q["start_ms"],q["end_ms"]
        need(type(s) is int and type(e) is int and 0<=s<e<=dur and q["outcome"]=="met" and q["next_action"] is None,
             "prior review has failed/unknown/out-of-range scope")
        text(q["observation"]);touches_end|=e==dur
    need(touches_end,"prior review must include last interval; separate independent frame review still needed")
    return a

def extract_reference(*,contract,plan,policy,policy_sha256,next_clip_id,
                      prior_packet,prior_packet_sha256,prior_media,prior_media_sha256,prior_observation,
                      prior_assessment,prior_assessment_sha256,next_packet,next_packet_sha256,
                      verified_report,verified_report_sha256,candidate,manifest,manifest_sha256,files):
    """Pure bytes in/out except bounded local FFmpeg and temp file; no external action."""
    r=route(contract,plan,policy,policy_sha256,next_clip_id)
    need(r["mode"]=="carry","no actual old-scene/first clip positioning image required for this transition")
    _source_durations(plan,r)
    same(prior_packet,prior_packet_sha256);same(next_packet,next_packet_sha256);same(prior_media,prior_media_sha256)
    same(verified_report,verified_report_sha256);same(manifest,manifest_sha256)
    need(obj(contract).get("quality_profile")=="v14" and obj(verified_report).get("quality_profile")=="v14" and obj(verified_report).get("binding",{}).get("transition_policy_sha256")==h(policy),"strict reviewed V14 production input/policy required")
    from asset_handoff_v14 import validate_prior_base, validate_local_observation, require_strict_review_report
    require_strict_review_report(obj(verified_report),contract,policy,files)
    p=validate_prior_base(prior_packet,verified_report,contract,plan,candidate,manifest,files,policy=policy,policy_sha256=policy_sha256)
    n=ah.validate_packet_against_inputs(next_packet,verified_report,contract,plan,candidate,manifest,files,allow_v14=True)
    need(p["clip_id"]==r["from_clip_id"] and n["clip_id"]==r["to_clip_id"] and p["shot_ids"][-1]==r["from_shot_id"]
         and n["shot_ids"][0]==r["to_shot_id"],"packet not for exact adjacent from/to shot")
    obs=validate_local_observation(prior_observation,prior_media,prior_packet)
    a=_validate_prior_review(prior_assessment,prior_assessment_sha256,prior_observation,prior_media,prior_packet,obs)
    owner=obj(policy)["author"];need(a["reviewer"].strip().casefold()!=owner.strip().casefold(),"prior media assessment must be independently declared")
    # Frozen clip boundary cannot be silently shifted by a truncated/mismatched local return.
    need(abs(obs["metadata"]["duration_ms"]-r["previous_duration_ms"])<=1,"prior clip duration differs from approved timeline (rounding tolerance 1 ms)")
    png,d=decode_last(prior_media)
    need(d["container_duration_ms"]==obs["metadata"]["duration_ms"] and abs(Fraction(d["presentation_timestamps"]["video_span_seconds_exact"])*1000-r["previous_duration_ms"])<=1,"decoded presented video endpoint differs from actual approved clip")
    rec=dict(schema="actual-last-frame-receipt/1",status="EXTRACTED_LAST_FRAME_AWAITING_INDEPENDENT_ALIGNMENT_REVIEW",
             contract_sha256=h(contract),plan_sha256=h(plan),policy_sha256=h(policy),verify_report_sha256=h(verified_report),manifest_sha256=h(manifest),
             from_clip_id=r["from_clip_id"],from_shot_id=r["from_shot_id"],to_clip_id=r["to_clip_id"],to_shot_id=r["to_shot_id"],
             prior_packet_sha256=h(prior_packet),prior_media_sha256=h(prior_media),prior_observation_sha256=h(prior_observation),
             prior_assessment_sha256=h(prior_assessment),next_packet_sha256=h(next_packet),frame_sha256=h(png),decode=d,
             renderer_origin="UNVERIFIED",platform_receipt="NOT_SENT",actual_alignment="NOT_ASSESSED")
    return png,ah.dump(rec)

FRAME_CHECKS={"actual_last_frame_viewed","previous_accepted_endpoint","next_entry_alignment","no_premature_reveal","reference_scope_appropriate"}
def validate_reference(*,frame,receipt,receipt_sha256,frame_review,frame_review_sha256,**inputs):
    """Consumer gate. Never accepts just a self-signed receipt. Recreates exact bytes from source."""
    same(receipt,receipt_sha256);same(frame_review,frame_review_sha256)
    png,actual=extract_reference(**inputs)
    need(frame==png and receipt==actual,"frame/receipt differs from exact decoded last-frame and current frozen source/target")
    rec=obj(receipt);fr=obj(frame_review);ah.keys(fr,{"schema","receipt_sha256","frame_sha256","prior_media_sha256","next_packet_sha256",
                "from_clip_id","to_clip_id","author","reviewer","verdict","checks","unresolved","scope_note"})
    a=obj(inputs["policy"])
    need(fr["schema"]=="actual-last-frame-alignment-review/1" and fr["receipt_sha256"]==h(actual) and fr["frame_sha256"]==h(png)
         and fr["prior_media_sha256"]==rec["prior_media_sha256"] and fr["next_packet_sha256"]==rec["next_packet_sha256"]
         and fr["from_clip_id"]==rec["from_clip_id"] and fr["to_clip_id"]==rec["to_clip_id"],"review bound to another video/frame/target")
    need(text(fr["author"]).strip().casefold()==a["author"].strip().casefold() and
         text(fr["reviewer"]).strip().casefold()!=fr["author"].strip().casefold(),"independent alignment review required")
    need(fr["verdict"]=="accepted" and fr["unresolved"]==[] and type(fr["checks"]) is list and
         len(fr["checks"])==len(FRAME_CHECKS) and set(fr["checks"])==FRAME_CHECKS,"frame alignment/reveal/identity review not accepted")
    text(fr["scope_note"])
    return dict(status=STATUS,reference_png=png,reference_sha256=h(png),receipt_sha256=h(actual),frame_review_sha256=h(frame_review),
                from_clip_id=rec["from_clip_id"],from_shot_id=rec["from_shot_id"],to_clip_id=rec["to_clip_id"],to_shot_id=rec["to_shot_id"],
                prior_packet_sha256=rec["prior_packet_sha256"],prior_media_sha256=rec["prior_media_sha256"],next_packet_sha256=rec["next_packet_sha256"],
                slot="EXACT_PREVIOUS_LAST_FRAME_POSITIONING_IMAGE",reviewer_identity="NOT_AUTHENTICATED",
                renderer_origin="UNVERIFIED",platform_receipt="NOT_SENT",video_quality="NOT_ASSESSED")

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);subs=p.add_subparsers(required=True,dest="op")
    for op in ("route","extract","verify"):
        q=subs.add_parser(op)
        for k in ("contract","plan","policy","policy-sha256","next"):q.add_argument("--"+k,required=True)
        if op!="route":
            for k in ("prior-packet","prior-packet-sha256","prior-media","prior-media-sha256","prior-observation","prior-assessment",
                      "prior-assessment-sha256","next-packet","next-packet-sha256","verified-report","verified-report-sha256","candidate","manifest","manifest-sha256"):
                q.add_argument("--"+k,required=True)
            q.add_argument("--file",action="append",default=[],metavar="ID=PATH")
            for k in (("out-frame","out-receipt") if op=="extract" else ("frame","receipt","receipt-sha256","frame-review","frame-review-sha256")):q.add_argument("--"+k,required=True)
    a=p.parse_args(argv)
    try:
        t={k:ah.read(getattr(a,k),ah.MAX_TEXT) for k in ("contract","plan","policy")}; t.update(policy_sha256=a.policy_sha256,next_clip_id=a.next)
        if a.op=="route":r=route(**t)
        else:
            for k in ("prior_packet","prior_media","prior_observation","prior_assessment","next_packet","verified_report","candidate","manifest"):
                t[k]=ah.read(getattr(a,k),ah.MAX_MEDIA if k=="prior_media" else ah.MAX_PACKET if k.endswith("packet") else ah.MAX_TEXT)
            for k in ("prior_packet","prior_media","prior_assessment","next_packet","verified_report","manifest"):t[k+"_sha256"]=getattr(a,k+"_sha256")
            t["files"]=ah.input_map(a.file)
            if a.op=="extract":
                png,receipt=extract_reference(**t)
                need(Path(a.out_frame)!=Path(a.out_receipt) and not Path(a.out_frame).exists() and not Path(a.out_receipt).exists(),"output files must be distinct and new")
                ah.emit(a.out_frame,png);ah.emit(a.out_receipt,receipt);r=obj(receipt)
            else:
                for k in ("frame","receipt","frame_review"):t[k]=ah.read(getattr(a,k),ah.MAX_IMG if k=="frame" else ah.MAX_TEXT)
                t.update(receipt_sha256=a.receipt_sha256,frame_review_sha256=a.frame_review_sha256)
                r=validate_reference(**t);r.pop("reference_png")
        print(ah.dump(r).decode(),end="");return 0
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OSError,UnicodeError,RuntimeError,subprocess.SubprocessError,OverflowError) as e:
        print(json.dumps(dict(status="BLOCKED",reason=str(e),renderer_origin="UNVERIFIED",platform_receipt="NOT_SENT"),ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
