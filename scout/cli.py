import argparse, json, os, subprocess, sys, tempfile
from pathlib import Path
from .core import DisabledCollector, DisabledPublisher, Repository, score_and_cards, validate_card_shape, validate_context, validate_evidence
from .package import check_package
from .plugin import validate_plugin_source

ROOT=Path(__file__).resolve().parents[1]; DEFAULT_CONTEXT=ROOT/"examples"/"generic-creator-context.json"
def load_json(path): return json.loads(Path(path).read_text())
def fixtures(): return load_json(ROOT/"examples"/"synthetic-evidence.json")
def load_context(path): return validate_context(load_json(path))
def report(cards):
    lines=["# Visual Shoot-Trend Scout — Synthetic Demo","","All evidence is synthetic. No live collection or publishing occurred.",""]
    for c in cards:
        lines += [f"## {c['title']}",f"Card: {c['id']} v{c['version']} | hash `{c['content_hash']}`",f"Score: {c['score']} | score version {c['score_version']} | confidence {c['confidence']}",f"Components: `{json.dumps(c['components'],sort_keys=True)}`",f"Caps: {', '.join(c['caps']) or 'none'}",f"Missing flags: {', '.join(c['missing_flags']) or 'none'}",f"Sources: {', '.join(c['source_urls'])}",f"Location: {c['location']}",f"Wardrobe: {c['wardrobe']}",f"Poses: {', '.join(c['poses'])}",f"Shot list: {', '.join(c['shot_list'])}",f"Camera: {c['camera_placement']}",f"Edit: {c['edit_structure']}",f"Audio: {c['audio_direction']}",f"Hook: {c['hook']}",f"Cover: {c['cover']}",f"Caption: {c['caption']}",f"Originality: {c['originality_translation']}",f"Risks: {', '.join(c['risks'])}",""]
    return "\n".join(lines)
def write_report(repo,tenant,output):
    out=Path(output); out.mkdir(parents=True,exist_ok=True); cards=repo.cards(tenant); (out/"report.md").write_text(report(cards)); (out/"cards.json").write_text(json.dumps(cards,indent=2))
def run_demo(db,output,tenant="demo-tenant",context_path=DEFAULT_CONTEXT):
    repo=Repository(db); result=repo.ingest(tenant,fixtures()); repo.replace_cards(tenant,score_and_cards(repo.evidence(tenant),load_context(context_path))); write_report(repo,tenant,output)
    summary={**result,"observations":repo.count_evidence(tenant),"sources":repo.count_sources(tenant),"cards":len(repo.cards(tenant)),"collector_capabilities":DisabledCollector().capabilities(),"publisher_capabilities":DisabledPublisher().capabilities()}; print(json.dumps(summary)); return summary
def validate_all():
    try:
        for schema_path in sorted((ROOT/"schemas").glob("*.json")):
            schema=load_json(schema_path)
            if schema.get("$schema")!="https://json-schema.org/draft/2020-12/schema" or schema.get("type")!="object" or not isinstance(schema.get("required"),list) or not isinstance(schema.get("properties"),dict): raise ValueError(f"invalid schema meta-structure: {schema_path.name}")
        for item in fixtures(): validate_evidence(item)
        validate_context(load_json(DEFAULT_CONTEXT))
        sample_cards=load_json(ROOT/"examples"/"sample-cards.json")
        for card in sample_cards:
            validate_card_shape(card)
            from .core import canonical_card_hash
            if card["content_hash"]!=canonical_card_hash(card): raise ValueError(f"sample card hash mismatch: {card['id']}")
        sample_report=(ROOT/"examples"/"sample-report.md").read_text()
        if not sample_report.startswith("# Visual Shoot-Trend Scout") or any(card["id"] not in sample_report for card in sample_cards) or sample_cards[0]["content_hash"] not in sample_report: raise ValueError("sample report/card mismatch")
        config=load_json(ROOT/"examples"/"config.json")
        if config.get("fixture_only") is not True or any(config.get(k,{}).get("enabled") for k in ("collector","external_analysis","publisher")): raise ValueError("unsafe example config")
    except (ValueError,json.JSONDecodeError) as exc:
        print(json.dumps({"schema_examples":"failed","error":str(exc)})); return 1
    plugin_errors,skills=validate_plugin_source(ROOT)
    if plugin_errors:
        print(json.dumps({"plugin_manifest":"failed","errors":plugin_errors})); return 1
    env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}; tests=subprocess.run([sys.executable,"-m","unittest","discover","-s",str(ROOT/"tests"),"-v"],cwd=ROOT,env=env)
    if tests.returncode: return 1
    with tempfile.TemporaryDirectory(prefix="visual-scout-validation-") as tmp:
        base=Path(tmp); summary=run_demo(base/"scout.db",base/"output"); cards=load_json(base/"output"/"cards.json"); text=(base/"output"/"report.md").read_text()
        complete=summary["observations"]==50 and summary["sources"]==50 and len(cards)==3 and len({c["mechanic_key"] for c in cards})==3 and all(k in text for k in ("Components:","Originality:","Sources:")) and not summary["collector_capabilities"] and not summary["publisher_capabilities"]
        errors=check_package(ROOT); result={"tests":"passed","schemas_and_examples":"passed","plugin_manifest":"passed","skill_count":len(skills),"install_state":"source_validated_not_globally_installed","fixtures":summary["observations"],"sources":summary["sources"],"cards":len(cards),"distinct_mechanics":len({c["mechanic_key"] for c in cards}),"report_complete":complete,"package_errors":errors,"disabled_capabilities":True,"known_external_limitations":["live collection disabled","external model analysis disabled","publishing disabled","platform rights require later review"]}; print(json.dumps(result,sort_keys=True)); return 0 if complete and not errors else 1
