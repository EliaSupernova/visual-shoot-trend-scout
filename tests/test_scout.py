import json, sys, tempfile, tomllib, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from scout.cli import DEFAULT_CONTEXT, main
from scout.core import CollectionDisabled, DisabledCollector, DisabledPublisher, FixtureAnalysisAdapter, PublishingDisabled, Repository, SchemaError, canonical_card_hash, metric_features, score_and_cards, score_opportunity, validate_card_shape, validate_context, validate_evidence
from scout.package import check_package
from scout.plugin import validate_plugin_source

PACKAGE=Path(__file__).parents[1]; FIXTURES=PACKAGE/"examples"/"synthetic-evidence.json"
class ScoutTests(unittest.TestCase):
    def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.db=self.root/"scout.db"
    def tearDown(self): self.tmp.cleanup()
    def fixtures(self): return json.loads(FIXTURES.read_text())
    def demo(self): self.assertEqual(0,main(["demo","--db",str(self.db),"--output",str(self.root/"output")]))

    def test_schema_rejects_malformed_dates_numbers_rights_and_mechanics(self):
        item=self.fixtures()[0]; self.assertEqual(item,validate_evidence(item)); self.assertIsNone(validate_evidence(self.fixtures()[-1])["metrics"]["views"])
        for mutation in ({"observed_at":"yesterday"},{"observed_at":"2026-08-01T12:00:00"},{"observed_at":"2026-08-01"},{"metrics":{"views":-1}},{"rights_status":"unknown"},{"mechanics":{"setting":"only"}},{"extra":"no"}):
            with self.subTest(mutation=mutation), self.assertRaises(SchemaError): validate_evidence({**item,**mutation})
        with self.assertRaises(SchemaError): validate_context({"id":"bad"})

    def test_release_metadata_is_consistent_v1(self):
        manifest=json.loads((PACKAGE/".codex-plugin"/"plugin.json").read_text()); project=tomllib.loads((PACKAGE/"pyproject.toml").read_text())
        self.assertEqual("1.0.0",manifest["version"]); self.assertEqual(manifest["version"],project["project"]["version"])
        self.assertIn("## 1.0.0 - 2026-08-03",(PACKAGE/"CHANGELOG.md").read_text())
        ignore=(PACKAGE/".gitignore").read_text(); self.assertIn("*.sqlite",ignore); self.assertNotIn("examples/",ignore)
        license_text=(PACKAGE/"LICENSE").read_text()
        self.assertGreaterEqual(len(license_text),10000)
        for marker in (*[f"{section}. " for section in range(1,10)],"END OF TERMS AND CONDITIONS"):
            self.assertIn(marker,license_text)

    def test_canonical_source_preserves_observations_without_inflating_source(self):
        repo=Repository(self.db); a=self.fixtures()[0]; b={**a,"id":"second-observation","observed_at":"2026-08-03T12:00:00Z","metrics":{"views":20000}}
        self.assertEqual(2,repo.ingest("demo-tenant",[a,b])["accepted"]); self.assertEqual(2,repo.count_evidence("demo-tenant")); self.assertEqual(1,repo.count_sources("demo-tenant"))
        conflict={**b,"id":"conflict","source_url":"synthetic://post/different"}; self.assertEqual(1,repo.ingest("demo-tenant",[conflict])["rejected"])
        alias={**b,"id":"alias","source_id":"different-source"}; self.assertEqual(1,repo.ingest("demo-tenant",[alias])["rejected"])

    def test_metric_minima_and_normalized_values(self):
        self.assertEqual({"relative":None,"velocity":None,"acceleration":None},metric_features([{"at":"2026-08-01T00:00:00Z","views":100}],[50]*9))
        actual=metric_features([{"at":"2026-08-01T00:00:00Z","views":100},{"at":"2026-08-01T06:00:00Z","views":160},{"at":"2026-08-01T12:00:00Z","views":280}],[100]*10)
        self.assertEqual({"relative":100,"velocity":12.5,"acceleration":25.0},actual)

    def test_scoring_weights_missing_caps_and_saturation(self):
        full={k:100 for k in ("relative","velocity","acceleration","recurrence","fit","shootability","novelty","evidence_freshness")}
        self.assertEqual(90.0,score_opportunity(full,10,3,2)["score"])
        partial={"relative":100,"velocity":None,"acceleration":None,"recurrence":80,"fit":50,"shootability":100,"novelty":100,"evidence_freshness":100}
        self.assertEqual(78.75,score_opportunity(partial,5,3,2)["score"])
        unrankable={**partial,"relative":None}; self.assertFalse(score_opportunity(unrankable,0,3,2)["rankable"])
        self.assertEqual(50,score_opportunity(full,0,2,2)["score"]); self.assertEqual(60,score_opportunity(full,0,3,1)["score"])

    def test_context_changes_ranking_and_boundary_filters(self):
        items=self.fixtures(); context=json.loads(DEFAULT_CONTEXT.read_text()); base=score_and_cards(items,context)
        changed={**context,"version":2,"boundaries":[*context["boundaries"],"studio"]}; revised=score_and_cards(items,changed)
        self.assertNotEqual([c["mechanic_key"] for c in base],[c["mechanic_key"] for c in revised]); self.assertTrue(all("bright studio" not in c["mechanic_key"] for c in revised)); self.assertTrue(all(c["context_version"]==2 for c in revised))

    def test_demo_is_deterministic_complete_and_tenant_scoped(self):
        self.demo(); repo=Repository(self.db); cards=repo.cards("demo-tenant"); self.assertEqual((50,50,3),(repo.count_evidence("demo-tenant"),repo.count_sources("demo-tenant"),len(cards))); self.assertEqual(3,len({c["mechanic_key"] for c in cards})); self.assertEqual([],repo.cards("other")); before=json.dumps(cards,sort_keys=True)
        main(["run","--db",str(self.db),"--tenant","demo-tenant"]); self.assertEqual(before,json.dumps(repo.cards("demo-tenant"),sort_keys=True)); text=(self.root/"output"/"report.md").read_text(); self.assertTrue(all(x in text for x in ("Components:","Caps:","Missing flags:","score version","Originality:","Sources:")))
        samples=json.loads((PACKAGE/"examples"/"sample-cards.json").read_text()); self.assertEqual(3,len(samples)); self.assertTrue(all(c["source_urls"] and c["components"] and c["originality_translation"] for c in samples))

    def test_workflow_hashes_transitions_invalidation_and_timestamps(self):
        self.demo(); repo=Repository(self.db); card=repo.cards("demo-tenant")[0]; repo.rate("demo-tenant",card["id"],"useful","shootable")
        with self.assertRaises(ValueError): repo.decide("demo-tenant",card["id"],"concept","approved","agent",card["content_hash"],"no")
        repo.decide("demo-tenant",card["id"],"concept","approved","human_reviewer",card["content_hash"],"approved concept")
        with self.assertRaises(ValueError): repo.decide("demo-tenant",card["id"],"concept","hold","human_reviewer",card["content_hash"],"invalid regression")
        with self.assertRaises(ValueError): repo.decide("demo-tenant",card["id"],"final_post","hold","human_reviewer",card["content_hash"],"asset absent")
        asset=repo.set_final_asset("demo-tenant",card["id"],"media","caption","account","schedule","disclosure"); repo.decide("demo-tenant",card["id"],"final_post","approved","human_reviewer",asset,"approved final")
        exported=repo.export("demo-tenant"); self.assertTrue(exported["ratings"][0]["card_hash"]==card["content_hash"] and exported["decisions"][0]["reason"] and exported["decisions"][0]["created_at"].endswith("Z")); self.assertEqual(6,len(json.loads(exported["final_assets"][0]["payload"])))
        cards=repo.cards("demo-tenant"); cards[0]={**cards[0],"title":"mutated"}; cards[0]["content_hash"]=canonical_card_hash(cards[0]); repo.replace_cards("demo-tenant",cards); cleared=repo.export("demo-tenant"); self.assertEqual(([],[],[]),(cleared["ratings"],cleared["decisions"],cleared["final_assets"]))
        with self.assertRaises(ValueError): repo.set_final_asset("other","card-1","a","b","c","d","e")

    def test_cli_final_asset_makes_final_decision_achievable(self):
        self.demo(); repo=Repository(self.db); card=repo.cards("demo-tenant")[0]; repo.decide("demo-tenant",card["id"],"concept","approved","human_reviewer",card["content_hash"],"ok")
        self.assertEqual(0,main(["final-asset","--db",str(self.db),"--tenant","demo-tenant","--card",card["id"],"--media","m","--caption","c","--account","a","--schedule","s","--disclosure","d"]))
        asset=repo.export("demo-tenant")["final_assets"][0]["content_hash"]; self.assertEqual(0,main(["decide","--db",str(self.db),"--tenant","demo-tenant","--card",card["id"],"--stage","final_post","--state","approved","--actor","human_reviewer","--hash",asset,"--reason","ready"]))

    def test_final_asset_rejects_empty_raw_values_and_blocks_final_decision(self):
        self.demo(); repo=Repository(self.db); card=repo.cards("demo-tenant")[0]; repo.decide("demo-tenant",card["id"],"concept","approved","human_reviewer",card["content_hash"],"ok")
        for bad in ("", "   ", None, 3):
            with self.subTest(bad=bad), self.assertRaises(ValueError): repo.set_final_asset("demo-tenant",card["id"],bad,"caption","account","schedule","disclosure")
        with self.assertRaises(ValueError): main(["final-asset","--db",str(self.db),"--tenant","demo-tenant","--card",card["id"],"--media","","--caption","c","--account","a","--schedule","s","--disclosure","d"])
        with self.assertRaises(ValueError): repo.decide("demo-tenant",card["id"],"final_post","approved","human_reviewer",card["content_hash"],"blocked")

    def test_card_validator_matches_schema_constraints_and_sample_hashes(self):
        card=json.loads((PACKAGE/"examples"/"sample-cards.json").read_text())[0]; self.assertEqual(card,validate_card_shape(card)); self.assertEqual(card["content_hash"],canonical_card_hash(card))
        mutations=({"version":0},{"context_version":0},{"poses":[]},{"shot_list":[]},{"camera_placement":" "},{"score":101},{"score":"high"},{"sources":[]},{"unexpected":True})
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(SchemaError): validate_card_shape({**card,**mutation})

    def test_tenant_isolation_across_all_records_and_export(self):
        self.demo(); repo=Repository(self.db); card=repo.cards("demo-tenant")[0]; repo.rate("demo-tenant",card["id"],"useful","yes"); repo.decide("demo-tenant",card["id"],"concept","approved","human_reviewer",card["content_hash"],"yes"); repo.set_final_asset("demo-tenant",card["id"],"m","c","a","s","d")
        other=repo.export("other"); self.assertEqual("other",other["tenant_id"]); self.assertTrue(all(other[k]==[] for k in ("evidence","cards","ratings","decisions","final_assets")))

    def test_disabled_adapters_and_fixture_analysis(self):
        self.assertEqual([],DisabledPublisher().capabilities()); self.assertEqual([],DisabledCollector().capabilities())
        with self.assertRaises(PublishingDisabled): DisabledPublisher().publish({})
        with self.assertRaises(CollectionDisabled): DisabledCollector().collect({})
        self.assertEqual("fixture-authored",FixtureAnalysisAdapter().analyze(self.fixtures()[0])["confidence"])

    def test_package_checker_fails_every_forbidden_path_or_content(self):
        self.assertEqual([],check_package(PACKAGE))
        cases=[("output/private.db","x"),("scout/__pycache__/x.pyc","x"),("docs/arbitrary.exe","x"),("docs/nested/rogue.md","x"),("examples/media.mp4","x"),("README.md","api_"+"key='not-real'"),("USE.md","https://"+"instagram.com/real"),("THIRD_PARTY.md","private-person-"+"example")]
        for rel,content in cases:
            with self.subTest(rel=rel):
                root=self.root/rel.replace("/","-"); path=root/rel; path.parent.mkdir(parents=True,exist_ok=True); path.write_text(content); self.assertTrue(check_package(root))

    def test_reverse_order_and_timezone_latest_are_deterministic(self):
        items=self.fixtures(); context=json.loads(DEFAULT_CONTEXT.read_text()); a=items[0]; newer={**a,"id":"later-snapshot","observed_at":"2026-08-03T10:00:00-07:00","metrics":{"views":30000}}; earlier={**a,"id":"earlier-snapshot","observed_at":"2026-08-03T16:00:00Z","metrics":{"views":20000}}
        expanded=items+[newer,earlier]; forward=score_and_cards(expanded,context); reverse=score_and_cards(list(reversed(expanded)),context); self.assertEqual(json.dumps(forward,sort_keys=True),json.dumps(reverse,sort_keys=True))

    def test_scoring_seam_rejects_restricted_and_mechanic_mutation(self):
        items=self.fixtures(); context=json.loads(DEFAULT_CONTEXT.read_text()); restricted={**items[0],"rights_status":"restricted"}
        with self.assertRaises(SchemaError): score_and_cards([restricted,*items[1:]],context)
        mutation={**items[0],"id":"mutation","observed_at":"2026-08-03T12:00:00Z","mechanics":{**items[0]["mechanics"],"camera":"changed"}}
        with self.assertRaises(SchemaError): score_and_cards([*items,mutation],context)

    def test_package_root_inventory_and_secret_probes(self):
        self.assertTrue(check_package(self.root/"missing")); empty=self.root/"empty"; empty.mkdir(); self.assertTrue(check_package(empty)); file=self.root/"file"; file.write_text("x"); self.assertTrue(check_package(file))
        for secret in ("pass"+"word='not-real'","Authorization: "+"Bearer not-real","github_"+"token='not-real'"):
            root=self.root/str(abs(hash(secret))); root.mkdir(); (root/"README.md").write_text(secret); self.assertTrue(any("forbidden content" in e for e in check_package(root)))

    def test_plugin_manifest_and_skill_discoverability_contract(self):
        manifest=json.loads((PACKAGE/".codex-plugin"/"plugin.json").read_text()); errors,skills=validate_plugin_source(PACKAGE); self.assertEqual(([],5),(errors,len(skills)))
        def source(name="visual-shoot-trend-scout"):
            root=self.root/name; (root/".codex-plugin").mkdir(parents=True); (root/".codex-plugin"/"plugin.json").write_text(json.dumps(manifest))
            (root/"pyproject.toml").write_text('[project]\nname = "visual-shoot-trend-scout"\nversion = "1.0.0"\n')
            for skill in ("generate-shoot-cards","ingest-permitted-evidence","review-shoot-cards","run-synthetic-demo","validate-package"):
                folder=root/"skills"/skill; folder.mkdir(parents=True); (folder/"SKILL.md").write_text(f"---\nname: {skill}\ndescription: Safe generic skill\n---\n# Skill\n")
            return root
        self.assertEqual([],validate_plugin_source(source())[0])
        mismatch=source("visual-shoot-trend-scout-version-mismatch"); (mismatch/"pyproject.toml").write_text('[project]\nname = "visual-shoot-trend-scout"\nversion = "0.9.0"\n'); self.assertTrue(any("version mismatch" in e for e in validate_plugin_source(mismatch)[0]))
        mutations=[("unknown","unknown fields",lambda m:m.update({"mystery":1})),("wrong name","wrong name",lambda m:m.update({"name":"wrong"})),("semver","bad semver",lambda m:m.update({"version":"one"})),("author","author.name",lambda m:m.update({"author":{}})),("skills","skills must",lambda m:m.update({"skills":"skills"})),("keywords-empty","keywords",lambda m:m.update({"keywords":[]})),("keywords-type","keywords",lambda m:m.update({"keywords":[3]})),("interface","interface.displayName",lambda m:m.update({"interface":{}})),("interface-unknown","unknown interface fields",lambda m:m["interface"].update({"mystery":1})),("default-prompt-ambiguity","unknown interface fields",lambda m:m["interface"].update({"default_prompt":["wrong key"]})),("prompt-empty","bad defaultPrompt",lambda m:m["interface"].update({"defaultPrompt":[]})),("prompt-many","bad defaultPrompt",lambda m:m["interface"].update({"defaultPrompt":["a","b","c","d"]})),("prompt-long","bad defaultPrompt",lambda m:m["interface"].update({"defaultPrompt":["x"*129]})),("capabilities","bad capabilities",lambda m:m["interface"].update({"capabilities":["Network"]}))]
        for label,expected,mutate in mutations:
            with self.subTest(label=label):
                root=source(f"visual-shoot-trend-scout-{label.replace(' ','-')}"); data=json.loads(json.dumps(manifest)); mutate(data); (root/".codex-plugin"/"plugin.json").write_text(json.dumps(data)); self.assertTrue(any(expected in error for error in validate_plugin_source(root)[0]))
        missing=self.root/"visual-shoot-trend-scout-missing"; missing.mkdir(); self.assertIn("plugin manifest missing",validate_plugin_source(missing)[0])
        malformed=source("visual-shoot-trend-scout-malformed"); (malformed/".codex-plugin"/"plugin.json").write_text("{"); self.assertTrue(validate_plugin_source(malformed)[0])
        nonobject=source("visual-shoot-trend-scout-nonobject"); (nonobject/".codex-plugin"/"plugin.json").write_text("[]"); self.assertTrue(validate_plugin_source(nonobject)[0])
        bad_skill=source("visual-shoot-trend-scout-bad-skill"); (bad_skill/"skills"/"generate-shoot-cards"/"SKILL.md").write_text("---\nname: wrong\ndescription:\n---\n"); self.assertTrue(validate_plugin_source(bad_skill)[0])
        generic_private_skill=source("visual-shoot-trend-scout-private-skill"); (generic_private_skill/"skills"/"generate-shoot-cards"/"SKILL.md").write_text("---\nname: generate-shoot-cards\ndescription: Safe\n---\nprivate-person-"+"example"); self.assertTrue(any("forbidden private" in e for e in validate_plugin_source(generic_private_skill)[0]))

    def test_package_rejects_private_user_and_machine_specific_paths(self):
        examples=["/"+"Users/example-user/project", "/"+"home/example-user/project", "C:\\Us"+"ers\\example-user\\project", "/tmp/."+"codex/skills/tool"]
        for index,value in enumerate(examples):
            with self.subTest(value=value):
                root=self.root/f"portable-{index}"; root.mkdir(); (root/"README.md").write_text(value); errors=check_package(root); self.assertTrue(any("machine-specific/private path" in error for error in errors))
        marker_root=self.root/"generic-marker"; marker_root.mkdir(); (marker_root/"README.md").write_text("private-person-"+"example"); self.assertTrue(any("forbidden content" in error for error in check_package(marker_root)))

    def test_hash_spoof_and_tenant_card_write_are_rejected(self):
        self.demo(); repo=Repository(self.db); cards=repo.cards("demo-tenant"); spoof=[{**cards[0],"title":"changed"},*cards[1:]]
        with self.assertRaises(ValueError): repo.replace_cards("demo-tenant",spoof)
        crossed=[{**cards[0],"tenant_id":"other"},*cards[1:]]; crossed[0]["content_hash"]=canonical_card_hash(crossed[0])
        with self.assertRaises(ValueError): repo.replace_cards("demo-tenant",crossed)

    def test_no_match_context_is_explicitly_unrankable(self):
        context=json.loads(DEFAULT_CONTEXT.read_text()); context={**context,"brand_world":["no-match"]}
        with self.assertRaisesRegex(ValueError,"three rankable"): score_and_cards(self.fixtures(),context)

if __name__=="__main__": unittest.main()
