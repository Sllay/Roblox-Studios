"""Persistent orchestration: real local gateway, crash/reopen, fences and negative cases."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import agent_gateway as g
from agent_journal import Journal,validate_spec,MAX_ATTEMPTS

PROJECT="light-in-the-abyss"
def plan(operation="validate"):
    return g.plan_request({"schemaVersion":1,"project":PROJECT,"intent":"validar workspace","capabilityId":"project.workspace","arguments":{"operation":operation}})

def spec(two=False):
    steps=[{"id":"first","dependsOn":[],"plan":plan()}]
    if two:
        steps.append({"id":"second","dependsOn":["first"],"plan":plan("list")})
    return {"schemaVersion":1,"project":PROJECT,"steps":steps}

class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"jobs.sqlite3"

    def test_dag_and_idempotent_reopen(self):
        raw=spec(True)
        with Journal(self.path) as j:
            id=j.submit(raw)["jobId"]
            self.assertEqual(j.run(id)["status"],"complete")
            out=j.status(id,True)
            self.assertEqual([s["status"] for s in out["steps"]],["observed","observed"])
            self.assertEqual(out["auditEvents"],5)
            self.assertEqual([e["event"]["kind"] for e in j.events(id)],["submitted","claimed","finished","claimed","finished"])
        with Journal(self.path) as j:
            raw["steps"].reverse()
            self.assertTrue(j.submit(raw)["reused"])
            with patch.object(g,"execute_plan",side_effect=AssertionError("duplicate dispatch")):
                self.assertEqual(j.run(id)["status"],"complete")
            self.assertEqual(j.status(id,True),out)

    def test_lock_across_connections_and_jobs(self):
        with Journal(self.path) as a, Journal(self.path) as b:
            x=a.submit(spec())["jobId"]
            raw=spec()
            raw["steps"][0]["id"]="other"
            y=b.submit(raw)["jobId"]
            claim=a.claim(x)
            self.assertIsNone(b.claim(x))
            self.assertIsNone(b.claim(y))
            self.assertEqual(b.status(y)["status"],"waiting_for_lock")
            a.finish(claim,g.execute_plan(claim["plan"]))
            self.assertEqual(b.run(y)["status"],"complete")

    def test_crash_fencing_and_recovery(self):
        with Journal(self.path) as j:
            id=j.submit(spec(True))["jobId"]
            old=j.claim(id)
        with Journal(self.path) as j:
            self.assertEqual(j.status(id)["status"],"running")
            self.assertIsNone(j.claim(id))
            with self.assertRaises(ValueError):
                j.recover(id,"first",old["token"])
            self.assertEqual(j.recover(id,"first",old["token"],confirm_stopped=True)["status"],"pending")
            new=j.claim(id)
            self.assertNotEqual(old["token"],new["token"])
            with self.assertRaises(ValueError):
                j.finish(old,g.execute_plan(old["plan"]))
            j.finish(new,g.execute_plan(new["plan"]))
            self.assertEqual(j.run(id)["status"],"complete")
            self.assertEqual(j.status(id)["steps"][0]["attempt"],2)

    def test_timeout_never_replays_automatically(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            with patch.object(g,"execute_plan",side_effect=TimeoutError("private detail")) as f:
                st=j.run(id)
                self.assertEqual(st["status"],"requires_reconciliation")
                self.assertEqual(j.run(id)["status"],"requires_reconciliation")
                self.assertEqual(f.call_count,1)
            self.assertNotIn("private detail",json.dumps(j.events(id)))
            s=st["steps"][0]
            j.recover(id,s["id"],s["attemptToken"],confirm_stopped=True)
            self.assertEqual(j.run(id)["status"],"complete")

    def test_stale_recovery_fails_closed(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            c=j.claim(id)
            with patch.object(g,"plan_request",return_value={"changed":True}):
                st=j.recover(id,c["step"],c["token"],confirm_stopped=True)
            self.assertEqual(st["steps"][0]["status"],"failed")
            self.assertEqual(st["status"],"blocked")
            self.assertIsNone(st["projectLock"])

    def test_attempt_budget(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            for n in range(MAX_ATTEMPTS):
                c=j.claim(id)
                j.interrupted(c,"TimeoutError")
                st=j.recover(id,c["step"],c["token"],confirm_stopped=True)
            self.assertEqual(st["steps"][0]["status"],"failed")
            self.assertEqual(st["steps"][0]["attempt"],MAX_ATTEMPTS)

    def test_blocked_prerequisite_does_not_run_child(self):
        original=g.evidence_json
        def without_baseline(relative):
            if str(relative).endswith('/docs/sync/main/staging.json'):
                raise g.Unavailable('test fixture: missing baseline')
            return original(relative)
        with patch.object(g,'evidence_json',side_effect=without_baseline):
            p=g.plan_request({"schemaVersion":1,"project":PROJECT,"intent":"consultar cena","capabilityId":"scene.query","arguments":{"game":PROJECT,"place":"main","environment":"staging"}})
            raw=spec(True)
            raw["steps"][0]["plan"]=p
            with Journal(self.path) as j:
                id=j.submit(raw)["jobId"]
                st=j.run(id)
                self.assertEqual(st["status"],"blocked")
                self.assertEqual([s["status"] for s in st["steps"]],["blocked","pending"])
                self.assertEqual(st["steps"][1]["waitingOn"],["first"])

    def test_cycle_missing_duplicate_and_cross_project(self):
        for deps in (["first"],["unknown"],["second","second"]):
            raw=spec(True)
            raw["steps"][0]["dependsOn"]=deps
            with self.assertRaises(ValueError):
                validate_spec(raw)
        raw=spec(True)
        raw["steps"][0]["dependsOn"]=["second"]
        with self.assertRaises(ValueError):
            validate_spec(raw)
        raw=spec(True)
        raw["steps"][1]["plan"]=raw["steps"][0]["plan"]
        with self.assertRaises(ValueError):
            validate_spec(raw)
        raw=spec()
        raw["steps"][0]["plan"]["request"]["project"]="mapa-principal"
        with self.assertRaises(ValueError):
            validate_spec(raw)

    def test_writer_rejected(self):
        p=g.plan_request({"schemaVersion":1,"project":PROJECT,"intent":"pintar terreno","capabilityId":"terrain.paint","arguments":{},"effects":["terrain.material"]})
        raw=spec()
        raw["steps"][0]["plan"]=p
        with self.assertRaises(ValueError):
            validate_spec(raw)

    def test_modified_plan_even_rehashed(self):
        raw=spec()
        p=raw["steps"][0]["plan"]
        p["inputDigest"]="fake"
        p["planDigest"]=g.digest({k:v for k,v in p.items() if k!="planDigest"})
        with Journal(self.path) as j:
            with self.assertRaises(ValueError):
                j.submit(raw)

    def test_corrupt_receipt_detected(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            j.run(id)
            r=j.status(id,True)["steps"][0]["receipt"]
            r["result"]={}
            j.db.execute("UPDATE steps SET receipt=? WHERE job=?",(json.dumps(r),id))
            with self.assertRaises(ValueError):
                j.status(id)

    def test_corrupt_audit_chain_detected(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            j.db.execute("UPDATE events SET digest='bad' WHERE job=?",(id,))
            with self.assertRaises(ValueError):
                j.claim(id)

    def test_invalid_receipt_keeps_lock(self):
        with Journal(self.path) as j:
            id=j.submit(spec())["jobId"]
            c=j.claim(id)
            r=g.execute_plan(c["plan"])
            r["remoteMutationAuthorized"]=True
            with self.assertRaises(ValueError):
                j.finish(c,r)
            self.assertIsNotNone(j.status(id)["projectLock"])

if __name__=="__main__":
    unittest.main()
