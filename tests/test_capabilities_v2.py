"""T0-R01: discovery, contracts, legacy compatibility and inventory negatives."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from capabilities import (load, load_v2, validate_registry, discover, dependency_order,
                          validate_request, validate_value, inventory, inventory_search,
                          gap_review, normalize, read_json, tracked_paths)

class RegistryV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=load_v2()
        cls.data=read_json(ROOT/"tools/capabilities.json")
        cls.baseline=read_json(ROOT/"tools/capability_inventory_baseline.json")
    def top(self,intent,**kwargs):
        report=discover(self.rows,intent,**kwargs)
        self.assertFalse(report["executionAuthorized"])
        self.assertTrue(report["matches"],intent)
        return report["matches"][0]
    def row(self,id):
        return next(r for r in self.rows if r["id"]==id)
    def invalid(self,change):
        data=copy.deepcopy(self.data)
        change(data)
        with self.assertRaises(ValueError):
            validate_registry(data)
    def test_legacy_projection(self):
        self.assertEqual(len(load()),len(self.rows))
        self.assertTrue(all("contract" not in r for r in load()))
        p=subprocess.run([sys.executable,str(ROOT/"tools/capabilities.py"),"--ready"],capture_output=True,text=True,check=True)
        result=json.loads(p.stdout)
        self.assertEqual(result["schemaVersion"],1)
        self.assertTrue(all(r["status"]!="planned" for r in result["capabilities"]))
    def test_exact_id(self):
        self.assertEqual(self.top("terrain.paint")["id"],"terrain.paint")
    def test_portuguese_paint(self):
        m=self.top("Quero pintar o terreno",project="light-in-the-abyss",allow_staging=True,
                   effects=["terrain.material"],forbidden=["terrain.occupancy","terrain.liquid"])
        self.assertEqual(m["id"],"terrain.paint")
        self.assertEqual(m["blockers"], ["dependency_scope_review:quality.gate"])
        self.assertEqual(m["capability"]["contract"]["effects"], ["terrain.material"])
    def test_dependency_scope_is_not_bypassed(self):
        rows=copy.deepcopy(self.rows)
        gate=next(r for r in rows if r["id"]=="quality.gate")
        gate["contract"]["scope"]="any"
        report=discover(rows,"pintar terreno",project="light-in-the-abyss",allow_staging=True)
        m=next(x for x in report["matches"] if x["id"]=="terrain.paint")
        self.assertEqual(m["blockers"],[])
        self.assertFalse(report["executionAuthorized"])
    def test_asset_reuse(self):
        self.assertEqual(self.top("buscar uma árvore",project="light-in-the-abyss")["id"],"asset.visual")
    def test_scaffold(self):
        self.assertEqual(self.top("criar novo jogo")["id"],"project.scaffold")
    def test_hydrology_implemented_not_heightfield(self):
        m=self.top("criar um riacho",project="light-in-the-abyss")
        self.assertEqual(m["id"],"hydrology.solve")
        self.assertNotIn("planned",m["blockers"])
        self.assertEqual(m["capability"]["status"],"implemented")
        self.assertEqual(m["capability"]["contract"]["effects"],[])
    def test_cave_planned(self):
        m=self.top("escavar caverna",project="light-in-the-abyss")
        self.assertEqual(m["id"],"terrain.volume_sculpt")
        self.assertIn("planned",m["blockers"])
    def test_legacy_forest_scope(self):
        matches=discover(self.rows,"criar floresta",project="light-in-the-abyss",allow_staging=True)["matches"]
        self.assertTrue(matches)
        for id in ("scene.place","scene.vegetation_regeneration_preview"):
            m=next(x for x in matches if x["id"]==id)
            self.assertIn("project_scope_mismatch",m["blockers"])
    def test_3d_forest_implemented_offline(self):
        m=self.top("gerar floresta volumétrica",project="light-in-the-abyss")
        self.assertEqual(m["id"],"props.scatter_3d")
        self.assertNotIn("planned",m["blockers"])
        self.assertEqual(m["capability"]["status"],"implemented")
        self.assertEqual(m["capability"]["contract"]["binding"],"manual")
    def test_runtime_not_faked(self):
        self.assertIn("planned",self.top("capturar screenshot real")["blockers"])
    def test_historical_blocked(self):
        self.assertIn("historical_non_reusable",self.top("world test v8")["blockers"])
    def test_staging_not_authorization(self):
        self.assertIn("staging_write_not_selected",self.top("terrain.paint")["blockers"])
        self.assertTrue(self.row("terrain.paint")["contract"]["approvalRequired"])
    def test_dependency_order(self):
        order=dependency_order(self.rows,"scene.place")
        self.assertEqual(order[-1],"scene.place")
        self.assertLess(order.index("scene.sync"),order.index("terrain.surface"))
        self.assertEqual(len(order),len(set(order)))
    def test_no_match_and_gap(self):
        self.assertEqual(discover(self.rows,"zzzzzzzzxxyy")["status"],"no_match")
        self.assertEqual(gap_review(self.rows,"pintar terreno")["decision"],"review_reuse_or_extend")
    def test_normalization(self):
        self.assertEqual(normalize("ÁRVORE / Áudio"),"arvore audio")
    def test_bad_effects(self):
        with self.assertRaises(ValueError):
            discover(self.rows,"terrain.paint",effects=["terrain.material"],forbidden=["terrain.material"])
    def test_valid_request_is_not_authorization(self):
        value={"game":"light-in-the-abyss","place":"main","operation":"preview","plan":"plan.json"}
        self.assertFalse(validate_request(self.rows,"terrain.paint",value)["executionAuthorized"])
        value["operation"]="apply"
        with self.assertRaises(ValueError):
            validate_request(self.rows,"terrain.paint",value)
        value["confirmStaging"]=True
        with self.assertRaises(ValueError):
            validate_request(self.rows,"terrain.paint",value)
        value["baseline"]="baseline.json"
        self.assertTrue(validate_request(self.rows,"terrain.paint",value)["valid"])
    def test_request_unknown_keys_and_types(self):
        with self.assertRaises(ValueError):
            validate_request(self.rows,"asset.discover",{"game":"x","query":"tree","execute":True})
        with self.assertRaises(ValueError):
            validate_request(self.rows,"asset.discover",{"game":"x","query":True})
        with self.assertRaises(ValueError):
            validate_request(self.rows,"runtime.visual",{})
    def test_duplicate_id(self):
        self.invalid(lambda d:d["capabilities"].append(copy.deepcopy(d["capabilities"][0])))
    def test_duplicate_intent(self):
        self.invalid(lambda d:d["capabilities"][1]["contract"].update(intentKey=d["capabilities"][0]["contract"]["intentKey"]))
    def test_duplicate_alias(self):
        self.invalid(lambda d:d["capabilities"][1]["contract"]["aliases"].append(d["capabilities"][0]["contract"]["aliases"][0]))
    def test_cycle(self):
        self.invalid(lambda d:d["capabilities"][0]["requires"].append("scene.query"))
    def test_missing_writer_gate(self):
        def change(d):
            r=next(r for r in d["capabilities"] if r["id"]=="terrain.paint")
            r["requires"].remove("quality.gate")
        self.invalid(change)
    def test_bad_schema(self):
        self.invalid(lambda d:d["capabilities"][0]["contract"]["inputSchema"].update(additionalProperties=True))
    def test_inventory_gate(self):
        report=inventory(self.rows,["tools/capabilities.py","tools/new_writer.py",".github/workflows/new.yml","tools/assets/visual_lookup.py"],self.baseline)
        self.assertEqual(report["counts"]["registered"],2)
        self.assertEqual(report["counts"]["unregistered_new"],2)
    def test_inventory_real_tracked_files(self):
        report=inventory(self.rows,tracked_paths(),self.baseline)
        self.assertEqual(report["counts"]["unregistered_new"],0)
        self.assertGreater(report["counts"]["historical_unclassified"],0)
        self.assertTrue(inventory_search(report,"terrain",10))
    def test_cli_v2(self):
        p=subprocess.run([sys.executable,str(ROOT/"tools/capabilities.py"),"--v2","--id","terrain.paint"],capture_output=True,text=True,check=True)
        out=json.loads(p.stdout)
        self.assertEqual(out["schemaVersion"],2)
        self.assertIn("contract",out["capabilities"][0])
    def test_guard_cli(self):
        p=subprocess.run([sys.executable,str(ROOT/"tools/capabilities.py"),"--guard"],capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(p.stdout)["counts"]["unregistered_new"],0)

if __name__=="__main__":
    unittest.main()
