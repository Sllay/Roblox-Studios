"""CAS, version history, cross-store transport, isolated restoration, and journal backup."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from world_repository import Store,safe_path,validate_manifest
from agent_journal import Journal
import agent_gateway as g

PROJECT="light-in-the-abyss"
COMMIT="a"*40
def request(parent=None,files=None,coverage="mixed_offline"):
    return {"schemaVersion":1,"project":PROJECT,"sourceCommit":COMMIT,"parent":parent,"coverage":coverage,
            "files":files or [{"path":"chunk/a.bin","role":"world"},{"path":"chunk/b.bin","role":"world"}]}

class WorldRepositoryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.source=self.root/"source"
        (self.source/"chunk").mkdir(parents=True)
        (self.source/"chunk/a.bin").write_bytes(b"same")
        (self.source/"chunk/b.bin").write_bytes(b"same")
        self.store=Store(self.root/"cas")

    def snap(self,parent=None):
        return self.store.snapshot(self.source,request(parent))["snapshotId"]

    def test_dedup_and_determinism(self):
        a=self.snap()
        self.assertEqual(a,self.snap())
        self.assertEqual(self.store.verify(a)["verifiedObjects"],1)
        self.assertEqual(self.store.verify(a)["verifiedBytes"],4)

    def test_history_diff_and_restore(self):
        a=self.snap()
        (self.source/"chunk/a.bin").write_bytes(b"new")
        b=self.snap(a)
        self.assertEqual(self.store.diff(a,b)["changed"],["chunk/a.bin"])
        self.assertEqual(self.store.verify(b,True)["historyDepth"],2)
        p=self.root/"restore"
        r=self.store.restore(a,p)
        self.assertFalse(r["engineRestored"])
        self.assertEqual((p/"chunk/a.bin").read_bytes(),b"same")
        with self.assertRaises(ValueError): self.store.restore(b,p)

    def test_cross_store_bundle(self):
        a=self.snap()
        (self.source/"chunk/b.bin").write_bytes(b"new")
        b=self.snap(a)
        bundle=self.root/"bundle.zip"
        proof=self.store.export(b,bundle)
        other=Store(self.root/"other")
        self.assertEqual(other.import_bundle(bundle,b,proof["bundleSha256"])["verifiedObjects"],2)
        self.assertEqual(other.get_manifest(a),self.store.get_manifest(a))
        other.restore(b,self.root/"out")
        self.assertEqual((self.root/"out/chunk/b.bin").read_bytes(),b"new")

    def test_wrong_bundle_hash_or_head(self):
        a=self.snap()
        p=self.root/"bundle.zip";self.store.export(a,p)
        other=Store(self.root/"other")
        for head,h in ((a,"0"*64),("0"*64,None)):
            with self.assertRaises(ValueError): other.import_bundle(p,head,h)

    def test_corrupt_object(self):
        a=self.snap()
        f=self.store.get_manifest(a)["files"][0]
        self.store.object_path(f["sha256"]).write_bytes(b"bad")
        with self.assertRaises(ValueError): self.store.verify(a)
        with self.assertRaises(ValueError): self.store.restore(a,self.root/"out")
        self.assertFalse((self.root/"out").exists())
        with self.assertRaises(ValueError): self.snap()

    def test_corrupt_manifest(self):
        a=self.snap()
        self.store.manifest_path(a).write_text("{}")
        with self.assertRaises(ValueError): self.store.verify(a)

    def test_path_traversal_secrets_and_symlink(self):
        for name in ("../file","/file","x/../../a","a\\b",".env","a/id_rsa","a/key.pem","a/-wal","x//a","CON","x/secret.json"):
            with self.subTest(name=name),self.assertRaises(ValueError): safe_path(name)
        (self.source/"link").symlink_to(self.source/"chunk/a.bin")
        with self.assertRaises(ValueError): self.store.snapshot(self.source,request(files=[{"path":"link","role":"source"}]))

    def test_collision_and_bad_coverage(self):
        a=self.snap()
        body=self.store.get_manifest(a)
        body["files"].append(copy.deepcopy(body["files"][0]))
        with self.assertRaises(ValueError): validate_manifest(body)
        with self.assertRaises(ValueError): self.store.snapshot(self.source,request(coverage="source_only"))

    def test_cross_project_parent(self):
        a=self.snap()
        req=request(a);req["project"]="mapa-principal"
        with self.assertRaises(ValueError): self.store.snapshot(self.source,req)

    def test_bundle_extra_path_rejected(self):
        a=self.snap()
        p=self.root/"bundle.zip";self.store.export(a,p)
        with zipfile.ZipFile(p,"a") as z: z.writestr("../escape",b"x")
        other=Store(self.root/"other")
        with self.assertRaises(ValueError): other.import_bundle(p,a)
        self.assertFalse(other.manifest_path(a).exists())

    def test_bundle_corruption_does_not_publish_head(self):
        a=self.snap()
        p=self.root/"bundle.zip";self.store.export(a,p)
        bad=self.root/"bad.zip"
        with zipfile.ZipFile(p) as src,zipfile.ZipFile(bad,"w") as dst:
            for name in src.namelist():
                dst.writestr(name,b"evil" if name.startswith("objects/") else src.read(name))
        other=Store(self.root/"other")
        with self.assertRaises(ValueError): other.import_bundle(bad,a)
        self.assertFalse(other.manifest_path(a).exists())

    def test_journal_online_backup_and_restore(self):
        db=self.root/"jobs.sqlite3"
        p=g.plan_request({"schemaVersion":1,"project":PROJECT,"intent":"validar workspace","capabilityId":"project.workspace","arguments":{"operation":"validate"}})
        with Journal(db) as j:
            id=j.submit({"schemaVersion":1,"project":PROJECT,"steps":[{"id":"inspect","dependsOn":[],"plan":p}]})["jobId"]
            j.run(id)
            status=j.status(id,True)
            snap=self.store.backup_journal(db,PROJECT,COMMIT)["snapshotId"]
            self.assertEqual(j.status(id,True),status)
        target=self.root/"journal-restore"
        self.store.restore(snap,target)
        with Journal(target/"journal/jobs.sqlite3") as recovered:
            self.assertEqual(recovered.status(id,True),status)

    def test_reject_raw_db_and_missing_world(self):
        (self.source/"jobs.sqlite3").write_bytes(b"fake")
        with self.assertRaises(ValueError):
            self.store.snapshot(self.source,request(files=[{"path":"jobs.sqlite3","role":"journal"}]))
        with self.assertRaises(ValueError):
            self.store.snapshot(self.source,request(files=[{"path":"chunk/a.bin","role":"source"}],coverage="generated_world"))

if __name__=="__main__": unittest.main()
