import hashlib, json, math, sqlite3
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

RIGHTS={"permitted","restricted","unknown","expired"}; RATINGS={"useful","wrong","already_done","impossible"}; STATES={"approved","revise","rejected","hold"}
WEIGHTS={"relative":20,"velocity":10,"acceleration":10,"recurrence":15,"fit":20,"shootability":10,"novelty":5,"evidence_freshness":10}
EVIDENCE_FEATURES={"relative","velocity","acceleration","recurrence","evidence_freshness"}
class SchemaError(ValueError): pass
class PublishingDisabled(RuntimeError): pass
class CollectionDisabled(RuntimeError): pass

def now_utc(): return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def stable_hash(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def parse_date(value):
    if not isinstance(value,str) or "T" not in value: raise SchemaError("date must be RFC3339 date-time with timezone")
    try: parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError as exc: raise SchemaError("invalid ISO-8601 date") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None: raise SchemaError("date-time timezone is required")
    return parsed
def _strings(value,name):
    if not isinstance(value,list) or not all(isinstance(x,str) and x for x in value): raise SchemaError(f"{name} must be non-empty strings")

def validate_context(context):
    required={"id","version","boundaries","brand_world","location","inventory_categories","recent_work"}
    if set(context)!=required: raise SchemaError(f"creator context fields must be exactly {sorted(required)}")
    if not isinstance(context["id"],str) or not context["id"] or not isinstance(context["version"],int) or context["version"]<1: raise SchemaError("invalid context identity/version")
    for key in ("boundaries","brand_world","inventory_categories","recent_work"): _strings(context[key],key)
    if not isinstance(context["location"],str) or not context["location"]: raise SchemaError("invalid context location")
    return context

def validate_evidence(item):
    required={"id","tenant_id","source_id","source_url","observed_at","rights_status","synthetic","account","platform","metrics","mechanics"}
    if set(item)!=required: raise SchemaError(f"evidence fields must be exactly {sorted(required)}")
    for key in ("id","tenant_id","source_id","account","platform"):
        if not isinstance(item[key],str) or not item[key]: raise SchemaError(f"invalid {key}")
    parse_date(item["observed_at"])
    if item["rights_status"] not in RIGHTS or item["rights_status"]!="permitted": raise SchemaError("analysis requires permitted rights")
    if item["synthetic"] is not True or not isinstance(item["source_url"],str) or not item["source_url"].startswith("synthetic://"): raise SchemaError("local package accepts synthetic provenance only")
    if not isinstance(item["metrics"],dict) or set(item["metrics"])-{"views","likes","comments","shares"}: raise SchemaError("invalid metrics fields")
    for value in item["metrics"].values():
        if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0): raise SchemaError("metrics must be nonnegative finite numbers or null")
    mechanics=item["mechanics"]; required_mechanics={"setting","camera","edit","wardrobe","audio","shootability","saturation"}; optional={"boundary_tags","brand_tags","location","inventory_category","recent_work_key"}
    if not isinstance(mechanics,dict) or not required_mechanics<=set(mechanics) or set(mechanics)-required_mechanics-optional: raise SchemaError("invalid mechanics fields")
    for key in ("setting","camera","edit","wardrobe","audio"):
        if not isinstance(mechanics[key],str) or not mechanics[key]: raise SchemaError(f"invalid mechanic {key}")
    for key,maximum in (("shootability",100),("saturation",20)):
        value=mechanics[key]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0<=value<=maximum: raise SchemaError(f"invalid mechanic {key}")
    for key in ("boundary_tags","brand_tags"):
        if key in mechanics: _strings(mechanics[key],key)
    return item

def metric_features(snapshots,baseline_views):
    points=sorted([(parse_date(s["at"]),s.get("views")) for s in snapshots if s.get("views") is not None],key=lambda p:p[0]); baseline=[v for v in baseline_views if v is not None]
    relative=None
    if points and len(baseline)>=10 and sum(baseline)>0: relative=min(100,round(points[-1][1]/(sum(baseline)/len(baseline))*50,4))
    rates=[]
    for (a,av),(b,bv) in zip(points,points[1:]):
        hours=(b-a).total_seconds()/3600
        if hours>=6 and av>0: rates.append(((bv-av)/av)/hours*100)
    velocity=min(100,max(0,round(rates[-1],4))) if rates else None
    acceleration=min(100,max(0,round((rates[-1]-rates[-2])*10,4))) if len(rates)>=2 else None
    return {"relative":relative,"velocity":velocity,"acceleration":acceleration}