def main(argv=None):
    p=argparse.ArgumentParser(prog="scout"); sub=p.add_subparsers(dest="cmd",required=True)
    for name in ("init","ingest","run","report","demo"):
        q=sub.add_parser(name); q.add_argument("--db",required=True); q.add_argument("--tenant",default="demo-tenant")
        if name in ("run","demo"): q.add_argument("--context",default=str(DEFAULT_CONTEXT))
        if name in ("report","demo"): q.add_argument("--output",required=True)
        if name=="ingest": q.add_argument("--file",required=True)
    q=sub.add_parser("rate"); q.add_argument("--db",required=True); q.add_argument("--tenant",required=True); q.add_argument("--card",required=True); q.add_argument("--value",required=True); q.add_argument("--reason",required=True)
    q=sub.add_parser("final-asset"); q.add_argument("--db",required=True); q.add_argument("--tenant",required=True); q.add_argument("--card",required=True); q.add_argument("--media",required=True); q.add_argument("--caption",required=True); q.add_argument("--account",required=True); q.add_argument("--schedule",required=True); q.add_argument("--disclosure",required=True)
    q=sub.add_parser("decide"); q.add_argument("--db",required=True); q.add_argument("--tenant",required=True); q.add_argument("--card",required=True); q.add_argument("--stage",required=True); q.add_argument("--state",required=True); q.add_argument("--actor",required=True); q.add_argument("--hash",required=True); q.add_argument("--reason",required=True)
    q=sub.add_parser("package-check"); q.add_argument("--root",default=str(ROOT)); sub.add_parser("validate")
    a=p.parse_args(argv)
    if a.cmd=="validate": return validate_all()
    if a.cmd=="package-check": errors=check_package(a.root); print(json.dumps({"package":"clean" if not errors else "failed","errors":errors})); return int(bool(errors))
    repo=Repository(a.db)
    if a.cmd=="init": return 0
    if a.cmd=="ingest": print(json.dumps(repo.ingest(a.tenant,load_json(a.file)))); return 0
    if a.cmd=="run": repo.replace_cards(a.tenant,score_and_cards(repo.evidence(a.tenant),load_context(a.context))); return 0
    if a.cmd=="report": write_report(repo,a.tenant,a.output); return 0
    if a.cmd=="rate": repo.rate(a.tenant,a.card,a.value,a.reason); return 0
    if a.cmd=="final-asset": print(repo.set_final_asset(a.tenant,a.card,a.media,a.caption,a.account,a.schedule,a.disclosure)); return 0
    if a.cmd=="decide": repo.decide(a.tenant,a.card,a.stage,a.state,a.actor,a.hash,a.reason); return 0
    if a.cmd=="demo": run_demo(a.db,a.output,a.tenant,a.context); return 0
if __name__=="__main__": raise SystemExit(main())
