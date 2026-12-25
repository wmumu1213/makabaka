"""Movie prompt candidate renderer, not a verifier of unrestricted natural language.
The external entry point pins original source, validated plan, independent review and the
actual delivery bytes. A copy of this function or its result alone grants no release.
"""
import hashlib, math, re, unicodedata
from collections import defaultdict
from identity import IdentityContext

def digest_payload(raw):
    if not isinstance(raw, bytes): raise ValueError("payload must be exact UTF-8 bytes")
    raw.decode("utf-8",errors="strict")
    return hashlib.sha256(raw).hexdigest()

def verify_payload_bytes(raw, approved_sha256):
    if type(approved_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", approved_sha256):
        raise ValueError("invalid external payload pin")
    if digest_payload(raw)!=approved_sha256: raise ValueError("actual payload differs from reviewed bytes")
    return True

def _num(x):
    if type(x) not in (int,float) or not math.isfinite(x): raise ValueError("non-finite geometry parameter")
    return str(x) if type(x) is int else repr(x)

def _time(ms):
    if type(ms) is not int or ms<0: raise ValueError("invalid time")
    return f"{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}"

def _prose(s, *, in_generation=False):
    if type(s) is not str: raise ValueError("invalid text")
    if any((unicodedata.category(c) in ('Cc','Cf','Zl','Zp') and c not in '\n\t') for c in s):
        raise ValueError("hidden control in candidate text")
    if in_generation and ('@' in s or '＠' in s):
        raise ValueError("text-only visual candidate cannot declare @media handles")
    return s

def _block(s, lang='text'):
    s=_prose(s)
    fence='`'*max(3, max((len(t)+1 for t in re.findall(r'`+',s)),default=0))
    return fence+lang+'\n'+s+'\n'+fence+'\n'

# Only exact, closed, reviewed noun aliases; never use an arbitrary label as an instruction.
# Unknown IDs receive opaque ordinal names. Codes do not imply measured physical dimensions.
_TERMS={'gate':'道闸杆','kiosk':'值班岗亭','charger3':'三号桩','charger4':'四号桩',
'black_car':'黑色轿车','white_car':'白色轿车','green_car':'绿色跑车','lane':'道闸主通道',
'bay':'内侧边位','sensor':'识别摄像头','plate':'黑车车牌','card':'折平纸壳','led':'岗亭灯牌',
'person':'人物','fan':'旧蒲扇','plug':'充电枪','road':'空马路','contract_paper':'纸质合同',
'door':'门','table':'桌子','chair':'椅子','tree':'树','vehicle':'车辆','cup':'杯子','box':'箱子',
'mirror':'镜子','wall':'墙','window':'窗户','hand':'手','bicycle':'自行车','animal':'动物','stone':'石块',
'phone':'手机','screen':'显示屏','bag':'包','key':'钥匙','character':'角色','machine':'机器','boat':'船'}
_SIZED={'x':'X向尺寸','y':'Y向尺寸','z':'Z向尺寸'}
_PRED={'lt':'小于','gt':'大于'}
def _ori(ids, bindings=None):
    """Explicit vocabulary selection: an arbitrary ID never implies an entity type."""
    keys=sorted(ids); terms={} if bindings is None else bindings
    if type(terms) is not dict or any(k not in keys or type(v) is not str or v not in _TERMS for k,v in terms.items()):
        raise ValueError("render_terms: select registered entities/subjects and exact controlled noun tokens")
    counts=defaultdict(int)
    for value in terms.values():counts[value]+=1
    seen=defaultdict(int);names={}
    for i,key in enumerate(keys,1):
        if key not in terms:names[key]=f'物件{i:02d}';continue
        token=terms[key];seen[token]+=1
        names[key]=_TERMS[token]+(f'{seen[token]:02d}' if counts[token]>1 else '')
    return names

def _aliases(c):
    keys=set((c.get('geometry') or {}).get('entities',{})); actors=set()
    for q in (c.get('temporal') or {}).get('obligations',[]):
        for k in ('object_id','subject_id','actor_id','target_id'):
            if k in q:keys.add(q[k])
        if q.get('kind')=='action' and 'actor_id' in q:actors.add(q['actor_id'])
    result=_ori(keys,c.get('render_terms',{}))
    for a in actors:
        if a not in c.get('render_terms',{}):result[a]=result[a].replace('物件','执行者',1)
    return result

def _name(n,key):
    if key=='$camera':return '摄影机'
    if key not in n: raise ValueError('missing registered geometry entity')
    return n[key]

def _axis(x):
    if x not in _SIZED: raise ValueError("invalid spatial axis")
    return x.upper()

def _geo_text(k,n,unit):
    a=k['params']; kind=k['kind']; name=lambda key:_name(n,a[key])
    u={'m':'米','relative':'场地相对单位'}.get(unit)
    if u is None: raise ValueError("invalid world unit")
    # These are directives for the bounded plan, not statements about unobserved pixels.
    when={'start':'开始时，','end':'收尾时，','all':'在已规划关键帧，','segment':'在本段已规划路径，',None:''}.get(k.get('selector',{}).get('when'),'')
    if kind in ('world_order','screen_order'):
        axis=_axis(a['axis']); rel=_PRED[a['relation']]
        if kind=='world_order':
            s=f"保持场地坐标关系：{name('a')}的登记点{axis}坐标{rel}{name('b')}的登记点，不把场地坐标当作画面左右。"
        else:
            direction={'X':{'lt':'左侧','gt':'右侧'},'Y':{'lt':'下方','gt':'上方'}}[axis][a['relation']]
            s=f"保持构图：{name('a')}的登记点位于{name('b')}登记点的画面{direction}。"
        if a.get('margin',0):
            s+=f"两点沿该轴至少间隔{_num(a['margin'])}"+("个归一化画面单位。" if kind=='screen_order' else u+"。")
    elif kind=='facing':
        s=f"{name('entity')}的水平正向朝向{name('target')}，平面偏差不超过{_num(a['max_angle_deg'])}度。"
    elif kind=='size_ratio':
        s=f"保持本版计划比例：{name('a')}的{_SIZED[a['axis_a']]}是{name('b')}的{_SIZED[a['axis_b']]}的{_num(a['min'])}至{_num(a['max'])}倍；这不是画面占幅。"
    elif kind=='size_bounds':
        s=f"本版计划中，{name('entity')}的{_SIZED[a['axis']]}在{_num(a['min'])}至{_num(a['max'])}{u}范围内。"
    elif kind=='visible':
        occ='、'.join(_name(n,x) for x in a['occluders'])
        if a.get('expected','visible')=='occluded':
            s=f"从摄影机看，{name('entity')}的指定观察点须被登记遮挡体遮住；仅约束这个点。"
        else:s=f"从摄影机看，{name('entity')}的指定观察点须在视域内"+(f"，不得被{occ}挡住。" if occ else "。")
    elif kind=='contact':
        s=f"{name('a')}与{name('b')}在指定接触点贴合，点距不超过{_num(a['tolerance'])}{u}。"
    elif kind=='path_clear':
        obs='、'.join(_name(n,x) for x in a['obstacles'])
        s=f"{name('entity')}的包围体沿规划路径不与{obs}相交。" if obs else f"按规划路径移动{name('entity')}。"
    elif kind=='pose_continuity':
        s=f"切镜时保持{name('entity')}的位置和朝向接续，位置偏差不超过{_num(a['position_tolerance'])}{u}、角度偏差不超过{_num(a['yaw_tolerance_deg'])}度。"
    else: raise ValueError("no verified renderer for geometry kind")
    return when+s

# V1.3 copy profile. This is a translation of selected, already validated plan
# evidence into directives for an intended image; never an inference of pixels.
def _seconds(ms):
    s,rest=divmod(ms,1000)
    return str(s)+(f".{rest:03d}".rstrip('0') if rest else '')+"秒"

def _clip_ticks(ticks,offset):
    return "段内"+"、".join(_seconds(t-offset) for t in sorted(ticks))+"时，"

def _event_bounds(shot,eid):
    if eid not in shot['events']:return None
    windows=[x for x in shot.get('event_windows',[]) if x['event_id']==eid]
    spoken=[x for x in shot.get('spoken',[]) if x['event_id']==eid]
    if any('start_ms' not in x or 'end_ms' not in x for x in spoken):return None
    windows+=spoken
    if windows:
        return min(x['start_ms'] for x in windows),max(x['end_ms'] for x in windows)
    return (shot['start_ms'],shot['end_ms']) if shot['events']==[eid] else None

def _selected_ticks(k,shot,ticks):
    sel=k.get('selector')
    if sel is None:return None  # unscoped physical dimension, not a timing obligation
    if sel.get('shot_id') is not None:
        if sel['shot_id']!=shot['id']:return set()
        a,b=shot['start_ms'],shot['end_ms']
    else:
        win=_event_bounds(shot,sel['event_id'])
        if win is None:return set()
        a,b=win
    return {a} if sel['when']=='start' else {b} if sel['when']=='end' else {t for t in ticks if a<=t<=b}

_V13_NUM=r'(?:[0-9]{1,8}(?:\.[0-9]{1,6})?|[一二两三四五六七八九十零〇]+(?:点[一二两三四五六七八九零〇]+)?)'
_V13_DIM=r'(?:宽度|高度|深度|厚度|长度|宽|高|深|厚|长)'
# Frozen geometry uses +Y as the default local forward and +Z up;
# only width across local X and height along Z are unambiguous in
# this narrow phrase translator. Length/depth/thickness can denote
# different physical dimensions (e.g. depth of a cup vs a cabinet).
_V13_DIM_AXIS={'宽度':'x','宽':'x','高度':'z','高':'z'}
_V13_EXACT_MOD=r'(?:恰好|正好|刚好)?'
def _source_number(s):
    if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',s):return float(s)
    digits=dict(zip('零一二三四五六七八九',range(10)));digits.update({'〇':0,'两':2})
    whole,_,frac=s.partition('点')
    if '十' in whole:
        cells=whole.split('十')
        if len(cells)!=2 or any(len(x)>1 for x in cells):return None
        v=(digits.get(cells[0],1) if cells[0] else 1)*10+(digits.get(cells[1],0) if cells[1] else 0)
        if any(x and x not in digits for x in cells):return None
    elif len(whole)==1 and whole in digits:v=digits[whole]
    else:return None
    if frac:
        if not all(x in digits for x in frac):return None
        v+=float('0.'+''.join(str(digits[x]) for x in frac))
    return v

def _source_clauses(c,k,shot,ticks):
    # Full bounded visible/action clauses, not arbitrary source substrings:
    # never promote dialogue, captions, questions, or later source reveals.
    ids=set(k.get('source_event_ids',[]))&set(shot['events'])
    if k.get('basis')!='source':return []
    out=[]
    for e in c['events']:
        if e['id'] not in ids or e['kind'] not in {'setting','action','reveal','hold'}:continue
        bounds=_event_bounds(shot,e['id'])
        if bounds is None or bounds[0]>min(ticks):continue
        for m in re.finditer(r'([^，。；！？,;!?\n]+)([，。；！？,;!?\n]|$)',e['quote']):
            if m.group(2) not in {'？','?','！','!'} and m.group(1).strip():
                out.append(m.group(1).strip())
    return out

def _source_ratio_literal(c,k,shot,ns,unit,ticks):
    p=k['params'];t=k['kind'];a=re.escape(ns[p['a']] if t=='size_ratio' else ns[p['entity']])
    if t=='size_ratio':
        b=re.escape(ns[p['b']])
        pattern=rf'{a}的?({_V13_DIM}){_V13_EXACT_MOD}(?:是|为|等于){b}的?({_V13_DIM})?的?({_V13_NUM})倍'
    elif t=='size_bounds' and unit=='m':
        pattern=rf'{a}的?({_V13_DIM}){_V13_EXACT_MOD}(?:是|为|等于)({_V13_NUM})米'
    else:return None
    matches=[]
    for clause in _source_clauses(c,k,shot,ticks):
        m=re.fullmatch(pattern,clause)
        if not m:continue
        v=_source_number(m.group(3) if t=='size_ratio' else m.group(2))
        if v is None:continue
        axis_a=_V13_DIM_AXIS.get(m.group(1))
        axis_b=_V13_DIM_AXIS.get(m.group(2) or m.group(1)) if t=='size_ratio' else None
        if axis_a is None or (t=='size_ratio' and axis_b is None):
            continue  # the source phrase does not resolve the meaning of both axes
        if t=='size_ratio':
            if axis_a!=p['axis_a'] or axis_b!=p['axis_b']:
                raise ValueError('source dimension wording contradicts the frozen local dimension axes: '+k['id'])
        elif axis_a!=p['axis']:
            raise ValueError('source dimension wording contradicts the frozen local dimension axis: '+k['id'])
        if not p['min']-1e-9<=v<=p['max']+1e-9:
            raise ValueError('source dimension wording contradicts the frozen numeric interval: '+k['id'])
        matches.append(clause)
    return matches[0] if len(set(matches))==1 else None

def _source_pair_literal(c,k,shot,ns,ticks):
    p=k['params'];t=k['kind']
    if t=='facing':
        a,b=re.escape(ns[p['entity']]),re.escape(_name(ns,p['target']))
        pattern=rf'{a}(?:的正面)?(?:朝向|面对|面向|对准|指向){b}'
    else:
        a,b=re.escape(ns[p['a']]),re.escape(ns[p['b']])
        if t=='contact':
            pattern=rf'(?:{a}(?:与|和){b}(?:相接|相贴|接触)|{a}(?:接触|贴着|碰到|抵着){b})'
        elif t=='world_order':
            # Preserve explicit spatial language; never derive screen left/right
            # from the X coordinate. No third noun or arbitrary tail admitted.
            pattern=rf'{a}(?:在|位于){b}(?:的)?(?:左侧|右侧|左边|右边|上方|下方|前方|后方)'
        else:return None
    clauses=[x for x in _source_clauses(c,k,shot,ticks) if re.fullmatch(pattern,x)]
    return clauses[0] if len(set(clauses))==1 else None

def _geom_lines_v13(c,p,g,ns,identity):
    result=defaultdict(list);ledger=[];geo=c.get('geometry') or {}
    if not geo:return result,ledger
    if identity is None or not identity.active:
        raise ValueError('v13 visual geometry requires strict shot identities')
    byid={k['id']:k for k in geo.get('constraints',[])}
    shot_map={s['id']:s for s in p['shots']};offsets={};frame_times=defaultdict(set)
    for s in p['shots']:offsets.setdefault(s['clip_id'],s['start_ms'])
    for f in (p.get('geometry') or {}).get('frames',[]):frame_times[(f['shot_id'],f['world'])].add(f['time_ms'])
    # No name is implied by having a geometric entity or spelling of an anchor.
    # Co-visibility is keyed by world, shot, time AND the specific declared
    # anchor. Distinct named anchors at the same local pose can be equivalent.
    def at_origin(eid,anchor):
        return anchor is None or geo['entities'][eid].get('anchors',{}).get(anchor)==[0,0,0]
    def equivalent(eid,x,y):
        return x==y or (at_origin(eid,x) and at_origin(eid,y))
    checks=g.get('checks') or []
    roster=defaultdict(lambda:defaultdict(lambda:defaultdict(set)))
    obscured=defaultdict(set)
    def ticks(row):return {x['time_ms'] for x in row.get('evidence',{}).get('samples',[])
                            if x.get('status')=='PASS' and type(x.get('time_ms')) is int}
    for row in checks:
        k=byid.get(row.get('id'));targets=row.get('shot_ids') or []
        if not k or k['kind']!='visible' or row.get('status')!='PASS' or not k.get('required',True) or len(targets)!=1:continue
        sid=targets[0];shot=shot_map[sid];a=k['params'];ent=a['entity'];anchor=a['anchor']
        for tick in ticks(row):
            key=(sid,k['world'],tick)
            if a.get('expected','visible')=='occluded':
                obscured[key].add((ent,anchor));continue
            approved=set()
            for eid in k.get('source_event_ids',[]):
                bounds=_event_bounds(shot,eid)
                if bounds is not None and bounds[0]<=tick<=bounds[1]:
                    approved.add(eid)
            roster[key][ent][anchor].update(approved)
    # Same declared point cannot both be visible and occluded at the same
    # planned frame, even if the two declarations selected different boxes.
    for key,by_entity in roster.items():
        for ent,anchors in by_entity.items():
            if any(ent==o and equivalent(ent,an,on) for an in anchors for o,on in obscured[key]):
                raise ValueError('contradictory required visibility at the same shot/world/time and point')
    for row in checks:
        if row.get('status')!='PASS':continue
        k=byid.get(row['id'])
        if not k or row.get('kind')!=k['kind']:raise ValueError('unbound geometry evidence')
        targets=row.get('shot_ids') or []
        if not targets or any(sid not in shot_map for sid in targets):
            if k.get('required',True):raise ValueError("required geometry clause not mapped to any planned shot")
            continue
        unit=geo['worlds'][k['world']]['unit'];t=k['kind'];a=k['params'];full=_geo_text(k,ns,unit)
        participants={a[key] for key in ('entity','target','a','b') if key in a and a[key]!='$camera'}
        kept=[];qa=[]
        for sid in targets:
            shot=shot_map[sid];offset=offsets[shot['clip_id']];all_ticks=frame_times[(sid,k['world'])]
            sample_ticks=ticks(row);used=set();named=None
            any_anchor=object()
            def sources_at(tick,ent,anchor=any_anchor):
                anchors=roster[(sid,k['world'],tick)].get(ent,{})
                return set().union(*(ids for an,ids in anchors.items() if anchor is any_anchor or equivalent(ent,an,anchor)))
            def bound(tick,ent,anchor):
                ident=identity.rows.get((sid,'visual',ent))
                return ident is not None and ident['event_id'] in sources_at(tick,ent,anchor)
            # Technical proof about dimensions/positions is not a cast list.
            # First preserve the V1.2 shared-visible-subject gate, with
            # stricter timing: each chosen frame must bind the same identity
            # appearance event, not borrow a name from later events.
            co={tick for tick in all_ticks if participants and participants<=roster[(sid,k['world'],tick)].keys()}
            if t=='visible' and k.get('required',True) and a.get('expected','visible')=='visible' and len(targets)==1 and sample_ticks and sample_ticks<=co:
                used=sample_ticks
            elif t in ('size_ratio','size_bounds') and co:
                requested=_selected_ticks(k,shot,all_ticks)
                if requested is None:used=co
                elif requested and requested<=co:used=requested
            elif t in ('screen_order','world_order','contact','facing') and len(targets)==1 and sample_ticks and sample_ticks<=co:
                used=sample_ticks
            phrase=None;reason=None
            if used:
                bindings={ent:set.intersection(*(sources_at(tick,ent) for tick in used)) for ent in participants}
                named=identity.names(sid,'visual',bindings,ns,k['id'],k.get('required',True))
                if named is None:
                    reason='本镜每个采样时刻均需同一已批准的出现事件/显示名；不得借后文或无时码事件的名字。'
                else:
                    render_ticks=used
                    if t!='visible' and k.get('basis')=='source':
                        starts=[b[0] for eid in k.get('source_event_ids',[]) if (b:=_event_bounds(shot,eid)) is not None]
                        # Restrict to a declared source event already reached;
                        # do not leak a relationship merely because its cast is
                        # familiar. This doesn't remove its verified QA record.
                        render_ticks={tick for tick in used if starts and tick>=min(starts)}
                    pre=_clip_ticks(render_ticks,offset)
                    if not render_ticks:
                        reason='源关系尚未在本镜明确时序中出现；保留原约束，不提前泄露。'
                    elif t=='visible':
                        # A point may establish where the subject appears, not
                        # a whole face/body/object outline or continuous visibility.
                        support=at_origin(a['entity'],a['anchor']) and all(bound(tick,a['entity'],a['anchor']) for tick in used)
                        if support:
                            phrase=pre+"让"+named[a['entity']]+"所在位置留在画面内、不被遮住。"
                        else:reason='非中心/未知语义观察点或该点缺同帧出现身份；不可借另一点或臆造身体/道具部位。'
                    elif t in ('size_ratio','size_bounds'):
                        lit=_source_ratio_literal(c,k,shot,named,unit,render_ticks)
                        if lit:phrase=pre+lit+"。"
                        else:reason='计划坐标尺寸/容差不作外观或透视指令；未匹配确切源短句或轴向语义不明确。必要的源文字比例须由导演正文忠实表达、独立核对。'
                    elif t=='screen_order':
                        exact=all(bound(tick,a['a'],a.get('anchor_a')) and bound(tick,a['b'],a.get('anchor_b')) for tick in used)
                        if exact and at_origin(a['a'],a.get('anchor_a')) and at_origin(a['b'],a.get('anchor_b')):
                            direction={'x':{'lt':'左侧','gt':'右侧'},'y':{'lt':'下方','gt':'上方'}}[a['axis']][a['relation']]
                            phrase=pre+named[a['a']]+"所在位置在画面中位于"+named[a['b']]+"所在位置的"+direction+"。"
                        else:reason='所比较的具体位置没有可安全转述为整体构图的共见及意义；原约束保留审阅。'
                    elif t=='world_order':
                        lit=_source_pair_literal(c,k,shot,named,render_ticks)
                        if lit:phrase=pre+lit+"。"
                        else:reason='世界轴不是画面左右；需要原文地标关系或导演正文独审，不把坐标当投喂语言。'
                    elif t=='contact':
                        exact=all(bound(tick,a['a'],a['anchor_a']) and bound(tick,a['b'],a['anchor_b']) for tick in used)
                        lit=_source_pair_literal(c,k,shot,named,render_ticks)
                        if exact and lit:phrase=pre+lit+"。"
                        else:reason='接触位置需同帧共见并有可直接转述的原文关系；不可从匿名点推断手、指或握持。'
                    elif t=='facing':
                        exact=all(bound(tick,a['entity'],None) and (a['target']=='$camera' or bound(tick,a['target'],a.get('target_anchor'))) for tick in used)
                        lit=_source_pair_literal(c,k,shot,named,render_ticks)
                        if exact and lit:phrase=pre+lit+"。"
                        elif exact and k.get('basis')=='design' and a['max_angle_deg']<=30:
                            phrase=pre+named[a['entity']]+"朝向"+_name(named,a['target'])+"。"
                        else:reason='水平朝向及角度容差仅为规划代理；原文方向在正文独审，不推测其他轴向。'
            if phrase:
                if phrase not in result[sid]:result[sid].append(phrase)
                kept.append(sid+"["+', '.join(str(t) for t in sorted(render_ticks))+"ms成片采样]")
                if used-render_ticks:
                    qa.append(sid+"["+', '.join(str(t) for t in sorted(used-render_ticks))+"ms成片采样]：关系尚未在源事件窗口中出现，不提前投喂。")
            else:
                scope=sorted(used or sample_ticks)
                qa.append(sid+"["+', '.join(str(t) for t in scope)+"ms成片采样]："+(reason or '未获同镜同帧的必要正向可见性，不新增画外/遮挡对象。'))
        ledger.append(f"{row['id']}｜{full}｜源事件：{'、'.join(k.get('source_event_ids',[])) or '无'}｜检查对象为本版设计/声明，离散采样，不是实地测量或连续可见性。"
                      +(" 画面轨范围："+'、'.join(kept)+'。' if kept else '')
                      +(" 仅供场地/资产审阅："+'；'.join(qa)+'；必要源义务仍须核实际导演正文。' if qa else ''))
    return result,ledger


def _geom_lines(c,p,g,ns,identity=None,*,quality_profile='legacy-v12'):
    if quality_profile=='v13':return _geom_lines_v13(c,p,g,ns,identity)
    if quality_profile!='legacy-v12':raise ValueError('unsupported quality profile')
    # A world model is not a cast list. Physical presence, field of view and a director's
    # decision to show an object are different. Scene constraints stay in the bound QA
    # artifact; only source-locked planned visibility can introduce names into copy bodies.
    result=defaultdict(list);ledger=[];geo=c.get('geometry') or {}
    if not geo:return result,ledger
    byid={x['id']:x for x in geo.get('constraints',[])};shot_map={s['id']:s for s in p['shots']}
    frame_times=defaultdict(set)
    for f in (p.get('geometry') or {}).get('frames',[]):frame_times[(f['shot_id'],f['world'])].add(f['time_ms'])
    checks=g.get('checks') or []; roster=defaultdict(lambda:defaultdict(set)); sources=defaultdict(lambda:defaultdict(lambda:defaultdict(set)))
    for row in checks:
        k=byid.get(row.get('id')); targets=row.get('shot_ids') or []
        if (not k or k['kind']!='visible' or row.get('status')!='PASS' or not k.get('required',True)
                or len(targets)!=1 or k['params'].get('expected','visible')!='visible'):
            continue
        for sample in row.get('evidence',{}).get('samples',[]):
            if sample.get('status')=='PASS' and type(sample.get('time_ms')) is int:
                roster[(targets[0],k['world'])][sample['time_ms']].add(k['params']['entity'])
                sources[(targets[0],k['world'])][sample['time_ms']][k['params']['entity']].update(k.get('source_event_ids',[]))
    for row in checks:
        if row.get('status')!='PASS':continue
        k=byid.get(row['id'])
        if not k or row.get('kind')!=k['kind']:raise ValueError('unbound geometry evidence')
        targets=row.get('shot_ids') or []
        if not targets or any(sid not in shot_map for sid in targets):
            if k.get('required',True):raise ValueError("required geometry clause not mapped to any planned shot")
            continue
        unit=geo['worlds'][k['world']]['unit'];t=k['kind'];a=k['params'];full=_geo_text(k,ns,unit)
        participants={a[key] for key in ('entity','target','a','b') if key in a and a[key]!='$camera'}
        kept=[];qa_only=[]
        for sid in targets:
            entries=roster.get((sid,k['world']),{}).items()
            times={sample['time_ms'] for sample in row.get('evidence',{}).get('samples',[]) if sample.get('status')=='PASS'}
            co={tick for tick,members in entries if participants and participants<=members}
            phrase=None
            if t=='visible' and k.get('required',True) and a.get('expected','visible')=='visible' and len(targets)==1 and times and times<=co:
                # A named occluder can be entirely outside the framing. Do not direct it to appear.
                phrase=f"在规定的关键帧，{_name(ns,a['entity'])}的指定观察点保持可见，不被遮住。"
            elif t in ('size_bounds','size_ratio') and co:
                # Limits are global; when scoped, enforce the frame selected by the size clause too.
                shot=shot_map[sid]
                when=(k.get('selector') or {}).get('when')
                if (when=='start' and shot['start_ms'] not in co) or (when=='end' and shot['end_ms'] not in co):co=set()
                if when=='all' and not frame_times[(sid,k['world'])]<=co:co=set()
                if co:phrase="在已安排两者入画的关键帧，"+full if t=='size_ratio' else "在已安排主体入画的关键帧，"+full
            elif t in ('screen_order','world_order','contact','facing') and len(targets)==1 and times and times<=co:
                phrase=full
            if phrase and identity is not None and identity.active:
                used_ticks=co if t in ('size_bounds','size_ratio') else times
                bindings={ent:set().union(*(sources[(sid,k['world'])][tick][ent] for tick in used_ticks)) for ent in participants}
                named=identity.names(sid,'visual',bindings,ns,k['id'],k.get('required',True))
                if named is None:phrase=None
                elif t=='visible':phrase=f"在规定的关键帧，{_name(named,a['entity'])}的指定观察点保持可见，不被遮住。"
                else:
                    named_full=_geo_text(k,named,unit)
                    if t=='size_ratio':phrase="在已安排两者入画的关键帧，"+named_full
                    elif t=='size_bounds':phrase="在已安排主体入画的关键帧，"+named_full
                    else:phrase=named_full
            if phrase:
                if phrase not in result[sid]:result[sid].append(phrase)
                kept.append(sid)
            else:qa_only.append(sid)
        ledger.append(f"{row['id']}｜{full}｜检查对象为本版设计/声明，并非实地测量。"
                      +(" 画面轨范围："+'、'.join(kept)+'。' if kept else '')
                      +(" 仅供场地/资产审阅："+'、'.join(qa_only)+'；不据此把场外参照物、障碍或被遮物加入这些镜头。' if qa_only else ''))
    return result,ledger

# Controlled tokens, not free-text translations. Extend this map and rerun tests before
# approving any new vocabulary. Unrecognized *required* action cannot quietly disappear.
_EFFECTORS={'feet_unspecified':'脚（不指定先迈哪只脚）','right_foot':'右脚','left_foot':'左脚',
'right_hand':'右手','left_hand':'左手','hand':'手','fan':'蒲扇','body':'身体'}
_VERBS={'step_toward':'向{t}迈步','fan_toward':'朝{t}扇动','turn_toward':'转向{t}',
'point_to':'指向{t}','touch':'触碰{t}','raise':'举起{t}','lower':'放下{t}'}

def _action_phrase(lock, claim, names, start):
    e=lock['effector'];v=lock['verb']
    if e not in _EFFECTORS or v not in _VERBS:
        if lock.get('required',True):raise ValueError('required action effector/verb has no controlled visual wording')
        return None
    # Even the closed grammar cannot establish that a hand/prop physically can perform a verb.
    actor=names[lock['actor_id']];target=names[lock['target_id']]
    periods='；'.join(f"{_time(a-start)}–{_time(b-start)}" for a,b in claim['instances_ms'])
    return (f"{actor}用{_EFFECTORS[e]}"+_VERBS[v].format(t=target)+f"，共{lock['count']}次。"
            +f"按以下镜内时间依次完成各次动作：{periods}。")

def _time_tracks(c,p,r,ns,identity=None):
    """Display only matched obligations; target/names/quotes never migrate to image track."""
    visual=defaultdict(list); post=defaultdict(list); typed_overlay_events=set()
    obligations={x['id']:x for x in (c.get('temporal') or {}).get('obligations',[])}
    claims={x['id']:x for x in (p.get('temporal') or {}).get('claims',[])}
    sr={s['id']:s for s in p['shots']}
    subjects={'actor':'人物','camera':'摄影机','image':'画面'}
    motions={'static':'保持静止','active':'保持动作','freeze':'定格'}
    tracks={'ambience':'环境','sound':'拟音','dialogue':'对白','music':'配乐','all':'全部'}
    for row in r.get('checks',[]):
        if row.get('status')!='PASS' or row.get('id') not in claims:continue
        q=claims[row['id']]; lock=obligations[row['id']]; kind=lock['kind']
        target=[q['shot_id']] if 'shot_id' in q else q.get('shot_ids',[])
        a,b=q['window_ms']
        for sid in target:
            shot=sr[sid]; lo=max(a,shot['start_ms']); hi=min(b,shot['end_ms'])
            if lo>=hi:continue
            absolute=f"成片{_time(lo)}–{_time(hi)}"
            rel=f"本镜第{_time(lo-shot['start_ms'])}–{_time(hi-shot['start_ms'])}"
            if kind=='phase':
                if 'subject_id' in lock:
                    named=identity.temporal_names(sid,'visual',[lock['subject_id']],ns,lock,q) if identity else ns
                    if named is None:continue
                    subject=named[lock['subject_id']]
                else:subject=subjects[lock['subject']]
                visual[sid].append(f"{rel}：{subject}{motions[lock['motion']]}。")
            elif kind=='action':
                # Preserve vocabulary refusal before attempting a display binding.
                # Unmapped optional actions stay off the visual track.
                if lock['effector'] not in _EFFECTORS or lock['verb'] not in _VERBS:
                    _action_phrase(lock,q,ns,shot['start_ms'])
                    continue
                named=identity.temporal_names(sid,'visual',[lock['actor_id'],lock['target_id']],ns,lock,q) if identity else ns
                if named is None:continue
                act=_action_phrase(lock,q,named,shot['start_ms'])
                if act is not None:visual[sid].append(act)
            elif kind=='cue':
                who='声源登记：'+_prose(lock['source_id'])
                ln=f"{absolute}｜{tracks[lock['track']]}，{who}"
                if 'text' in lock:ln+='：'+_prose(lock['text'])
                post[sid].append(ln)
            elif kind=='silence':
                post[sid].append(f"{absolute}｜静默音轨："+'、'.join(tracks[x] for x in lock['tracks']))
            elif kind=='overlay':
                # No arbitrary surface description leaks into the visual prompt. The post
                # department still sees the exact reviewed object, target and text.
                typed_overlay_events.add((sid,lock['event_id']))
                if lock['overlay_type']=='diegetic':
                    named=identity.temporal_names(sid,'post',[lock['object_id']],ns,lock,q) if identity else ns
                    if named is None:continue
                    surface=named[lock['object_id']]+'（登记：'+_prose(lock['object_id'])+'）'
                else:
                    surface=ns[lock['object_id']]+'（登记：'+_prose(lock['object_id'])+'）' 
                mode={"diegetic":"画内贴字","caption":"屏幕字幕","title":"标题字卡"}[lock["overlay_type"]]
                post[sid].append(f"{absolute}｜{mode}｜后期对象："+_prose(surface)+"；目标："+_prose(lock['target'])+"；精确文字："+_prose(lock['text']))
    return visual,post,typed_overlay_events

def _check_reports(c,p,legacy,g,t):
    if not isinstance(legacy,dict) or legacy.get('status')!='STRUCTURE_OK_NOT_RENDERED':raise ValueError("legacy structure was not checked")
    if legacy.get('shots')!=len(p['shots']) or legacy.get('duration_ms')!=p['shots'][-1]['end_ms']:raise ValueError("legacy report not for this shot layout")
    if not isinstance(g,dict) or not isinstance(t,dict):raise ValueError('reports must be local dictionaries')
    # Public data cannot smuggle a successful report from another plan. Main invokes the
    # same sibling validators plus externally pinned legacy source check before publication.
    from geometry import validate_geometry
    from temporal import validate_temporal
    if validate_geometry(c.get('geometry'),p.get('geometry'),p['shots'],c['events'])!=g:raise ValueError('geometry report not reproducible for this candidate')
    if validate_temporal(c,p)!=t:raise ValueError('time/track report not reproducible for this candidate')

def _sid(raw,i):
    if isinstance(raw,str) and re.fullmatch('[0-9]{1,4}[a-z]?|END',raw):return raw
    return f'自编-{i:03d}'

def prepare_with_identity(c,p,legacy_report,geometry_report,temporal_report,*,strict=False,quality_profile="legacy-v12",style_copies=None):
    """Generate exact UTF-8 project candidate. Independent review of THESE bytes still required."""
    _check_reports(c,p,legacy_report,geometry_report,temporal_report)
    shots=p['shots']; ns=_aliases(c)
    identity=IdentityContext(c,p,ns,geometry_report,strict)
    geom,geom_ledger=_geom_lines(c,p,geometry_report,ns,identity,quality_profile=quality_profile)
    phase,post,typed_overlay_events=_time_tracks(c,p,temporal_report,ns,identity)
    identity_report=identity.report()
    sequence={s['id']:i for i,s in enumerate(shots,1)}
    ev={x['id']:x for x in c['events']}; scenes={s['id']:s for s in c['scenes']}
    clips=defaultdict(list)
    for s in shots:clips[s['clip_id']].append(s)
    if quality_profile == "v13":
        if type(style_copies) is not dict or set(style_copies) != set(clips):
            raise ValueError("strict V1.3 compiler requires exact scope-bound style for every clip")
    elif quality_profile != "legacy-v12" or style_copies is not None:
        raise ValueError("unknown compiler profile or style supplied to legacy profile")
    hdr=['# 剧本转视频提示词｜文本候选',
         '仅复制“画面轨”中相应的代码块，一次一段。对白、拟音、叠字和审阅笔记另轨，不随画面复制。',
         '画面含自由导演文字，不能靠程序审其语义。结构关系仅是已登记、经规划校验的关系，不是实景测量、画面验收或真实生成。是否完成本稿独立审读以另行绑定本文件原始字节的回执为准。','']
    audit=['## 审阅轨｜不投喂','未观测到真实视频、真实末帧或接触效果。逐段核对导演文字有无反写结构关系、擅改原对白/叠字、假定参考图或无依据承接。']
    if identity.active and identity_report['checks']:
        audit+=['逐镜显示名登记（不投喂；源与出现指向还须独立审读）：',
                _block('\n'.join(f"{_prose(x['shot_id'])}｜{_prose(x['track'])}｜{_prose(x['entity_id'])}｜{_prose(x.get('label','未命名'))}｜{x['status']}" for x in identity_report['checks']))]
    if identity.active:
        incomplete_post={(x['shot_id'],x['entity_id']) for x in identity_report['checks'] if x['track']=='post' and x['status']!='PASS'}
        for ob in (c.get('temporal') or {}).get('obligations',[]):
            if ob.get('kind')=='overlay' and ob.get('overlay_type')=='diegetic':
                for sid,entity in sorted(incomplete_post):
                    if entity==ob['object_id'] and ob['event_id'] in next((s['events'] for s in shots if s['id']==sid),[]):
                        audit.append(_block("未授权进入可执行后期轨的精确原文字面（待完善显示名）："+_prose(ob['text'])))
    if ns:
        audit+=['实体对照（仅供核查，不是素材绑定；未命名对象须在独立审读时辨认）：',
                _block('\n'.join(f"{ns[k]} → 登记ID：{_prose(k)}" for k in sorted(ns)))]
    if geom_ledger:
        audit+=['场地与资产约束（规划层）：未确认同一关键帧应共同入画的关系仅在此说明。',
                _block('\n'.join(geom_ledger))]
    for ob in (c.get('temporal') or {}).get('obligations',[]):
        if ob.get('kind')=='action' and not ob.get('required',True) and (ob.get('effector') not in _EFFECTORS or ob.get('verb') not in _VERBS):
            audit.append(_block("可选动作 "+_prose(ob['id'])+"：超出受控动作词表，未转成画面正文；独立审核决定是否另写候选。"))
    side=['## 配音、拟音与后期叠字｜不送画面生成模型',
        '时间为成片位置；没有锁定的细分时码不补造。画内对白另对口型；口型、音量与可读性未实测。']
    out=hdr+['## 画面轨｜按生成段复制','']
    for ci,(cid,rows) in enumerate(clips.items(),1):
        title='段'+_sid(cid,ci); offset=rows[0]['start_ms']
        out.extend([f"### {title} · {_time(offset)}–{_time(rows[-1]['end_ms'])}",''])
        parts=[] if style_copies is None else [_prose(style_copies[cid],in_generation=True)]; sd=[]; ad=[]
        for s in rows:
            sid=s['id']; label='镜'+_sid(sid,sequence[sid])
            win=f"{_time(s['start_ms']-offset)}–{_time(s['end_ms']-offset)}"
            cam=s['camera']; lines=[f"【{label}｜段内{win}】"]
            if geom.get(sid): lines.extend(geom[sid])
            lines.extend(phase[sid])
            lines.append(_prose(s['visual'],in_generation=True))
            lines.append("摄影机："+'；'.join(_prose(cam[k],in_generation=True) for k in ('framing','position','looking','movement'))+'。')
            if s['motion'] in ('static','freeze'):
                lines.append({'static':'镜内保持静态。','freeze':'此处为画面定格，不增加运动。'}[s['motion']])
            parts.append('\n'.join(lines))
            sd.append(f"【{label}｜成片{_time(s['start_ms'])}–{_time(s['end_ms'])}】")
            sd.extend(post[sid])
            policy=scenes[s['scene']].get('audio_policy','as_script')
            if policy=='silent': sd.append("全轨静默。")
            for tok in s.get('spoken',[]):
                source=ev[tok['event_id']]
                if tok['speaker']!=source['speaker'] or tok['text'] not in source['text']:
                    raise ValueError('dialogue is not bound to its source')
                mode={'onscreen':'画内','offscreen':'画外','voiceover':'旁白'}[tok['mode']]
                ts=(f" {_time(tok['start_ms'])}–{_time(tok['end_ms'])}" if 'start_ms' in tok else '')
                sd.append(f"{mode}对白{ts}｜{_prose(tok['speaker'])}：{_prose(tok['text'])}")
            for eid in s['events']:
                if ev[eid]['kind']=='sound': sd.append("原稿声音提示："+_prose(ev[eid]['quote']))
            if s.get('audio') and policy!='silent': sd.append("声音草案（与原稿复核）："+_prose(s['audio']))
            for d in s.get('subtitles',[]):
                source=ev[d['event_id']]
                if d['text']!=source['text']:raise ValueError('post text mismatch')
                if (sid,d["event_id"]) not in typed_overlay_events:
                    sd.append("精确后期叠字："+_prose(d['text']))
            ad.append(f"{label}｜接续草案（非实拍证据）："+_prose(s['continuity_note']))
            if not geom.get(sid):ad.append(f"{label}｜没有可输出的已核空间关系；不代表该镜没有空间风险。")
            if s.get('refs'):ad.append(f"{label}｜计划引用{len(s['refs'])}个登记资产；未确认生成端收到资产，正文不创设媒体绑定。")
        out.append(_block('\n\n'.join(parts)))
        side.extend(['',f"### {title}",_block('\n'.join(sd))])
        audit.extend(['',f"### {title}",_block('\n'.join(ad))])
    return '\n'.join(out+['']+side+['']+audit).rstrip()+'\n',identity_report


def prepare(c,p,legacy_report,geometry_report,temporal_report):
    # A direct compiler caller receives candidate text only, never strict release.
    return prepare_with_identity(c,p,legacy_report,geometry_report,temporal_report)[0]
