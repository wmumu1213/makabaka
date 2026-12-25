"""Frozen shot-scoped display names. No inference of semantic referents or rendered visibility."""
from __future__ import annotations
import re
import unicodedata
from collections import defaultdict

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
_FIELDS = {"id","shot_id","entity_id","event_id","label_event_id","span","label","track"}
_TRACKS={"visual","post"}
_MAX=12000

def need(ok, msg):
    if not ok: raise ValueError("shot identity: "+msg)

def ident(v, label):
    need(type(v) is str and _ID.fullmatch(v) is not None, label+" invalid ID")
    return v

def literal_label(v):
    # No handles, punctuation/markdown, multi-line, bidi, URL or hidden controls.
    # A sequence of ordinary characters can STILL be prose rather than a noun.
    # Only an independent source reviewer may approve which referent it denotes.
    return (type(v) is str and 1<=len(v)<=48 and v==v.strip()
            and all(c in ' -·' or unicodedata.category(c)[0] in ('L','N') for c in v)
            and unicodedata.category(v[0])[0] in ('L','N')
            and unicodedata.category(v[-1])[0] in ('L','N'))

class IdentityContext:
    def __init__(self,c,p,base_names,geometry_report,strict=False):
        self.active=bool(strict or 'shot_identities' in c)
        self.shots={s['id']:s for s in p['shots']}
        self.entities=set(base_names)
        self.geo_entities=set((c.get('geometry') or {}).get('entities',{}))
        self.rows={};self.used={};self.missing={};self.blocked={};self.sources={};self.deferred={}
        self.positives=defaultdict(list);self.negatives=defaultdict(set)
        if not self.active:return
        events={e['id']:e for e in c['events']};order={e['id']:i for i,e in enumerate(c['events'])}
        source=c['source_text']
        records=c.get('shot_identities',[])
        need(type(records) is list and len(records)<=_MAX,"expected bounded list")
        ids=set(); labels={}
        for r in records:
            need(type(r) is dict and set(r)==_FIELDS,"invalid record fields")
            rid=ident(r['id'],"id"); sid=ident(r['shot_id'],"shot"); ent=ident(r['entity_id'],"entity")
            eid=ident(r['event_id'],"appearance event"); lid=ident(r['label_event_id'],"label event")
            track=r['track']
            need(rid not in ids and sid in self.shots and ent in self.entities and type(track) is str and track in _TRACKS,
                 rid+" duplicate ID or unknown shot/entity/track (assets are not entities)")
            ids.add(rid); key=(sid,track,ent)
            need(key not in self.rows,rid+" duplicate shot/track/entity")
            shot=self.shots[sid]
            need(eid in shot['events'] and eid in events and lid in events
                 and events[eid]['scene']==shot['scene'],rid+" appearance event not in exact shot")
            need(order[lid]<=order[eid],rid+" label uses a future source event")
            s=r['span']; label=r['label']
            need(type(s) is list and len(s)==2 and all(type(n) is int for n in s)
                 and 0<=s[0]<s[1]<=len(source) and literal_label(label),rid+" invalid source span/display name")
            a,b=events[lid]['span']
            need(a<=s[0]<s[1]<=b and source[s[0]:s[1]]==label,
                 rid+" display name not exact within declaring source event")
            # Same spelling may refer to different props in different shots; if both
            # are being rendered in ONE shot/track, the compiler must distinguish them.
            namekey=(sid,track,unicodedata.normalize('NFKC',label).casefold())
            need(namekey not in labels,rid+" ambiguous display name within shot/track")
            labels[namekey]=ent
            self.rows[key]=r
        source_rules={x['id']:x for x in (c.get('geometry') or {}).get('constraints',[])}
        for r in geometry_report.get('checks',[]):
            k=source_rules.get(r['id'])
            if not k or k['kind']!='visible' or not k.get('required',True) or r.get('status')!='PASS':
                continue
            ent=k['params']['entity']
            for sid in r.get('shot_ids',[]):
                times={s['time_ms'] for s in r.get('evidence',{}).get('samples',[])
                       if s.get('status')=='PASS' and type(s.get('time_ms')) is int}
                if k['params'].get('expected','visible')=='visible':
                    self.positives[(sid,ent)].append((times,set(k.get('source_event_ids',[]))))
                else:
                    self.negatives[(sid,ent)].update(times)

    def names(self,sid,track,entity_sources,base_names,obligation_id,required=True):
        """Return shot-only names if each emitted participant has exact approved scope.

        entity_sources comes from the actual validated routing predicate, never plan
        free text, geometry poses alone, asset labels, or arbitrary source mentions.
        """
        if not self.active:return base_names
        resolved=dict(base_names);all_ok=True
        for ent,source_ids in entity_sources.items():
            key=(sid,track,ent);r=self.rows.get(key);sources=set(source_ids)&set(self.shots[sid]['events'])
            if not sources:
                if required:self.missing.setdefault(key,set()).add("no exact source-linked appearance evidence for "+obligation_id)
                all_ok=False;continue
            self.sources.setdefault(key,set()).update(sources)
            if r is None:
                if required:self.missing.setdefault(key,set()).add("missing shot display name for "+obligation_id)
                all_ok=False;continue
            if r['event_id'] not in sources:
                self.blocked.setdefault(key,set()).add("appearance event does not bind "+obligation_id)
                all_ok=False;continue
            resolved[ent]=r['label']
        if all_ok:
            for ent in entity_sources:self.used.setdefault((sid,track,ent),set()).add(obligation_id)
            return resolved
        # Do not mark a correctly mapped companion as hidden simply because
        # another member was unresolved; this phrase was wholly suppressed.
        for ent in entity_sources:
            key=(sid,track,ent)
            if key in self.rows and key not in self.blocked and key not in self.missing:
                self.deferred.setdefault(key,set()).add("companion identity unresolved for "+obligation_id)
        return None

    def temporal_names(self,sid,track,participants,base,lock,claim):
        sources={}
        if not self.active:return base
        a,b=claim['window_ms']
        for ent in participants:
            key=(sid,track,ent)
            event_ids={lock['event_id']}
            if ent in self.geo_entities and track=='visual':
                # A registered object in the world is not evidence it appears in
                # the shot. Require a locked positive sample in this phase window.
                visible=set()
                for times,ids in self.positives[(sid,ent)]:
                    if any(a<=t<=b for t in times):visible.update(ids)
                if not visible:
                    if any(a<=t<=b for t in self.negatives[(sid,ent)]):
                        self.blocked.setdefault(key,set()).add("explicitly occluded in temporal appearance window")
                    elif lock.get('required',True):
                        self.missing.setdefault(key,set()).add("no positive geometry appearance evidence in temporal window")
                    event_ids=set()
                else:
                    event_ids.update(visible)
            sources[ent]=event_ids
        return self.names(sid,track,sources,base,lock['id'],lock.get('required',True))

    def report(self):
        scope="Exact source spans and compiler routing only. Independent reviewers must check referent identity, appearance intent, free prose and actual generated media; no viewer/pixel claim."
        if not self.active:
            return {"status":"LEGACY_COMPATIBILITY","checks":[],"scope":scope}
        checks=[]
        for key, r in sorted(self.rows.items()):
            failures=set(self.blocked.get(key,set()))
            if key not in self.used and key not in self.missing and key not in self.deferred:
                failures.add("no validated structure routes this entity into declared shot/track")
            outcome="BLOCKED" if failures else "UNVERIFIED" if key in self.missing or (key not in self.used and key in self.deferred) else "PASS"
            checks.append({"id":r['id'],"shot_id":key[0],"track":key[1],"entity_id":key[2],
                           "event_id":r['event_id'],"label_event_id":r['label_event_id'],"span":r['span'],
                           "label":r['label'],"status":outcome,"routed_obligations":sorted(self.used.get(key,set())),
                           "reasons":sorted(failures|self.missing.get(key,set())|(self.deferred.get(key,set()) if key not in self.used else set()))})
        for key in sorted((set(self.blocked)|set(self.missing))-set(self.rows)):
            checks.append({"id":None,"shot_id":key[0],"track":key[1],"entity_id":key[2],
                           "status":"BLOCKED" if key in self.blocked else "UNVERIFIED",
                           "routed_obligations":[],"reasons":sorted(self.blocked.get(key,set())|self.missing.get(key,set()))})
        status=("BLOCKED" if any(x['status']=='BLOCKED' for x in checks) else
                "UNVERIFIED" if any(x['status']=='UNVERIFIED' for x in checks) else
                "PASS" if checks else "NOT_REQUESTED")
        return {"status":status,"checks":checks,"scope":scope}
