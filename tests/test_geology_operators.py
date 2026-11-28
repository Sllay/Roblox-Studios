import copy
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World,load,seam,decode_chunk,invalidation
from geology_operators import compile_recipes,route,inspect_lab
from terrain_compiler import make_packet
from world_observatory import Volume
FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"
def fixture():
    return load(FIX/"geology-base.json"),load(FIX/"geology-recipes.json")
class GeologyTests(unittest.TestCase):
    def test_all_recipes_and_determinism(self):
        b,r=fixture();w,proof=compile_recipes(b,r)
        self.assertEqual(len(proof["recipes"]),7)
        r["recipes"].reverse()
        v,p=compile_recipes(b,r)
        self.assertEqual(w.world_digest,v.world_digest)
        self.assertEqual(proof,p)
    def test_geometric_features(self):
        w,_=compile_recipes(*fixture())
        for p in [(-40,16,-40),(40,-12,-40),(0,18,0),(-12,-12,0),(10,12,40),(40,36,40),(50,-8,40)]:
            self.assertLess(w.density(p),0,p)
        for p in [(-40,-8,-40),(0,-12,0),(10,0,40),(40,20,40),(26,-8,40),(40,4,-40)]:
            self.assertGreater(w.density(p),0,p)
    def test_new_shapes_culling_seams(self):
        w,_=compile_recipes(*fixture())
        for a,b in [((-1,0,0),(0,0,0)),((1,0,1),(1,1,1)),((-2,-1,-2),(-1,-1,-2))]:
            left=w.chunk(a);right=w.chunk(b)
            self.assertTrue(seam(left,right)["equal"])
            for cell,val in decode_chunk(*left).items():
                self.assertAlmostEqual(val,w.density(tuple(x*4+2 for x in cell)),places=5)
    def test_local_edit_keeps_other_chunk(self):
        b,r=fixture();w,_=compile_recipes(b,r);r=copy.deepcopy(r)
        next(x for x in r["recipes"] if x["id"]=="island")["parameters"]["radii"][1]=10
        v,_=compile_recipes(b,r)
        self.assertEqual(w.chunk((-4,-3,-4)),v.chunk((-4,-3,-4)))
        self.assertIn([1,1,1],invalidation(w,v)["chunks"])
    def test_reject_slots_and_invalid_arch(self):
        b,r=fixture();r["recipes"][1]["orderBase"]=105
        with self.assertRaises(ValueError):compile_recipes(b,r)
        b,r=fixture();r["recipes"][2]["parameters"]["openingRadius"]=15
        with self.assertRaises(ValueError):compile_recipes(b,r)
    def test_route_unknown_and_blocked(self):
        req={"id":"test","start":[0,0,0],"end":[2,0,0],"kind":"dry_air","solidThreshold":128,"liquidThreshold":128,"clearanceCells":0}
        a=make_packet("lab",[0,0,0,4,4,4],bytes([0,0,0]))
        b=make_packet("lab",[8,0,0,12,4,4],bytes([0,0,0]))
        v=Volume([a,b],[0,0,0,12,4,4])
        self.assertFalse(route(v,req)["connected"])
        full=make_packet("lab",[0,0,0,12,4,4],bytes([0,0,0]*3))
        self.assertTrue(route(Volume([full],full["bounds"]),req)["connected"])
        req["clearanceCells"]=1
        self.assertFalse(route(Volume([full],full["bounds"]),req)["connected"])
    def test_compiled_lab(self):
        w,_=compile_recipes(*fixture())
        _,proof=inspect_lab(w,load(FIX/"geology-profile.json"),load(FIX/"geology-routes.json"))
        self.assertTrue(proof["volume"]["completeCoverage"])
        self.assertTrue(proof["allConnected"])
        self.assertFalse(proof["runtimeTraversabilityCertified"])
if __name__=="__main__":unittest.main()