def score_opportunity(features,saturation,accounts,platforms):
    if not isinstance(saturation,(int,float)) or not 0<=saturation<=20: raise ValueError("saturation must be 0..20")
    values={k:features.get(k) for k in WEIGHTS}; missing=[k for k,v in values.items() if v is None]
    for value in values.values():
        if value is not None and not 0<=value<=100: raise ValueError("features must be normalized 0..100")
    evidence_count=sum(values[k] is not None for k in EVIDENCE_FEATURES)
    if evidence_count<3 or values["fit"] is None: return {"rankable":False,"score":None,"components":values,"missing_flags":missing,"caps":["insufficient_evidence"],"score_version":"1.0"}
    available=sum(WEIGHTS[k] for k,v in values.items() if v is not None)
    score=sum(values[k]*WEIGHTS[k] for k in WEIGHTS if values[k] is not None)/available-saturation; caps=[]
    if accounts<3: score=min(score,50); caps.append("recurrence_below_three_accounts_cap_50")
    if platforms<2: score=min(score,60); caps.append("one_platform_cap_60")
    return {"rankable":True,"score":round(max(0,score),2),"components":values,"missing_flags":missing,"caps":caps,"score_version":"1.0"}

def context_fit(mechanics,context):
    validate_context(context); tags=set(mechanics.get("boundary_tags",[]))
    if tags & set(context["boundaries"]): return None,"boundary_violation"
    if not set(mechanics.get("brand_tags",["generic"])) & set(context["brand_world"]): return None,"brand_incompatible"
    if context["location"]!="any" and mechanics.get("location")!=context["location"]: return None,"location_incompatible"
    if "any" not in context["inventory_categories"] and mechanics.get("inventory_category") not in context["inventory_categories"]: return None,"inventory_incompatible"
    if mechanics.get("recent_work_key") in context["recent_work"]: return None,"recent_duplicate"
    return 100,None

def canonical_card_hash(card): return stable_hash({k:v for k,v in card.items() if k!="content_hash"})
def validate_card_shape(card):
    required={"id","tenant_id","version","context_version","content_hash","mechanic_key","title","rankable","score","score_version","components","caps","missing_flags","sources","source_urls","location","wardrobe","poses","shot_list","camera_placement","edit_structure","audio_direction","hook","cover","caption","originality_translation","risks","confidence"}
    if set(card)!=required: raise SchemaError(f"card fields must be exactly {sorted(required)}")
    for key in ("id","tenant_id","content_hash","mechanic_key","title","location","wardrobe","camera_placement","edit_structure","audio_direction","hook","cover","caption","originality_translation"):
        if not isinstance(card[key],str) or not card[key].strip(): raise SchemaError(f"invalid card {key}")
    for key in ("version","context_version"):
        if isinstance(card[key],bool) or not isinstance(card[key],int) or card[key]<1: raise SchemaError(f"invalid card {key}")
    if isinstance(card["score"],bool) or not isinstance(card["score"],(int,float)) or not math.isfinite(card["score"]) or not 0<=card["score"]<=100: raise SchemaError("invalid card score")
    if card["rankable"] is not True or card["score_version"]!="1.0" or not isinstance(card["components"],dict) or not isinstance(card["caps"],list) or not isinstance(card["missing_flags"],list): raise SchemaError("invalid card audit fields")
    for key in ("sources","poses","shot_list"):
        if not isinstance(card[key],list) or not card[key] or not all(isinstance(x,str) and x.strip() for x in card[key]): raise SchemaError(f"invalid card {key}")
    for key in ("caps","missing_flags","risks"):
        if not isinstance(card[key],list) or not all(isinstance(x,str) for x in card[key]): raise SchemaError(f"invalid card {key}")
    if not isinstance(card["source_urls"],list) or not card["source_urls"] or not all(isinstance(x,str) and x.startswith("synthetic://") for x in card["source_urls"]): raise SchemaError("invalid card provenance")
    if card["confidence"] not in {"medium","high"}: raise SchemaError("invalid card confidence")
    return card

