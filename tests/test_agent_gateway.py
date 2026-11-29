"""Gateway contract and fail-closed regression. No Roblox requests or writes."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import agent_gateway as g
import capabilities as registry

PROJECT="light-in-the-abyss"
def req(id="project.workspace",intent="validar workspace",args=None,**more):
    return {"schemaVersion":1,"project":PROJECT,"intent":intent,"capabilityId":id,"arguments":args if args is not None else {"operation":"validate"},**more}

class AgentGatewayTests(unittest.TestCase):
    def test_workspace_end_to_end(self):
        p=g.plan_request(req())
        self.assertEqual(p["status"],"ready")
        self.assertTrue(p["dispatchAllowed"])
        self.assertFalse(p["remoteMutationAuthorized"])
        r=g.execute_plan(p)
        self.assertEqual(r["status"],"observed")
        self.assertEqual(r["result"]["manifest"]["slug"],PROJECT)
        self.assertEqual(r["planDigest"],p["planDigest"])
        self.assertEqual(r["receiptDigest"],g.digest({k:v for k,v in r.items() if k!="receiptDigest"}))
    def test_determinism(self):
        self.assertEqual(g.plan_request(req()),g.plan_request(req()))
    def test_discover_transport(self):
        r=g.handle({"schemaVersion":1,"method":"discover","params":{"project":PROJECT,"intent":"criar um riacho"}})
        self.assertEqual(r["matches"][0]["id"],"hydrology.solve")
    def test_registry_adapter(self):
        p=g.plan_request(req("agent.capability_registry","descobrir ferramenta",{"intent":"buscar uma árvore"}))
        self.assertEqual(g.execute_plan(p)["result"]["matches"][0]["id"],"asset.visual")
    def test_no_automatic_dependency_execution(self):
        original=g.evidence_json
        def without_baseline(relative):
            if str(relative).endswith('/docs/sync/main/staging.json'):
                raise g.Unavailable('test fixture: missing baseline')
            return original(relative)
        with patch.object(g,'evidence_json',side_effect=without_baseline):
            r=req("scene.query","consultar cena",{"game":PROJECT,"place":"main","environment":"staging"})
            p=g.plan_request(r)
            self.assertEqual(p["status"],"blocked")
            self.assertIn("scene.sync",p["dependencyOrder"])
            self.assertTrue(any(x.startswith("missing_prerequisite:") for x in p["blockers"]))
            self.assertEqual(g.execute_plan(p)["status"],"blocked")
    def test_planned_blocked(self):
        p=g.plan_request(req("terrain.volume_sculpt","escavar caverna",{}))
        self.assertIn("planned",p["blockers"])
        self.assertFalse(p["dispatchAllowed"])
        self.assertEqual(g.execute_plan(p)["status"],"blocked")
    def test_hydrology_manual_adapter_blocked(self):
        p=g.plan_request(req("hydrology.solve","criar um riacho",{}))
        self.assertNotIn("planned",p["blockers"])
        self.assertIn("no_reviewed_gateway_adapter",p["blockers"])
        self.assertFalse(p["dispatchAllowed"])
        self.assertFalse(p["remoteMutationAuthorized"])
        self.assertEqual(g.execute_plan(p)["status"],"blocked")
    def test_writer_blocked(self):
        p=g.plan_request(req("terrain.paint","pintar terreno",{"operation":"apply","confirmStaging":True},effects=["terrain.material"]))
        self.assertIn("non_readonly_operation",p["blockers"])
        self.assertIn("dependency_scope_review:quality.gate",p["blockers"])
        self.assertEqual(g.execute_plan(p)["status"],"blocked")
    def test_mismatched_selection(self):
        p=g.plan_request(req("project.workspace","zzzzxyzz",{"operation":"validate"}))
        self.assertFalse(p["dispatchAllowed"])
        self.assertIn("capability_does_not_match_intent_or_effects",p["blockers"])
    def test_build_not_supported(self):
        with self.assertRaises(ValueError):
            g.plan_request(req(args={"operation":"build"}))
    def test_unknown_arguments_and_command_injection(self):
        for args in ({"operation":"validate","command":"sh"}, {"operation":"validate; echo bad"}, {"operation":True}):
            with self.assertRaises(ValueError):
                g.plan_request(req(args=args))
    def test_unknown_capability_and_project(self):
        with self.assertRaises(ValueError):
            g.plan_request(req("not.a.capability"))
        r=req()
        r["project"]="../mapa-principal"
        with self.assertRaises(ValueError):
            g.plan_request(r)
    def test_cross_project_and_pack_path(self):
        r=req("asset.visual","buscar árvore",{"game":"mapa-principal","pack":"1","query":"tree"})
        with self.assertRaises(ValueError):
            g.plan_request(r)
        r["arguments"]["game"]=PROJECT
        r["arguments"]["pack"]="../secret"
        with self.assertRaises(ValueError):
            g.plan_request(r)
    def test_missing_visual_evidence(self):
        p=g.plan_request(req("asset.visual","buscar árvore",{"game":PROJECT,"pack":"9999999999999999999999999999","query":"tree"}))
        self.assertEqual(p["status"],"blocked")
        self.assertTrue(any(x.startswith("missing_prerequisite:") for x in p["blockers"]))
    def test_visual_adapter_with_fixture(self):
        fixture={"schemaVersion":1,"packAssetId":"123","sourceRun":"fixture","reviews":[]}
        args={"game":PROJECT,"pack":"123","query":"tree"}
        with patch.object(g,"evidence_json",side_effect=[(g.workspace.load_games()[PROJECT],{"path":"manifest","sha256":"a"}),(fixture,{"path":"fixture","sha256":"b"})]):
            p,local=g.build_plan(req("asset.visual","buscar árvore",args))
        self.assertEqual(p["status"],"ready")
        self.assertEqual(g.dispatch("asset.visual",args,local,PROJECT)["results"],[])
    def test_scene_query_reuses_original_filter(self):
        data={"loadedVersion":1,"stateDigest":"fixture","records":{"a":{"name":"Tree","class":"Model","service":"Workspace","path":["Tree"]},"b":{"name":"Rock","class":"Part","service":"Workspace","path":["Rock"]}}}
        r=g.dispatch("scene.query",{"name":"tree"},data,PROJECT)
        self.assertEqual(r["count"],1)
        self.assertEqual(r["results"][0]["key"],"a")
    def test_tampered_plan_even_with_rehashed_digest(self):
        p=g.plan_request(req())
        p["remoteMutationAuthorized"]=True
        p["planDigest"]=g.digest({k:v for k,v in p.items() if k!="planDigest"})
        with self.assertRaises(ValueError):
            g.execute_plan(p)
    def test_stale_plan(self):
        p=g.plan_request(req())
        p["evidence"][0]["sha256"]="bad"
        with self.assertRaises(ValueError):
            g.execute_plan(p)
    def test_registry_binding_mismatch(self):
        rows=copy.deepcopy(registry.load_v2())
        row=next(r for r in rows if r["id"]=="terrain.paint")
        row["contract"]["binding"]="gateway_readonly"
        with self.assertRaises(ValueError):
            g.assert_adapter_registry(rows)
    def test_schema_rejects_writer_binding(self):
        data=registry.read_json(ROOT/"tools/capabilities.json")
        row=next(r for r in data["capabilities"] if r["id"]=="terrain.paint")
        row["contract"]["binding"]="gateway_readonly"
        with self.assertRaises(ValueError):
            registry.validate_registry(data)
    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            g.decode(b'{"project":"a","project":"b"}')
    def test_unknown_transport_method(self):
        with self.assertRaises(ValueError):
            g.handle({"schemaVersion":1,"method":"shell","params":{}})
    def test_cli_roundtrip(self):
        command=[sys.executable,str(ROOT/"tools/agent_gateway.py")]
        def call(method,data):
            p=subprocess.run(command+[method,"-"],input=json.dumps(data),text=True,capture_output=True,check=True)
            return json.loads(p.stdout)
        plan=call("plan",req())
        receipt=call("execute",plan)
        self.assertEqual(receipt["status"],"observed")
        self.assertFalse(receipt["remoteMutationAuthorized"])

if __name__=="__main__":
    unittest.main()
