"""R05 context verification and Z01 integrated offline handoff fixture."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import project_context as c
import agent_gateway as g
from agent_journal import Journal
from world_repository import Store

PROJECT="light-in-the-abyss"
BASE=ROOT/"games/maps"/PROJECT

class ContextTests(unittest.TestCase):
    def test_context_candidate_and_scope(self):
        p=c.build(PROJECT,"buscar uma árvore")
        self.assertEqual(p["scope"],"advanced")
        state=json.loads((BASE/"WORLD_STATE.json").read_text())
        self.assertEqual(p["engineering"]["currentRun"],state["engineering"]["currentRun"])
        if state["status"]=="engineering_candidate":
            self.assertEqual(p["engineering"]["resumeMode"],"validate_current_candidate")
        self.assertEqual(p["engineering"]["completed"],len(state["engineering"]["completedDocumental"])+len(state["engineering"]["completedImplementation"]))
        self.assertFalse(p["remoteMutationAuthorized"])
        self.assertTrue(p["capabilities"]["matches"])
        self.assertTrue(all(not x["path"].startswith("games/maps/") or x["path"].startswith("games/maps/"+PROJECT+"/") for x in p["sources"]))
        self.assertTrue(c.verify(p)["verified"])

    def test_deterministic_and_no_history_chat(self):
        a=c.build(PROJECT)
        self.assertEqual(a,c.build(PROJECT))
        self.assertEqual(a["evidenceAvailability"]["remoteCI"],"recorded_only_not_rechecked")
        self.assertIn("AGENTS.md",a["documents"])

    def test_modified_even_rehashed(self):
        a=c.build(PROJECT)
        a["remoteMutationAuthorized"]=True
        a["contextDigest"]=g.digest({k:v for k,v in a.items() if k!="contextDigest"})
        with self.assertRaises(ValueError):c.verify(a)

    def test_stale_checkout(self):
        a=c.build(PROJECT)
        with patch.object(c,"head",return_value="f"*40):
            with self.assertRaises(ValueError):c.verify(a)

    def test_bad_budget_and_path(self):
        for project,budget in (("../mapa-principal",128*1024),(PROJECT,100),(PROJECT,2**30)):
            with self.assertRaises(ValueError):c.build(project,budget=budget)

    def test_explicit_small_budget_fails_without_truncation(self):
        p=c.build(PROJECT)
        self.assertEqual(p["request"]["budget"],256*1024)
        self.assertLessEqual(len(g.canonical(p)),p["request"]["budget"])
        with self.assertRaisesRegex(ValueError,"Context exceeds budget: .* bytes required"):
            c.build(PROJECT,budget=32*1024)
        if p["worldState"]["world"].get("redesign"):
            self.assertIn(str((BASE/"docs/l1/level-design-v2.json").relative_to(ROOT)),[r["path"] for r in p["sources"]])

    def test_backlog_inconsistent(self):
        s=json.loads((BASE/"WORLD_STATE.json").read_text())
        b=json.loads((BASE/"docs/T0_BACKLOG.json").read_text())
        s["engineering"]["completedImplementation"]=[]
        with self.assertRaises(ValueError):c.validate_state(s,b,PROJECT)

    def test_backlog_cycle(self):
        s=json.loads((BASE/"WORLD_STATE.json").read_text())
        b=json.loads((BASE/"docs/T0_BACKLOG.json").read_text())
        b["runs"][0]["dependsOn"]=[b["runs"][-1]["id"]]
        with self.assertRaises(ValueError):c.validate_state(s,b,PROJECT)

    def test_missing_evidence_not_claimed(self):
        p=c.build(PROJECT)
        self.assertEqual(p["evidenceAvailability"]["journal"],"not_requested")
        self.assertEqual(p["evidenceAvailability"]["cas"],"not_requested")
        with self.assertRaises(ValueError):c.build(PROJECT,jobs=["a"*64])

    def test_readonly_journal_missing_no_creation(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"missing"/"jobs.sqlite3"
            with self.assertRaises(ValueError):Journal(db,readonly=True)
            self.assertFalse(db.parent.exists())

    def test_readonly_store_missing_no_creation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"missing"
            with self.assertRaises(ValueError):Store(root,readonly=True)
            self.assertFalse(root.exists())

    def test_full_zone_handoff_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=root/"jobs.sqlite3"
            def plan(op):
                return g.plan_request({"schemaVersion":1,"project":PROJECT,"intent":"validar workspace","capabilityId":"project.workspace","arguments":{"operation":op}})
            a=plan("validate");b=plan("list")
            spec={"schemaVersion":1,"project":PROJECT,"steps":[{"id":"first","dependsOn":[],"plan":a},{"id":"second","dependsOn":["first"],"plan":b}]}
            with Journal(db) as j:
                id=j.submit(spec)["jobId"]
                claim=j.claim(id)
                j.interrupted(claim,"TimeoutError")
            cas=Store(root/"cas")
            snap=cas.backup_journal(db,PROJECT,c.head())["snapshotId"]
            bundle=root/"bundle.zip";proof=cas.export(snap,bundle)
            independent=Store(root/"independent")
            independent.import_bundle(bundle,snap,proof["bundleSha256"])
            recovered=root/"recovered"
            independent.restore(snap,recovered)
            db2=recovered/"journal/jobs.sqlite3"
            p=c.build(PROJECT,"validar workspace",db=db2,jobs=[id],store=independent.root,snapshots=[snap])
            self.assertTrue(p["jobs"][0]["reconciliationRequired"])
            self.assertNotIn("attemptToken",json.dumps(p["jobs"]))
            self.assertTrue(c.verify(p,db=db2,store=independent.root)["verified"])
            with Journal(db2,readonly=True) as j:
                with self.assertRaises(ValueError):j.claim(id)
            with Journal(db2) as j:
                j.recover(id,claim["step"],claim["token"],confirm_stopped=True)
                self.assertEqual(j.run(id)["status"],"complete")
            with self.assertRaises(ValueError):c.verify(p,db=db2,store=independent.root)
            q=c.build(PROJECT,db=db2,jobs=[id],store=independent.root,snapshots=[snap])
            self.assertEqual(q["jobs"][0]["status"],"complete")
            self.assertFalse(q["remoteMutationAuthorized"])
            ro=Store(independent.root,readonly=True)
            with self.assertRaises(ValueError):ro.restore(snap,root/"denied")

    def test_cross_project_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/"src";src.mkdir();(src/"a").write_bytes(b"x")
            cas=Store(root/"cas")
            id=cas.snapshot(src,{"schemaVersion":1,"project":"other","sourceCommit":"a"*40,"parent":None,"coverage":"source_only","files":[{"path":"a","role":"source"}]})["snapshotId"]
            with self.assertRaises(ValueError):c.build(PROJECT,store=cas.root,snapshots=[id])

    def test_cli_handoff(self):
        command=[sys.executable,str(ROOT/"tools/project_context.py")]
        output=subprocess.check_output(command+["build","--project",PROJECT],cwd=ROOT)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"context.json";p.write_bytes(output)
            r=json.loads(subprocess.check_output(command+["verify",str(p)],cwd=ROOT))
            self.assertTrue(r["verified"])

if __name__=="__main__":unittest.main()