class Repository:
    def __init__(self,path): self.path=Path(path); self._init()
    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path); db.row_factory=sqlite3.Row
        try: yield db; db.commit()
        finally: db.close()
    def _init(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self._db() as d: d.executescript("""
        CREATE TABLE IF NOT EXISTS sources(tenant_id TEXT,source_key TEXT,platform TEXT,source_id TEXT,canonical_url TEXT,account TEXT,mechanics_hash TEXT,PRIMARY KEY(tenant_id,source_key),UNIQUE(tenant_id,canonical_url));
        CREATE TABLE IF NOT EXISTS observations(tenant_id TEXT,id TEXT,source_key TEXT,observed_at TEXT,payload TEXT,PRIMARY KEY(tenant_id,id));
        CREATE TABLE IF NOT EXISTS rejections(tenant_id TEXT,id TEXT,reason TEXT,payload TEXT,PRIMARY KEY(tenant_id,id));
        CREATE TABLE IF NOT EXISTS cards(tenant_id TEXT,id TEXT,mechanic_key TEXT,content_hash TEXT,payload TEXT,PRIMARY KEY(tenant_id,id));
        CREATE TABLE IF NOT EXISTS ratings(tenant_id TEXT,card_id TEXT,card_hash TEXT,value TEXT,reason TEXT,created_at TEXT,PRIMARY KEY(tenant_id,card_id));
        CREATE TABLE IF NOT EXISTS final_assets(tenant_id TEXT,card_id TEXT,content_hash TEXT,payload TEXT,PRIMARY KEY(tenant_id,card_id));
        CREATE TABLE IF NOT EXISTS decisions(tenant_id TEXT,card_id TEXT,stage TEXT,state TEXT,actor TEXT,bound_hash TEXT,reason TEXT,created_at TEXT,PRIMARY KEY(tenant_id,card_id,stage));""")
    def ingest(self,tenant,items):
        accepted=rejected=duplicates=0
        with self._db() as d:
            for raw in items:
                if raw.get("tenant_id")!=tenant: raise ValueError("tenant mismatch")
                try: item=validate_evidence(raw)
                except SchemaError as exc:
                    rejected+=1
                    try: d.execute("INSERT INTO rejections VALUES(?,?,?,?)",(tenant,str(raw.get("id","missing")),str(exc),json.dumps(raw)))
                    except sqlite3.IntegrityError: raise ValueError("immutable rejection id conflict")
                    continue
                key=f"{item['platform']}:{item['source_id']}"
                mechanics_hash=stable_hash(item["mechanics"]); existing=d.execute("SELECT canonical_url,account,mechanics_hash FROM sources WHERE tenant_id=? AND source_key=?",(tenant,key)).fetchone()
                url_owner=d.execute("SELECT source_key FROM sources WHERE tenant_id=? AND canonical_url=?",(tenant,item["source_url"])).fetchone()
                if (existing and (existing[0]!=item["source_url"] or existing[1]!=item["account"] or existing[2]!=mechanics_hash)) or (url_owner and url_owner[0]!=key):
                    rejected+=1
                    try: d.execute("INSERT INTO rejections VALUES(?,?,?,?)",(tenant,item["id"],"canonical source conflict",json.dumps(item)))
                    except sqlite3.IntegrityError: raise ValueError("immutable rejection id conflict")
                    continue
                try:
                    d.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?,?,?,?,?)",(tenant,key,item["platform"],item["source_id"],item["source_url"],item["account"],mechanics_hash)); d.execute("INSERT INTO observations VALUES(?,?,?,?,?)",(tenant,item["id"],key,item["observed_at"],json.dumps(item,sort_keys=True))); accepted+=1
                except sqlite3.IntegrityError: duplicates+=1
        return {"accepted":accepted,"rejected":rejected,"duplicates":duplicates}
    def count_evidence(self,tenant):
        with self._db() as d: return d.execute("SELECT count(*) FROM observations WHERE tenant_id=?",(tenant,)).fetchone()[0]
    def count_sources(self,tenant):
        with self._db() as d: return d.execute("SELECT count(*) FROM sources WHERE tenant_id=?",(tenant,)).fetchone()[0]
    def evidence(self,tenant):
        with self._db() as d: return [json.loads(r[0]) for r in d.execute("SELECT payload FROM observations WHERE tenant_id=? ORDER BY observed_at,id",(tenant,))]
    def replace_cards(self,tenant,cards):
        for card in cards:
            validate_card_shape(card)
            if card["tenant_id"]!=tenant: raise ValueError("card tenant mismatch")
            if card["content_hash"]!=canonical_card_hash(card): raise ValueError("card content hash mismatch")
        with self._db() as d:
            old={r[0]:r[1] for r in d.execute("SELECT id,content_hash FROM cards WHERE tenant_id=?",(tenant,))}; new={c["id"]:c["content_hash"] for c in cards}
            changed={cid for cid,h in old.items() if new.get(cid)!=h}
            for cid in changed:
                d.execute("DELETE FROM decisions WHERE tenant_id=? AND card_id=?",(tenant,cid)); d.execute("DELETE FROM ratings WHERE tenant_id=? AND card_id=?",(tenant,cid)); d.execute("DELETE FROM final_assets WHERE tenant_id=? AND card_id=?",(tenant,cid))
            d.execute("DELETE FROM cards WHERE tenant_id=?",(tenant,))
            for c in cards: d.execute("INSERT INTO cards VALUES(?,?,?,?,?)",(tenant,c["id"],c["mechanic_key"],c["content_hash"],json.dumps(c,sort_keys=True)))
    def cards(self,tenant):
        with self._db() as d: return [json.loads(r[0]) for r in d.execute("SELECT payload FROM cards WHERE tenant_id=? ORDER BY id",(tenant,))]
    def _card(self,tenant,card_id):
        cards={c["id"]:c for c in self.cards(tenant)}
        if card_id not in cards: raise ValueError("unknown card")
        return cards[card_id]
    def rate(self,tenant,card_id,value,reason):
        card=self._card(tenant,card_id)
        if value not in RATINGS or not isinstance(reason,str) or not reason: raise ValueError("invalid rating")
        with self._db() as d: d.execute("INSERT OR REPLACE INTO ratings VALUES(?,?,?,?,?,?)",(tenant,card_id,card["content_hash"],value,reason,now_utc()))
    def set_final_asset(self,tenant,card_id,media,caption,account,schedule,disclosure):
        card=self._card(tenant,card_id); values={"media":media,"caption":caption,"account":account,"schedule":schedule,"disclosure":disclosure}
        if any(not isinstance(value,str) or not value.strip() for value in values.values()): raise ValueError("final asset values must be nonempty strings")
        payload={"card_hash":card["content_hash"],**{f"{key}_hash":stable_hash(value) for key,value in values.items()}}; h=stable_hash(payload)
        with self._db() as d: d.execute("INSERT OR REPLACE INTO final_assets VALUES(?,?,?,?)",(tenant,card_id,h,json.dumps(payload))); d.execute("DELETE FROM decisions WHERE tenant_id=? AND card_id=? AND stage='final_post'",(tenant,card_id))
        return h
    def decide(self,tenant,card_id,stage,state,actor,bound_hash,reason):
        card=self._card(tenant,card_id)
        if stage not in {"concept","final_post"} or state not in STATES or not isinstance(actor,str) or not actor or not isinstance(reason,str) or not reason: raise ValueError("invalid decision")
        if state=="approved" and actor!="human_reviewer": raise ValueError("human approval required")
        expected=card["content_hash"]
        if stage=="final_post":
            with self._db() as d:
                prior=d.execute("SELECT state FROM decisions WHERE tenant_id=? AND card_id=? AND stage='concept'",(tenant,card_id)).fetchone(); asset=d.execute("SELECT content_hash FROM final_assets WHERE tenant_id=? AND card_id=?",(tenant,card_id)).fetchone()
            if not asset: raise ValueError("final asset required")
            if state=="approved" and (not prior or prior[0]!="approved"): raise ValueError("concept approval required")
            expected=asset[0] if asset else None
        if expected!=bound_hash: raise ValueError("decision hash mismatch")
        allowed={None:STATES,"hold":{"hold","approved","revise","rejected"},"revise":{"revise","approved","rejected","hold"},"approved":{"approved","revise","rejected"},"rejected":{"rejected","revise"}}
        with self._db() as d:
            row=d.execute("SELECT state FROM decisions WHERE tenant_id=? AND card_id=? AND stage=?",(tenant,card_id,stage)).fetchone(); previous=row[0] if row else None
            if state not in allowed[previous]: raise ValueError(f"invalid transition {previous} -> {state}")
            d.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?,?,?,?,?)",(tenant,card_id,stage,state,actor,bound_hash,reason,now_utc()))
    def states(self,tenant,card_id):
        with self._db() as d: return {r[0]:r[1] for r in d.execute("SELECT stage,state FROM decisions WHERE tenant_id=? AND card_id=?",(tenant,card_id))}
    def export(self,tenant):
        with self._db() as d:
            ratings=[dict(r) for r in d.execute("SELECT card_id,card_hash,value,reason,created_at FROM ratings WHERE tenant_id=?",(tenant,))]; decisions=[dict(r) for r in d.execute("SELECT card_id,stage,state,actor,bound_hash,reason,created_at FROM decisions WHERE tenant_id=?",(tenant,))]; assets=[dict(r) for r in d.execute("SELECT card_id,content_hash,payload FROM final_assets WHERE tenant_id=?",(tenant,))]
        return {"tenant_id":tenant,"evidence":self.evidence(tenant),"cards":self.cards(tenant),"ratings":ratings,"decisions":decisions,"final_assets":assets}

