"""R13 real catalog and compiled 3D placement geometry."""
import copy
import itertools
import math
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World,load,overlaps,digest
from terrain_compiler import compile_chunk
from world_observatory import Volume
from assets.intelligence import build_index
from ecology_compiler import plan,reconcile,reviewed_asset,verify_plan,output,cells_for,cross
FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"
class EcologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        w=World(load(FIX/"ecology-lab.json"))
        cls.packets=[compile_chunk(w,k,load(FIX/"geology-profile.json")) for k in w.chunk_keys(w.bounds)]
        cls.v=Volume(cls.packets,w.bounds)
        cls.cfg=load(FIX/"ecology-profile.json")
        cls.env=load(FIX/"ecology-environment.json")
        cls.idx=build_index(ROOT,cls.cfg["project"])
        cls.result=plan(cls.v,cls.env,cls.cfg,cls.idx)
    def test_actual_assets_and_three_orientations(self):
        r=self.result
        self.assertEqual(set(r["countsBySurface"]),{"floor","wall","ceiling"})
        self.assertEqual(set(x["asset"]["name"] for x in r["placements"]),{"Bush_01","Tree_01"})
        self.assertFalse(r["importAuthorized"])
        for x in r["placements"]:
            self.assertFalse(x["asset"]["importAuthorized"])
            self.assertTrue(x["asset"]["requiresRightsReview"])
            self.assertEqual(x["basis"]["up"],x["normal"])
            self.assertEqual(x["basis"]["back"],cross(x["basis"]["right"],x["basis"]["up"]))
            self.assertAlmostEqual(sum(a*a for a in x["basis"]["right"]),1)
            self.assertEqual(x["ownerChunk"],[a//4 for a in x["supportCell"]])
    def test_support_clearance_reservation_and_spacing(self):
        rows=self.result["placements"]
        for i,r in enumerate(rows):
            self.assertTrue(all(self.v.get(k)[1:]==(255,0) for k in cells_for(r["supportBounds"])))
            self.assertTrue(all(self.v.get(k)==(0,0,0) for k in cells_for(r["bodyBounds"])))
            self.assertTrue(all(not overlaps(r["exclusionBounds"],b) for b in self.cfg["reservedBounds"]))
            self.assertTrue(all(not overlaps(r["exclusionBounds"],q["exclusionBounds"]) for q in rows[:i]))
    def test_determinism_and_packet_order(self):
        v=Volume(list(reversed(self.packets)),self.v.bounds)
        self.assertEqual(plan(v,self.env,self.cfg,self.idx),self.result)
    def test_unknown_coverage_and_wrong_project_rejected(self):
        with self.assertRaises(ValueError):plan(Volume(self.packets[:-1],self.v.bounds),self.env,self.cfg,self.idx)
        cfg=copy.deepcopy(self.cfg);cfg["project"]="other"
        with self.assertRaises(ValueError):plan(self.v,self.env,cfg,self.idx)
    def test_asset_security_and_digest_guards(self):
        idx=copy.deepcopy(self.idx);key=self.cfg["rules"][0]["assetModelKey"]
        for e in idx["entries"]:
            for o in e["observations"]:
                if o.get("modelKey")==key:o["scripts"]=1
        idx["indexDigest"]=digest({k:v for k,v in idx.items() if k!="indexDigest"})
        with self.assertRaises(ValueError):plan(self.v,self.env,self.cfg,idx)
        with self.assertRaises(ValueError):reviewed_asset(self.idx,"0"*64)
    def test_unknown_environment_does_not_fallback(self):
        cfg=copy.deepcopy(self.cfg);cfg["rules"][0]["ranges"]={"lightExposure":[1,1]}
        r=plan(self.v,self.env,cfg,self.idx)
        self.assertEqual(r["countsBySurface"].get("floor",0),0)
    def test_reconcile_preserves_ids_and_blocks_outside(self):
        cfg=copy.deepcopy(self.cfg);cfg["rules"][0]["density"]=0
        new=plan(self.v,self.env,cfg,self.idx)
        r=reconcile(self.result,new,self.v.bounds)
        self.assertEqual(r["status"],"review_required")
        archived=[x for x in r["operations"] if x["operation"]=="archive"]
        self.assertTrue(archived)
        self.assertTrue(r["preserveResourceStateById"])
        self.assertEqual(reconcile(self.result,new,self.v.bounds,[archived[0]["id"]])["status"],"blocked")
        self.assertEqual(reconcile(self.result,new,[0,0,0,4,4,4])["operations"],[])
        self.assertEqual(reconcile(self.result,self.result,self.v.bounds)["operations"],[])
        changed=copy.deepcopy(new);changed["seed"]=4
        with self.assertRaises(ValueError):verify_plan(changed)
    def test_evidence_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"report";r=output(self.result,out)
            self.assertTrue((out/"anchors.png").exists())
            self.assertFalse(r["clientRendered"])
            self.assertEqual(r["planDigest"],self.result["planDigest"])
            with self.assertRaises(ValueError):output(self.result,out)
if __name__=="__main__":unittest.main()
