"""R06 shared discovery, scope, ownership coverage and fail-closed safety."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from assets import intelligence as a
from assets import owned_inventory as inv
import agent_gateway as g

PROJECT="light-in-the-abyss"
class IntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index=a.build_index(ROOT,PROJECT)

    def test_real_visual_reuse(self):
        items=[r for e in self.index["entries"] for r in e["observations"] if r["kind"]=="pack_component"]
        self.assertEqual(len([r for r in items if r["assetId"]=="79689531752352" and r["sourceProject"]=="mapa-principal"]),23)
        self.assertEqual(self.index["referenceProjects"],["mapa-principal"])
        self.assertFalse(self.index["importAuthorized"])
        self.assertTrue(all(r["selector"] and r["modelKey"] and r["evidenceKey"] for r in items))

    def test_pine_bush_and_filters(self):
        p=a.search(self.index,"pinheiro",biome="floresta-coniferas")
        self.assertGreater(p["total"],0)
        self.assertTrue(all(r["match"]["kind"]=="pack_component" for r in p["results"]))
        b=a.search(self.index,"arbusto",max_height=12)
        self.assertGreater(b["total"],0)
        self.assertTrue(all(r["match"]["dimensions"][1]<=12 for r in b["results"]))
        self.assertEqual(a.search(self.index,"arbusto",max_height=.001)["total"],0)

    def test_auxiliary_excluded(self):
        self.assertFalse(any(r["match"]["kind"]=="auxiliary" for r in a.search(self.index,"organization")["results"]))
        self.assertGreater(a.search(self.index,"organization",include_auxiliary=True)["total"],0)

    def test_global_original_receipt(self):
        r=a.search(self.index,"pedra")
        self.assertTrue(any(x["match"]["kind"]=="uploaded_model" and x["match"]["assetId"]=="110570312341773" for x in r["results"]))
        self.assertTrue(all(not x["importAuthorized"] and x["requiresRightsReview"] for x in r["results"]))

    def test_no_other_game_sources(self):
        self.assertFalse(any("games/maps/entre-reinos/" in r["path"] for r in self.index["sources"]))
        self.assertFalse(self.index["coverage"]["completeAccountInventory"])

    def test_invalid_paths_and_limits(self):
        with self.assertRaises(ValueError):a.build_index(ROOT,"../mapa-principal")
        with self.assertRaises(ValueError):a.search(self.index,"tree",limit=101)
        with self.assertRaises(ValueError):a.search(self.index,"tree",max_height=-1)

    def test_conflicting_visual_evidence_not_grant(self):
        x=copy.deepcopy(self.index)
        e=next(e for e in x["entries"] if "pack_component" in e["kinds"] and e["observations"][0].get("scripts")==0)
        e["conflictingVisualEvidence"]=True
        e["observations"][0]["scripts"]=2
        results=a.search(x,e["observations"][0]["name"],limit=100)["results"]
        row=next(r for r in results if r["key"]==e["key"])
        self.assertTrue(row["conflictingVisualEvidence"] and row["blockedByKnownScripts"])
        self.assertFalse(row["importAuthorized"])

    def test_gateway_search(self):
        req={"schemaVersion":1,"project":PROJECT,"intent":"asset.intelligence","capabilityId":"asset.intelligence","arguments":{"game":PROJECT,"query":"pinheiro","limit":5}}
        p=g.plan_request(req)
        self.assertEqual(p["status"],"ready")
        r=g.execute_plan(p)
        self.assertEqual(r["status"],"observed")
        self.assertGreater(r["result"]["total"],0)
        self.assertFalse(r["remoteMutationAuthorized"])

    def test_gateway_cross_project(self):
        req={"schemaVersion":1,"project":PROJECT,"intent":"asset.intelligence","capabilityId":"asset.intelligence","arguments":{"game":"mapa-principal","query":"tree"}}
        with self.assertRaises(ValueError):g.plan_request(req)

class InventoryTests(unittest.TestCase):
    def test_pagination_deduplicates(self):
        def fetch(user,kind,cursor):
            return {"data":[{"assetId":1,"assetName":"Tree"}],"nextPageCursor":"next"} if not cursor else {"data":[{"assetId":1},{"assetId":"2","assetName":"Pack"}],"nextPageCursor":None}
        r=inv.probe("123",["model"],fetch=fetch)
        self.assertTrue(r["coverage"][0]["completePagination"])
        self.assertEqual(len(r["coverage"][0]["items"]),2)
        self.assertFalse(r["creatorStoreEntitlementsVerified"] or r["completeAccountInventory"])

    def test_privacy_and_rate_limit(self):
        def fail(user,kind,cursor):raise urllib.error.HTTPError("https://inventory.roblox.com",429,"rate",None,None)
        r=inv.probe("123",["model","audio"],fetch=fail)
        self.assertEqual(r["coverage"][0]["status"],"rate_limited")
        self.assertEqual(r["coverage"][1]["status"],"not_attempted_after_rate_limit")
        self.assertFalse(r["importAuthorized"])

    def test_cursor_loop_and_malformed_rows(self):
        r=inv.probe("123",["model"],fetch=lambda *x:{"data":[],"nextPageCursor":"same"})
        self.assertEqual(r["coverage"][0]["status"],"invalid_or_repeated_cursor")
        r=inv.probe("123",["model"],fetch=lambda *x:{"data":[{"assetId":"invalid"}],"nextPageCursor":None})
        self.assertEqual(r["coverage"][0]["status"],"malformed_rows")

    def test_page_budget_not_complete(self):
        r=inv.probe("123",["model"],max_pages=1,fetch=lambda *x:{"data":[],"nextPageCursor":"next"})
        self.assertFalse(r["coverage"][0]["completePagination"])

if __name__=="__main__":unittest.main()