def score_and_cards(items,context):
    validate_context(context)
    if not items: raise ValueError("no evidence")
    tenant=items[0].get("tenant_id")
    if any(x.get("tenant_id")!=tenant for x in items): raise ValueError("mixed tenant evidence")
    by_source=defaultdict(list); source_meta={}; baselines=defaultdict(list)
    for x in items:
        validate_evidence(x); key=(x["platform"],x["source_id"]); by_source[key].append(x)
    for key,rows in by_source.items():
        ordered=sorted(rows,key=lambda x:(parse_date(x["observed_at"]),x["id"])); latest=ordered[-1]
        if any(stable_hash(r["mechanics"])!=stable_hash(latest["mechanics"]) for r in ordered): raise SchemaError("mechanics mutation for canonical source")
        source_meta[key]=latest; by_source[key]=ordered; baselines[(latest["account"],latest["platform"])].append(latest["metrics"].get("views"))
    groups=defaultdict(list)
    for key in sorted(by_source):
        rows=by_source[key]
        x=source_meta[key]; m=x["mechanics"]; mechanic="|".join(str(m[k]).lower().strip() for k in ("setting","camera","edit")); snaps=[{"at":r["observed_at"],"views":r["metrics"].get("views")} for r in rows]; perf=metric_features(snaps,baselines[(x["account"],x["platform"])]); groups[mechanic].append((x,perf))
    opportunities=[]
    for key,rows in groups.items():
        m=rows[0][0]["mechanics"]; fit,blocked=context_fit(m,context)
        if blocked: continue
        def avg(name):
            vals=[r[1][name] for r in rows if r[1][name] is not None]; return round(sum(vals)/len(vals),2) if vals else None
        accounts=len({r[0]["account"] for r in rows}); platforms=len({r[0]["platform"] for r in rows}); newest=max(parse_date(r[0]["observed_at"]) for r in rows); dataset_newest=max(parse_date(x["observed_at"]) for x in items); age=(dataset_newest-newest).total_seconds()/86400
        features={"relative":avg("relative"),"velocity":avg("velocity"),"acceleration":avg("acceleration"),"recurrence":min(100,accounts/5*100),"fit":fit,"shootability":float(m["shootability"]),"novelty":0 if m.get("recent_work_key","") in context["recent_work"] else 100,"evidence_freshness":max(0,100-age/7*100)}
        scored=score_opportunity(features,float(m["saturation"]),accounts,platforms)
        if scored["rankable"]: opportunities.append((scored["score"],key,rows,scored))
    opportunities.sort(key=lambda x:(-x[0],x[1])); cards=[]
    for n,(score,key,rows,scored) in enumerate(opportunities[:3],1):
        m=rows[0][0]["mechanics"]; sources=sorted({r[0]["source_id"] for r in rows}); urls=sorted({r[0]["source_url"] for r in rows})
        card={"id":f"card-{n}","tenant_id":items[0]["tenant_id"],"version":1,"context_version":context["version"],"mechanic_key":key,"title":f"Original format {n}: {m['setting']}","score":score,**scored,"confidence":"high" if len(sources)>=5 else "medium","sources":sources,"source_urls":urls,"location":m.get("location",m["setting"]),"wardrobe":m["wardrobe"],"poses":["enter frame naturally","pause in profile","turn toward lens"],"shot_list":["wide establishing","medium movement","close detail"],"camera_placement":m["camera"],"edit_structure":m["edit"],"audio_direction":m["audio"],"hook":"Open on movement, then reveal the styling contrast.","cover":"Clean full-body frame with negative space.","caption":"A concise observation about the setting and silhouette.","originality_translation":"Reuse only the abstract camera and edit mechanic; change wording, styling combination, and finished concept.","risks":["confirm location permission","avoid recognizable bystanders"]}
        card["content_hash"]=canonical_card_hash(card); cards.append(card)
    if len(cards)!=3: raise ValueError("pipeline requires three rankable distinct mechanics")
    return cards

class DisabledPublisher:
    def capabilities(self): return []
    def publish(self,payload): raise PublishingDisabled("publishing is disabled")
class DisabledCollector:
    def capabilities(self): return []
    def collect(self,query): raise CollectionDisabled("live collection is disabled")
class FixtureAnalysisAdapter:
    def analyze(self,evidence): validate_evidence(evidence); return {"source_id":evidence["source_id"],"mechanics":evidence["mechanics"],"confidence":"fixture-authored"}
