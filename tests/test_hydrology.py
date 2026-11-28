"""R12 real compiled lab, downhill routing, containment, support and inverses."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World,load
from terrain_compiler import compile_chunk,decode,apply_patch,make_packet,cell_rows
from world_observatory import Volume
from hydrology import solve,apply,output
FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"

def lab(spec=None):
    w=World(spec or load(FIX/"hydrology-lab.json"))
    cfg=load(FIX/"geology-profile.json")
    packets=[compile_chunk(w,k,cfg) for k in w.chunk_keys(w.bounds)]
    return Volume(packets,w.bounds),packets

def plan():return load(FIX/"hydrology-plan.json")

class HydrologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v,cls.packets=lab()
    def test_downhill_and_waterfalls(self):
        wet,r=solve(self.v,plan())
        river=next(x for x in r["features"] if x["kind"]=="river")
        self.assertEqual(len(river["profile"]),10)
        self.assertEqual([x["dropStuds"] for x in river["waterfalls"]],[4,8])
        self.assertTrue(all(a["bedYStuds"]>=b["bedYStuds"] for a,b in zip(river["profile"],river["profile"][1:])))
        self.assertEqual(r["unsupportedLiquidCells"],0)
        self.assertEqual(r["solidIntersectionCount"],0)
        self.assertEqual(r["wetCellCount"],16)
        self.assertFalse(r["physicsSimulated"])
        self.assertEqual(solve(self.v,plan()),(wet,r))
    def test_basin_level_and_support(self):
        wet,r=solve(self.v,plan())
        lake=next(x for x in r["features"] if x["kind"]=="lake")
        self.assertEqual(lake["wetCells"],6)
        self.assertEqual(lake["volumeStud3"],384)
        self.assertTrue(lake["containedWithinROI"])
        for k in wet:
            self.assertEqual(self.v.get(k),(0,0,0))
            below=(k[0],k[1]-1,k[2])
            self.assertTrue(self.v.get(below)[1]==255 or wet.get(below)==255)
    def test_uphill_and_drop_budget_rejected(self):
        p=plan();r=p["rivers"][0];r["sourceXZ"],r["outletXZ"]=r["outletXZ"],r["sourceXZ"]
        with self.assertRaises(ValueError):solve(self.v,p)
        p=plan();p["rivers"][0]["maxDropStuds"]=4
        with self.assertRaises(ValueError):solve(self.v,p)
    def test_basin_leak_rejected(self):
        s=load(FIX/"hydrology-lab.json");s["features"]=[f for f in s["features"] if f["id"]!="lake-south"]
        v,_=lab(s)
        with self.assertRaises(ValueError):solve(v,plan())
    def test_unknown_and_existing_water_rejected(self):
        v=Volume(self.packets[:-1],self.v.bounds)
        with self.assertRaises(ValueError):solve(v,plan())
        result,_=apply(self.v,self.packets,plan())
        v=Volume([x[0] for x in result],self.v.bounds)
        with self.assertRaises(ValueError):solve(v,plan())
    def test_inverses_and_channel_preservation(self):
        result,r=apply(self.v,self.packets,plan())
        for before,(after,ch) in zip(self.packets,result):
            a,b=decode(before),decode(after)
            self.assertEqual(a[::3],b[::3]);self.assertEqual(a[1::3],b[1::3])
            self.assertEqual(decode(apply_patch(after,ch,reverse=True)),a)
        self.assertEqual(sum(len(ch["changes"]) for _,ch in result),r["wetCellCount"])
        with self.assertRaises(ValueError):apply(self.v,[self.packets[0]],plan())
        with self.assertRaises(ValueError):apply(self.v,[self.packets[0]]*2,plan())
    def test_world_identity_and_bad_parameters(self):
        p=plan();p["worldId"]="other"
        with self.assertRaises(ValueError):solve(self.v,p)
        p=plan();p["lakes"][0]["levelStuds"]=7
        with self.assertRaises(ValueError):solve(self.v,p)
    def test_observatory_and_environment_integration(self):
        env={**load(FIX/"environment-profile.json"),"radiusCells":1}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"report"
            r=output(self.v,self.packets,plan(),out,env)
            self.assertEqual(r["waterfallDescriptors"],2)
            self.assertEqual(r["containedLakes"],1)
            self.assertGreater(r["environment"]["knownMoistureIncreases"],0)
            self.assertTrue(r["inverseVerified"])
            self.assertFalse(r["clientRendered"])
            self.assertTrue((out/"observatory/diff-y.png").exists())
            self.assertEqual(json.loads((out/"manifest.json").read_text()),r)
if __name__=="__main__":unittest.main()
