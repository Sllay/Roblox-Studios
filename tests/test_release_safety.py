"""R18 offline release integrity and non-authorizing gates."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import deploy
import release_safety as R
from spatial_core import canonical,digest
from world_repository import file_digest

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.commit="a"*40
        self.candidate=self.root/"candidate.rbxlx"
        self.candidate.write_bytes(b'<roblox version="4"><Item class="Folder" referent="0"/></roblox>')
        self.second=self.root/"second.rbxlx";self.second.write_bytes(self.candidate.read_bytes())
        build=R.validate_build(self.candidate,self.second,self.commit,"Rojo 7.7.1")
        rollback=R.rehearsal(self.root,self.candidate,self.commit)
        for name,data in (("build.json",build),("rollback.json",rollback)):
            (self.root/name).write_bytes(canonical(data)+b"\n")
        m=R.proof({"schemaVersion":1,"project":R.GAME,"place":R.PLACE,"sourceCommit":self.commit,
                   "files":[{"path":n,**R.file_record(self.root/n)} for n in ("build.json","candidate.rbxlx","rollback.json","rollback-rehearsal.zip")],
                   "remoteMutationAuthorized":False})
        (self.root/"manifest.json").write_bytes(canonical(m)+b"\n")
        self.games,self.targets=deploy.load_all()
    def test_reproduce_and_restore(self):
        _,b,r=R.verify_bundle(self.root)
        self.assertTrue(b["byteIdentical"])
        self.assertTrue(r["restoredBoth"])
        self.assertFalse(r["remoteRollbackVerified"])
        self.second.write_bytes(b"different")
        with self.assertRaises(ValueError):R.validate_build(self.candidate,self.second,self.commit,"Rojo 7.7.1")
    def test_tamper(self):
        self.candidate.write_bytes(b"changed")
        with self.assertRaises(ValueError):R.verify_bundle(self.root)
    def test_hashes_do_not_grant_authority(self):
        absent=copy.deepcopy(self.targets)
        absent[R.GAME]["environments"]["staging"]={"universeId":None,"placeIds":{"main":None}}
        result=R.plan(self.root,"staging",self.games,absent)
        self.assertIn("target_not_provisioned",result["blockers"])
        self.assertFalse(result["remoteMutationAuthorized"])
        targets=copy.deepcopy(self.targets)
        targets[R.GAME]["environments"]["staging"]={"universeId":"111","placeIds":{"main":"222"}}
        r=R.plan(self.root,"staging",self.games,targets)
        self.assertEqual(r["status"],"blocked")
        self.assertIn("complete_remote_rollback_source",r["blockers"])
        self.assertIn("full_place_authority_not_established",r["blockers"])
        fake=R.proof({"schemaVersion":1,"target":r["target"],"loadedVersion":1,"stateDigest":"b"*64,
                      "coverage":"structural_only","remoteMutationAuthorized":False})
        result=R.plan(self.root,"staging",self.games,targets,fake)
        self.assertFalse(result["remoteMutationAuthorized"])
        self.assertIn("independent_current_baseline",result["blockers"])
    def test_production_separate(self):
        r=R.plan(self.root,"production",self.games,self.targets)
        self.assertIn("engine_and_client_certification",r["blockers"])
        self.assertIn("production_authorization",r["blockers"])
    def test_commerce_domains(self):
        q={"schemaVersion":1,"project":R.GAME,"environment":"staging","action":"read_analytics","objectId":None,"currency":None,"maxSpend":0}
        r=R.commerce(q,self.games,self.targets)
        self.assertEqual(r["permissionDomain"],"analytics.read")
        self.assertFalse(r["spendAuthorized"])
        q["action"]="create_ad_campaign"
        with self.assertRaises(ValueError):R.commerce(q,self.games,self.targets)
        q.update(currency="Robux",maxSpend=10)
        r=R.commerce(q,self.games,self.targets)
        self.assertEqual(r["permissionDomain"],"advertising.spend")
        self.assertIn("separate_budget_approval_required",r["blockers"])
        self.assertFalse(r["remoteMutationAuthorized"])
    def test_legacy_full_writer_cannot_bypass(self):
        t={"game":R.GAME,"place":"main","environment":"staging","fullPlaceBuildAuthoritative":True}
        with patch.object(deploy,"request_json",side_effect=AssertionError("Network called")):
            with self.assertRaisesRegex(WorkspaceError,"R18"):
                deploy.publish(t,"unused")
from workspace import WorkspaceError
if __name__=="__main__":unittest.main()
