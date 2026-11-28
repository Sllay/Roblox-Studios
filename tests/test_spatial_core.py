"""R07 volumetric contract and deterministic chunk/halo regression."""
import copy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World,decode_chunk,seam,invalidation,noise
from spatial_envelope_probe import validate
from deploy import WorkspaceError

def spec():
    return {"schemaVersion":1,"worldId":"fixture","seed":712,"bounds":[-128,-128,-128,128,128,128],
        "chunkCells":8,"haloCells":2,"bandStuds":8,
        "nodes":[{"id":"l1","kind":"layer","parent":None,"bounds":[-128,-128,-128,128,128,128]},
                 {"id":"r1","kind":"region","parent":"l1","bounds":[-96,-96,-96,96,96,96]},
                 {"id":"s1","kind":"structure","parent":"r1","bounds":[-80,-80,-80,80,80,80]}],
        "features":[{"id":"rock","node":"s1","order":1,"op":"union","shape":{"kind":"box","bounds":[-20,-40,-20,20,40,20]}},
                    {"id":"cave","node":"s1","order":2,"op":"subtract","shape":{"kind":"capsule","a":[-35,0,0],"b":[35,0,0],"radius":8}},
                    {"id":"island","node":"s1","order":3,"op":"union","shape":{"kind":"sphere","center":[48,48,48],"radius":9}}]}
class SpatialTests(unittest.TestCase):
    def test_negative_coordinates_and_half_open_owner(self):
        w=World(spec())
        self.assertEqual(w.owner((-0.001,0,0)),(-1,0,0))
        self.assertEqual(w.owner((0,0,0)),(0,0,0))
        self.assertEqual(w.owner((-32,-32,-32)),(-1,-1,-1))
        self.assertEqual(w.chunk_keys((-32,-32,-32,0,0,0)),[(-1,-1,-1)])
        with self.assertRaises(ValueError):w.owner((128,0,0))

    def test_volumetric_cave_and_floating_island(self):
        w=World(spec())
        self.assertGreater(w.density((0,0,0)),0)
        self.assertLess(w.density((0,-20,0)),0)
        self.assertLess(w.density((0,20,0)),0)
        self.assertLess(w.density((48,48,48)),0)
        self.assertGreater(w.density((48,24,48)),0)
        self.assertGreater(w.density((48,72,48)),0)

    def test_multiple_vertical_surfaces(self):
        w=World(spec());r=w.crossings((0,60,0),(0,-60,0))
        self.assertEqual(len(r["hits"]),4)
        self.assertEqual([x["enterSolid"] for x in r["hits"]],[True,False,True,False])
        self.assertFalse(r["guaranteedComplete"])
        self.assertAlmostEqual(r["hits"][0]["position"][1],40,places=3)
        self.assertGreater(r["hits"][0]["normal"][1],.99)
        self.assertLess(r["hits"][1]["normal"][1],-.99)

    def test_adjacent_all_axes_and_negative_seams(self):
        w=World(spec())
        for a,b in [((-1,0,0),(0,0,0)),((0,-1,0),(0,0,0)),((0,0,-1),(0,0,0)),((-1,-1,-1),(0,0,0))]:
            r=seam(w.chunk(a),w.chunk(b))
            self.assertGreater(r["sharedSamples"],0)
            self.assertTrue(r["equal"])

    def test_culling_matches_global_density(self):
        w=World(spec())
        for k in [(-1,-1,-1),(0,0,0),(1,1,1),(-4,-4,-4)]:
            m,d=w.chunk(k)
            for cell,v in decode_chunk(m,d).items():
                p=tuple(x*4+2 for x in cell)
                self.assertAlmostEqual(v,w.density(p),places=5)

    def test_determinism_and_order(self):
        s=spec();w=World(s)
        s["nodes"].reverse();s["features"].reverse();other=World(s)
        self.assertEqual(w.world_digest,other.world_digest)
        self.assertEqual(w.chunk((0,0,0)),other.chunk((0,0,0)))

    def test_local_edit_only_dirty_chunks(self):
        s=spec();old=World(s);s=copy.deepcopy(s)
        s["features"][2]["shape"]["radius"]=11
        new=World(s);r=invalidation(old,new)
        self.assertFalse(r["fullRebuild"])
        self.assertIn([1,1,1],r["chunks"])
        self.assertNotIn([-4,-4,-4],r["chunks"])
        self.assertEqual(old.chunk((-4,-4,-4)),new.chunk((-4,-4,-4)))
        self.assertNotEqual(old.chunk((1,1,1))[0]["dependencyDigest"],new.chunk((1,1,1))[0]["dependencyDigest"])

    def test_removed_feature_invalidates_previous_support(self):
        s=spec();old=World(s);s["features"].pop();new=World(s)
        self.assertIn([1,1,1],invalidation(old,new)["chunks"])

    def test_seed_change_full_rebuild(self):
        s=spec();a=World(s);s["seed"]+=1
        self.assertTrue(invalidation(a,World(s))["fullRebuild"])

    def test_noise_repeatability(self):
        p=(3.125,-4.5,10)
        self.assertEqual(noise(12,p,8),noise(12,p,8))
        self.assertNotEqual(noise(12,p,8),noise(13,p,8))
        s=spec();s["features"][0]["noise"]={"amplitude":2,"wavelength":8,"seedOffset":1}
        w=World(s)
        self.assertTrue(seam(w.chunk((-1,0,0)),w.chunk((0,0,0)))["equal"])

    def test_reject_malformed_graph_and_geometry(self):
        edits=[lambda s:s["nodes"][1].update(parent="s1"),
               lambda s:s["nodes"][2].update(bounds=[-120,-80,-80,80,80,80]),
               lambda s:s["features"][0].update(order=2),
               lambda s:s["features"][2]["shape"].update(radius=float("nan")),
               lambda s:s.update(chunkCells=7),lambda s:s.update(haloCells=0),
               lambda s:s.update(bounds=[-128,-128,-128,127,128,128])]
        for edit in edits:
            s=spec();edit(s)
            with self.assertRaises(ValueError):World(s)

    def test_corrupt_chunk_and_query_limits(self):
        w=World(spec());m,d=w.chunk((0,0,0))
        with self.assertRaises(ValueError):decode_chunk(m,d[:-1]+bytes([d[-1]^1]))
        with self.assertRaises(ValueError):w.crossings((0,0,0),(0,0,0))
        with self.assertRaises(ValueError):w.crossings((0,0,0),(10,0,0),0)

    def test_envelope_receipt_scope(self):
        target={"universeId":"1","placeId":"2"}
        r={"schemaVersion":1,"universeId":"1","placeId":"2","loadedVersion":5,"noPlaceWrites":True,"physicsTested":False,"clientTested":False,"resolution":4,"readings":[{"ok":True}]*7,"precision":[{}]*7}
        self.assertTrue(validate(r,target,5)["allReadProbesPassed"])
        with self.assertRaises(WorkspaceError):validate(r,target,6)
        with self.assertRaises(WorkspaceError):validate({**r,"noPlaceWrites":False},target,5)

if __name__=="__main__":unittest.main()
