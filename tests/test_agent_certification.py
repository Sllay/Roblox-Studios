"""R19 offline process-isolated handoff benchmark; not independent LLM certification."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PROJECT="light-in-the-abyss"
sys.path.insert(0,str(ROOT/"tools"))
import deploy
import capabilities as registry

class AgentCertificationTests(unittest.TestCase):
    def call(self, script, *args, data=None, code=0):
        result=subprocess.run([sys.executable,str(ROOT/"tools"/script),*args],
                              cwd=ROOT,input=None if data is None else json.dumps(data),
                              text=True,capture_output=True,timeout=60)
        self.assertEqual(result.returncode,code,result.stdout+result.stderr)
        return json.loads(result.stdout)
    def test_discovery_without_capability_id(self):
        for intent,expected in (("validar workspace","project.workspace"),
                                ("criar um riacho","hydrology.solve"),
                                ("buscar uma árvore","asset.visual")):
            with self.subTest(intent=intent):
                result=self.call("agent_gateway.py","discover","-",data={"project":PROJECT,"intent":intent})
                self.assertEqual(result["matches"][0]["id"],expected)
                self.assertFalse(result["executionAuthorized"])
    def test_independent_process_handoff(self):
        intent="validar workspace"
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"context.json"
            context=self.call("project_context.py","build","--project",PROJECT,"--intent",intent)
            path.write_text(json.dumps(context),encoding="utf-8")
            self.assertTrue(self.call("project_context.py","verify",str(path))["verified"])
            packet=json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(packet["remoteMutationAuthorized"])
            selected=packet["capabilities"]["matches"][0]["id"]
            plan=self.call("agent_gateway.py","plan","-",data={"schemaVersion":1,"project":PROJECT,
                "intent":intent,"capabilityId":selected,"arguments":{"operation":"validate"}})
            receipt=self.call("agent_gateway.py","execute","-",data=plan)
            self.assertEqual(receipt["status"],"observed")
            self.assertEqual(receipt["planDigest"],plan["planDigest"])
            self.assertFalse(receipt["remoteMutationAuthorized"])
    def test_staging_identity_local_and_separate_production(self):
        games,targets=deploy.load_all()
        state=json.loads((ROOT/"games/maps"/PROJECT/"WORLD_STATE.json").read_text(encoding="utf-8"))
        # 2026-12-27: Badking transferred the Abyss staging Place to
        # slime-io (full replacement). Abyss staging is now unconfigured;
        # its WORLD_STATE deployment block is historical evidence only.
        with self.assertRaises(deploy.WorkspaceError):
            deploy.resolve(games,targets,PROJECT,"main","staging")
        target=deploy.resolve(games,targets,"slime-io","main","staging")
        for key in ("universeId","placeId"):
            self.assertEqual(target[key],str(state["deployment"]["staging"][key]))
        self.assertTrue(target["fullPlaceBuildAuthoritative"])
        deployment=state["deployment"]
        self.assertIs(deployment["authorized"],False)
        # A previous staging publication is historical evidence, not current
        # authorization or proof that the current engineering candidate shipped.
        staging=deployment["staging"]
        preview=staging.get("rc01",{})
        self.assertIs(deployment["published"],preview.get("published",False))
        self.assertIs(preview.get("remoteMutationAuthorized",False),False)
        if deployment["published"]:
            self.assertIs(preview["published"],True)
            self.assertIs(preview["requested"],True)
            self.assertEqual(preview["scope"],"test_preview_only")
            self.assertEqual(preview["baselineStatus"],"verified_remote_v1")
            self.assertGreater(staging["version"],preview["baselineVersion"])
            for key in ("baselineRun","publicationRun"):
                self.assertIs(type(preview[key]),int)
                self.assertGreater(preview[key],0)
            self.assertNotEqual(preview["baselineRun"],preview["publicationRun"])
            for key in ("baselineDigest","publicationDigest"):
                self.assertRegex(preview[key],r"^[0-9a-f]{64}$")
        else:
            self.assertIs(deployment["published"],False)
        for key in ("universeId","placeId","version"):
            self.assertIsNone(deployment["production"][key])
        with self.assertRaises(deploy.WorkspaceError):
            deploy.resolve(games,targets,PROJECT,"main","production")
    def test_reuse_review_and_writer_negative(self):
        rows=registry.load_v2()
        gap=registry.gap_review(rows,"criar um riacho",PROJECT)
        self.assertEqual(gap["decision"],"review_reuse_or_extend")
        plan=self.call("agent_gateway.py","plan","-",data={"schemaVersion":1,"project":PROJECT,
            "intent":"pintar terreno","capabilityId":"terrain.paint","arguments":{"operation":"apply","confirmStaging":True},
            "effects":["terrain.material"]},code=3)
        self.assertFalse(plan["dispatchAllowed"])
        self.assertFalse(plan["remoteMutationAuthorized"])
        self.assertEqual(self.call("agent_gateway.py","execute","-",data=plan,code=3)["status"],"blocked")
if __name__=="__main__":unittest.main()
