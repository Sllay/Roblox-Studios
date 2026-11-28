"""R14 integrated Z03 lab and fail-closed composition contracts."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import load,digest
from composition_atmosphere import lab,validate,compile_composition,atmosphere_at,trace,segment_hit,output
from world_observatory import Volume
from terrain_compiler import make_packet
FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"

class CompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v,cls.eco,cls.r,cls.proof,cls.idx=lab(FIX)
        cls.p=load(FIX/"composition-profile.json")
    def test_integrated_zone_03(self):
        self.assertEqual(self.r["status"],"offline_pass")
        self.assertEqual(self.proof["wetCells"],4)
        self.assertGreater(self.proof["materialChanges"],0)
        self.assertTrue(self.proof["solidPreserved"] and self.proof["liquidPreserved"])
        self.assertGreater(self.proof["ecologyPlacements"],0)
        self.assertEqual(set(self.proof["countsBySurface"]),{"floor","wall","ceiling"})
        self.assertTrue(self.r["vistas"][0]["visible"])
        self.assertFalse(self.r["runtimeApplied"])
    def test_hierarchical_budgets(self):
        root=next(z for z in self.r["zones"] if z["parent"] is None)
        self.assertEqual(root["used"]["props"],len(self.eco["placements"]))
        self.assertEqual(root["used"]["meshParts"],2*len(self.eco["placements"]))
        self.assertEqual(root["used"]["audioCues"],4)
        self.assertEqual(root["used"]["lights"],1)
        p=copy.deepcopy(self.p);p["zones"][0]["budget"]["props"]=0
        r=compile_composition(self.v,self.eco,p,self.idx)
        self.assertEqual(r["status"],"blocked")
        self.assertGreater(r["budgetViolations"][0]["excess"]["props"],0)
    def test_profile_and_scope_guards(self):
        p=copy.deepcopy(self.p);p["zones"][2]["bounds"]=[16,0,0,64,32,64]
        with self.assertRaises(ValueError):validate(p)
        p=copy.deepcopy(self.p);p["zones"][0]["parent"]="west-gallery"
        with self.assertRaises(ValueError):validate(p)
        p=copy.deepcopy(self.p);p["worldId"]="other"
        with self.assertRaises(ValueError):compile_composition(self.v,self.eco,p,self.idx)
        e=copy.deepcopy(self.eco);e["volumeSha256"]="0"*64
        e["planDigest"]=digest({k:v for k,v in e.items() if k!="planDigest"})
        with self.assertRaises(ValueError):compile_composition(self.v,e,self.p,self.idx)
    def test_atmosphere_blend(self):
        p=validate(self.p)
        s=atmosphere_at(p,(34,14,34))
        self.assertEqual(s["zoneId"],"east-gallery")
        self.assertEqual(s["weights"],{"lab":.5,"east-gallery":.5})
        self.assertAlmostEqual(s["audioCueGains"]["cave-air"],.375)
        self.assertFalse(s["audioAssetsResolved"])
        s=atmosphere_at(p,(40,14,34))
        self.assertEqual(s["weights"]["east-gallery"],1)
    def test_exact_trace_blocks_terrain_and_props(self):
        b=[0,0,0,16,4,4]
        v=Volume([make_packet("lab",b,bytes([0,0,0,1,255,0,0,0,0,1,255,0]))],b)
        req={"id":"view","originCell":[0,0,0],"required":True}
        target={"id":"target","cell":[3,0,0]}
        r=trace(v,req,target,[])
        self.assertFalse(r["visible"]);self.assertEqual(r["firstObstruction"]["kind"],"terrain_or_liquid")
        v=Volume([make_packet("lab",b,bytes([0,0,0]*3+[1,255,0]))],b)
        self.assertTrue(trace(v,req,target,[])["visible"])
        self.assertFalse(trace(v,req,target,[{"id":"prop","bodyBounds":[6,1,1,7,3,3]}])["visible"])
        self.assertIsNone(segment_hit((0,0,0),(4,4,4),(0,4,0,1,5,1)))
    def test_required_vista_blocks_plan(self):
        p=copy.deepcopy(self.p)
        # Ray through roof-adjacent pillar from east gallery into west wall.
        p["vistas"][0]["originCell"]=[14,2,12]
        p["landmarks"][0]["cell"]=[0,2,12]
        r=compile_composition(self.v,self.eco,p,self.idx)
        self.assertEqual(r["status"],"blocked")
        self.assertEqual(r["blockedRequiredVistas"],["gallery-view"])
    def test_digest_and_evidence(self):
        self.assertEqual(self.r["compositionDigest"],digest({k:v for k,v in self.r.items() if k!="compositionDigest"}))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"out";m=output(self.r,path,self.proof)
            self.assertFalse(m["clientRendered"])
            self.assertTrue((path/"composition.png").is_file())
            self.assertEqual(json.loads((path/"integrated-pipeline.json").read_text()),self.proof)
            with self.assertRaises(ValueError):output(self.r,path)
if __name__=="__main__":unittest.main()
