"""Original tiny synthetic text fixture, tests plumbing only, no real review/film or third-party files."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL=Path(__file__).resolve().parents[1]/"script-to-video-prompt"
SCRIPTS=SKILL/"scripts"
sys.path.insert(0,str(SCRIPTS))

def enc(x): return (json.dumps(x,ensure_ascii=False,sort_keys=True)+"\n").encode()
def sha(b): return hashlib.sha256(b).hexdigest()

class Workflow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name);self.proj=self.d/"project"
        self.source="蓝色笔记本闭合，放在书架上。\n".encode()
        self.state={"notebook":"closed_on_shelf"}
        quote=self.source.decode().rstrip("\n")
        c={
            "quality_profile":"v14","schema":"script-video-contract/1","source_text":self.source.decode(),
            "source_sha256":sha(self.source),"duration_ms":2000,
            "scenes":[{"id":"library","duration_ms":2000,"initial_state":self.state,"final_state":self.state,"audio_policy":"silent"}],
            "events":[{"id":"still_life","scene":"library","kind":"setting","span":[0,len(quote)],"quote":quote,"required":True}],
            "assets":[],"engine":{"name":"synthetic","max_clip_ms":2000,"limit_source":"local unit test only"},
            "geometry":{"schema":1,"worlds":{"shelf":{"unit":"relative","revision":"R1","basis":"design"}},
                "entities":{"notebook":{"world":"shelf","size":[.4,.3,.03],"basis":"design","anchors":{"center":[0,0,0]},"opaque":True}},
                "constraints":[{"id":"notebook_visible","kind":"visible","world":"shelf","basis":"source","source_event_ids":["still_life"],"required":True,
                          "selector":{"event_id":"still_life","when":"all"},"params":{"entity":"notebook","anchor":"center","occluders":[],"expected":"visible"}}]},
            "temporal":{"obligations":[]},
            "shot_identities":[{"id":"notebook_in_shot","shot_id":"S1","entity_id":"notebook","event_id":"still_life","label_event_id":"still_life","span":[0,5],"label":"蓝色笔记本","track":"visual"}],
            "blocking_scope":{"S1":{"shelf":["notebook"]}},
            "blocking_global_entities":{"same_notebook":{"members":["notebook"],"basis":"design","policy":"fixed","dimensions":[.4,.3,.03]}}}
        position={"pos":[0,0,.015],"yaw_deg":0}
        camera={"pos":[0,-2,1],"target":[0,0,.015],"up":[0,0,1],"fov_y":44,"aspect":16/9}
        self.c=c;self.cb=enc(c)
        p={"schema":"script-video-plan/1","contract_sha256":sha(self.cb),
           "shots":[{"id":"S1","clip_id":"C1","scene":"library","start_ms":0,"end_ms":2000,
             "events":["still_life"],"state_in":self.state,"state_out":self.state,"motion":"static",
             "visual":"闭合的蓝色笔记本在书架上，笔记本朝向画面中心。边缘和纸张纹理清楚；全程不改变位置。",
             "camera":{"framing":"中近景，书架为水平背景","position":"略俯视","looking":"笔记本清晰","movement":"固定机位"},
             "continuity_note":"原位置保持不变。","audio":"","refs":[],"spoken":[],"subtitles":[],
             "review":{"read_before":"一处静物","visible_evidence":"笔记本封面","read_after":"笔记本保持未打开","shot_reason":"停留观察"}}],
           "geometry":{"schema":1,"frames":[{"shot_id":"S1","world":"shelf","revision":"R1","time_ms":t,
                      "poses":{"notebook":position},"camera":camera} for t in (0,2000)]},
           "temporal":{"claims":[]}}
        self.p=p;self.pb=enc(p)
        self.sb=enc({"schema":"production-style/2","global_look":"横屏16:9，低饱和自然实拍感。","scene_looks":{"library":"中性漫射柔光，纸张保留纹理。"},"clip_looks":[]})
        self.policy=enc({"schema":"production-transition-policy/1","contract_sha256":sha(self.cb),"plan_sha256":sha(self.pb),
                         "author":"synthetic fixture author","reviewer":"synthetic fixture second role","transitions":[]})
        criteria=[]
        for dimension,intent,fail in [
              ("story_focus","闭合的笔记本","笔记本没有出现"),("composition","书架横向构图","笔记本完全离框"),
              ("light_color","中性柔光","强色偏"),("texture_style","纸张纹理","纯塑料表面"),
              ("motion_edit","固定两秒","无理由摇晃"),("continuity","单段无跨段承接","错误宣称有前段")]:
            criteria.append({"dimension":dimension,"applicability":"not_applicable" if dimension=="continuity" else "required",
                             "intent":intent,"fail_if":fail,"basis_note":"原版合成测试意图", "reference_ids":[]})
        self.intent=enc({"schema":"aesthetic-intent/1","author":"synthetic fixture author","adopted_by":"synthetic fixture",
                         "adoption_note":"测试声明，不是实际审核或用户授权。","reference_note":"原作静物文本，不提供任何图像。",
                         "references":[],"clips":[{"clip_id":"C1","criteria":criteria}]})
        self.art={
           "brief":enc({"scope":"synthetic smoke","source_sha256":sha(self.source),"contract_sha256":sha(self.cb),"source_policy":"verbatim"}),
           "style":self.sb,
           "assets":enc({"schema":"local-reference-manifest/1","assets":[]}),
           "shots":enc({"shot_ids":["S1"],"duration_ms":2000})}
        for n,b in [("source.txt",self.source),("contract.json",self.cb),("plan.json",self.pb),("policy.json",self.policy),("intent.json",self.intent),*[(k+".json",v) for k,v in self.art.items()]]:
            (self.d/n).write_bytes(b)
    def command(self,script,*args,ok=True):
        r=subprocess.run([sys.executable,"-B",str(SCRIPTS/script),*map(str,args)],capture_output=True,text=True,timeout=100)
        self.assertEqual(r.returncode,0 if ok else 2,r.stdout+r.stderr)
        return json.loads(r.stdout if r.returncode==0 or r.stdout.strip() else r.stderr)
    def prod(self,*args,ok=True):
        return self.command("production.py",*args,ok=ok)
    def submit(self,stage,files=(),ok=True):
        opts=[]
        for key,path in files: opts+=["--input",key+"="+str(self.d/path)]
        return self.prod("submit",self.proj,stage,"--artifact",self.d/(stage+".json"),*opts,ok=ok)
    def export(self,stage,name,path):
        self.prod("export",self.proj,stage,"--name",name,"--out",self.d/path)
        return (self.d/path).read_bytes()

    def test_profile_and_plan_diagnostics(self):
        from checkpoints import evaluate_plan,READY
        full,maps=evaluate_plan(self.cb,self.pb,self.sb,self.policy,sha(self.policy),self.intent)
        self.assertEqual(full["status"],READY,full)
        self.assertEqual(full["media_status"],"NOT_RUN")
        self.assertTrue(any(n.endswith(".png") for n in maps))
        self.assertTrue(any(n.endswith(".svg") for n in maps))
        self.assertEqual(full["planned_map_sha256"],{k:sha(v) for k,v in maps.items()})
        self.assertEqual(full["gates"]["aesthetic_intent"]["report"]["reference_status"],"NOT_CONFIGURED")
        sel,_=evaluate_plan(self.cb,self.pb,self.sb,self.policy,sha(self.policy),self.intent,only=["geometry"])
        self.assertEqual(sel["status"],"DIAGNOSTIC_ONLY_NOT_RELEASE")
        self.assertEqual(set(sel["gates"]),{"geometry"})
        self.assertIn("transition_plan",sel["unrun_gate_ids"])
        minimal=self.command("checkpoints.py","plan","--contract",self.d/"contract.json","--contract-sha256",sha(self.cb),
                "--plan",self.d/"plan.json","--plan-sha256",sha(self.pb),"--only","geometry")
        self.assertEqual(minimal["status"],"DIAGNOSTIC_ONLY_NOT_RELEASE")
        self.assertIsNone(minimal["binding"]["aesthetic_intent_sha256"])
        sr=self.command("checkpoints.py","source","--contract",self.d/"contract.json","--contract-sha256",sha(self.cb),
             "--source",self.d/"source.txt","--source-sha256",sha(self.source))
        self.assertIn("NOT_SEMANTIC_REVIEW",sr["status"])
        alt=self.source+b"changed";(self.d/"wrong.txt").write_bytes(alt)
        self.command("checkpoints.py","source","--contract",self.d/"contract.json","--contract-sha256",sha(self.cb),
             "--source",self.d/"wrong.txt","--source-sha256",sha(alt),ok=False)
        global_only,gmaps=evaluate_plan(self.cb,self.pb,None,None,None,None,only=["global_scale"])
        self.assertEqual(global_only["status"],"DIAGNOSTIC_ONLY_NOT_RELEASE")
        self.assertTrue(any(name.startswith("blocking-global-") for name in gmaps))
        # Wrong plan policy bytes cannot be accepted by a generic plan declaration.
        wrong=json.loads(self.policy);wrong["plan_sha256"]="0"*64;raw=enc(wrong)
        bad,_=evaluate_plan(self.cb,self.pb,self.sb,raw,sha(raw),self.intent)
        self.assertEqual(bad["status"],"BLOCKED")
        self.assertFalse(bad["gates"]["transition_plan"]["ready_for_text"])
        # A legacy invocation cannot release a marked V14 contract.
        self.prod("init",self.proj,"--source",self.d/"source.txt","--mode","autonomous","--profile","v13")
        self.submit("brief",[("contract","contract.json")],ok=False)

    def test_batch_chain_version_mismatch(self):
        from checkpoints import validate_render_chain
        routes={"C1":{"mode":"start"},"C2":{"mode":"carry","from_clip_id":"C1"},
                "C3":{"mode":"carry","from_clip_id":"C2"}}
        pins=lambda name:{k:sha((name+k).encode()) for k in ("packet","media","observation")}
        a,b,c=pins("a"),pins("b"),pins("c")
        full=validate_render_chain(routes,{"C1":a,"C2":b,"C3":c},{"C2":a,"C3":b})
        self.assertEqual(full["status"],"ALL_LOCAL_CHAIN_PINS_MATCH_NOT_VIDEO_ACCEPTANCE")
        self.assertEqual(full["actual_visual_quality"],"NOT_ASSESSED")
        for key in ("packet","media","observation"):
            alternate={**a,key:sha(("different"+key).encode())}
            with self.assertRaisesRegex(ValueError,"predecessor versions disagree"):
                validate_render_chain(routes,{"C1":a,"C2":b,"C3":c},{"C2":alternate,"C3":b})
        partial=validate_render_chain(routes,{"C2":b,"C3":c},{"C2":a,"C3":b})
        self.assertFalse(partial["whole_project_media_pins_consistent"])
        self.assertEqual(partial["edge_source_only_clip_ids"],["C1"])
        self.assertIn("PARTIAL",partial["status"])
        with self.assertRaisesRegex(ValueError,"edge roster"):
            validate_render_chain(routes,{"C1":a,"C2":b,"C3":c},{"C3":b})

    def test_native_stage_chain(self):
        import aesthetic
        self.prod("init",self.proj,"--source",self.d/"source.txt","--mode","autonomous","--profile","v14")
        self.submit("brief",[("contract","contract.json")]);self.submit("style");self.submit("assets")
        self.submit("shots",[("plan","plan.json")],ok=False)
        self.assertEqual(self.prod("status",self.proj)["current"],"shots")
        st=self.submit("shots",[("plan","plan.json"),("transition_policy","policy.json"),("aesthetic_intent","intent.json")])
        ck=json.loads(self.export("shots","checkpoint_report","checkpoint.json"))
        for k,h in ck["planned_map_sha256"].items():
            self.assertEqual(sha(self.export("shots","blocking_map."+k,k)),h)
        # Synthetic test role declarations exercise machine binding, not real semantic reviewer identity.
        sr={"schema":"script-video-source-review/2","source_kind":"original","source_sha256":sha(self.source),
            "original_source_sha256":sha(self.source),"contract_sha256":sha(self.cb),"required_event_ids":["still_life"],
            "required_geometry_ids":["notebook_visible"],"required_temporal_ids":[],"required_identity_ids":["notebook_in_shot"],
            "source_coverage":"reviewed","geometry_coverage":"required","temporal_coverage":"not_applicable","identity_coverage":"required",
            "scope_note":"Synthetic fixture declarations test only pin binding and gate behavior, not real acceptance.","unresolved":[]}
        rb=enc(sr);(self.d/"source-review.json").write_bytes(rb)
        (self.d/"prompts.json").write_bytes(enc({"source_review_sha256":sha(rb)}))
        st=self.submit("prompts",[("source_review","source-review.json")])
        report=json.loads(self.export("prompts","report","preflight.json"));candidate=self.export("prompts","candidate","candidate.md")
        self.assertEqual(report["quality_profile"],"v14")
        self.assertEqual(report["checkpoint_plan_only"],ck)
        self.assertEqual(report["status"],"DRAFT_AWAITING_TEXT_REVIEW")
        text={"schema":"script-video-text-review/1","binding":report["binding"],"status":"accepted",
              "scope_note":"Synthetic fixture checks declaration plumbing only.","unresolved":[],
              "observed_checks":"source_obligations actual_prompt_bytes spatial_and_continuity audio_dialogue_timing no_new_facts engine_and_missing_assets scoped_style_alignment blocking_and_transition_plan aesthetic_text_intent".split()}
        stage={"schema":"production-stage-review/1","reviewer":"synthetic fixture second role","author":"synthetic fixture author","status":"accepted","unresolved":[],
               "stage_pins":{k:v["pin"] for k,v in st["active"].items()},"candidate_sha256":sha(candidate),
               "checks":"style_alignment assets_alignment shot_identity_visibility blocking_alignment transition_alignment aesthetic_alignment".split()}
        ar=ck["gates"]["aesthetic_intent"]["report"]
        checks=[]
        for criterion in ar["clips"][0]["criteria"]:
            na=criterion["applicability"]=="not_applicable"
            checks.append({"clip_id":"C1","dimension":criterion["dimension"],"outcome":"not_applicable" if na else "met",
                           "finding":"Synthetic fixture exact quote only, not actual review.",
                           "evidence":[] if na else ["闭合的蓝色笔记本在书架上"],"next_action":None})
        aesthetic_review={"schema":"aesthetic-text-review/1","author":"synthetic fixture author","reviewer":"synthetic fixture second role",
                          "binding":aesthetic.text_binding(ar,candidate),"status":"accepted","unresolved":[],"checks":checks}
        inputs={"text_review":enc(text),"stage_review":enc(stage),"aesthetic_review":enc(aesthetic_review)}
        for k,b in inputs.items(): (self.d/(k+".json")).write_bytes(b)
        (self.d/"review.json").write_bytes(enc({k+"_sha256":sha(v) for k,v in inputs.items()}))
        self.submit("review",[(k,k+".json") for k in ("text_review","stage_review")],ok=False)
        st=self.submit("review",[(k,k+".json") for k in inputs])
        self.assertEqual(st["text_status"],"TEXT_REVIEWED_NOT_RENDERED")
        self.assertEqual(st["independent_checkpoints"]["actual_visual_quality"],"NOT_ASSESSED")
        self.assertTrue(st["independent_checkpoints"]["aesthetic_text"].endswith("NOT_RENDERED"))
        checked=self.export("review","report","verified.json")
        # Test the actual local V14 packet entrypoint. No rendering/network.
        pack_args=["--contract",self.d/"contract.json","--plan",self.d/"plan.json",
             "--candidate",self.d/"candidate.md","--report",self.d/"verified.json","--report-sha256",sha(checked),
             "--manifest",self.d/"assets.json","--manifest-sha256",sha(self.art["assets"]),"--clip","C1"]
        self.command("asset_handoff.py","pack",*pack_args,"--out",self.d/"legacy.zip",ok=False)
        pack=self.command("asset_handoff_v14.py","pack",*pack_args,"--policy",self.d/"policy.json","--policy-sha256",sha(self.policy),"--out",self.d/"packet.zip")
        self.assertEqual(pack["status"],"LOCAL_V14_PACKET_READY_NOT_SENT")
        self.assertEqual(pack["ordered_members"],[])
        from asset_handoff_v14 import built_packet
        tampered=json.loads(checked);tampered.pop("aesthetic_text_review")
        with self.assertRaisesRegex(ValueError,"aesthetic text review missing"):
            built_packet(enc(tampered),self.cb,self.pb,candidate,self.art["assets"],{},"C1",
                         policy=self.policy,policy_sha256=sha(self.policy))
        st=self.prod("skip",self.proj,"render","--reason","synthetic test has no media")
        self.assertEqual(st["video_status"],"NOT_RUN")
        self.assertEqual(st["next_action"],"finished")

if __name__=="__main__":
    unittest.main()
