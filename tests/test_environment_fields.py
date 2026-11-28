"""R11 environmental field and material-only invariants."""
import copy
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from environment_fields import *
from geology_operators import compile_recipes
from spatial_core import load
from terrain_compiler import compile_chunk
FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"

def profile():
    return {"schemaVersion":1,"solidThreshold":128,"liquidThreshold":128,"radiusCells":2,"skyPlaneStuds":20,
        "defaultBiome":{"id":"temperate","ambientMoisture":.2},"biomes":[],
        "rules":[{"id":"grass","material":"Grass","ranges":{"normalY":[.7,1],"lightExposure":[1,1]}}]}

def fixture(roof=False,water=False):
    b=[0,0,0,20,20,20];d=[]
    for x,y,z in itertools.product(range(5),repeat=3):
        d.extend([1,255,0] if y==1 or roof and y==3 else [0,0,255] if water and (x,y,z)==(3,2,2) else [0,0,0])
    return make_packet("lab",b,bytes(d))

class EnvironmentTests(unittest.TestCase):
    def test_floor_ceiling_and_light(self):
        p=fixture(roof=True);e=Environment(Volume([p],p["bounds"]),profile())
        # Two-sided slab: central gradient cancels. Test lower face by filling above.
        self.assertEqual(e.sample((2,1,2))["lightExposure"],0)
        self.assertEqual(e.sample((2,3,2))["lightExposure"],1)
        self.assertIsNone(e.sample((2,1,2))["normal"])
        self.assertEqual(e.sample((2,2,2))["lightExposure"],0)

    def test_surface_orientation(self):
        b=[0,0,0,20,20,20]
        d=bytes(v for x,y,z in itertools.product(range(5),repeat=3) for v in ([1,255,0] if y<=1 or y>=3 else [0,0,0]))
        p=make_packet("lab",b,d);e=Environment(Volume([p],b),profile())
        self.assertAlmostEqual(e.sample((2,1,2))["normalY"],1)
        self.assertAlmostEqual(e.sample((2,3,2))["normalY"],-1)
        self.assertEqual(e.sample((2,3,2))["slopeDegrees"],180)
        self.assertEqual(e.sample((2,1,2))["surfaceDepthStuds"],4)

    def test_moisture_and_biome(self):
        p=fixture(water=True);cfg=profile()
        cfg["biomes"]=[{"id":"wet","bounds":[4,0,4,16,20,16],"ambientMoisture":.4}]
        e=Environment(Volume([p],p["bounds"]),cfg)
        f=e.sample((2,2,2))
        self.assertEqual(f["biome"],"wet")
        self.assertEqual(f["waterDistanceStuds"],4)
        self.assertEqual(f["moisture"],.5)
        self.assertEqual(e.sample((3,2,2))["moisture"],1)
        self.assertEqual(e.sample((2,4,2))["biome"],"wet")

    def test_unknown_light_and_moisture(self):
        p=make_packet("lab",[4,4,4,8,8,8],bytes([1,255,0]))
        e=Environment(Volume([p],[0,0,0,20,20,20]),profile())
        f=e.sample((1,1,1))
        self.assertIsNone(f["moisture"]);self.assertIsNone(f["normal"])
        self.assertIsNone(f["lightExposure"])
        self.assertIsNone(e.sample((2,2,2)))
        cfg=profile();cfg["rules"]=[{"id":"uncertain","material":"Grass","ranges":{"moisture":[0,1]}},{"id":"fallback","material":"Sand","ranges":{}}]
        e=Environment(Volume([p],[0,0,0,20,20,20]),cfg)
        out,_,proof=paint(e,p)
        self.assertEqual(decode(out),decode(p))
        self.assertEqual(proof["decisions"],{"unresolved:uncertain":1})

    def test_paint_preserves_channels_and_inverse(self):
        p=fixture(water=True);cfg=profile()
        cfg["rules"]=[{"id":"soil","material":"Ground","ranges":{}}]
        e=Environment(Volume([p],p["bounds"]),cfg)
        out,ch,r=paint(e,p);a,b=decode(p),decode(out)
        self.assertGreater(r["changedMaterials"],0)
        self.assertEqual(a[1::3],b[1::3]);self.assertEqual(a[2::3],b[2::3])
        self.assertEqual(decode(apply_patch(out,ch,reverse=True)),a)
        self.assertEqual(paint(e,p),(out,ch,r))
        with self.assertRaises(ValueError):paint_targets(e,[p,p])
        with self.assertRaises(ValueError):paint(e,out)

    def test_seam_with_sufficient_context(self):
        p=fixture(water=True);cfg=profile()
        # Crop only the paint target; keep field context identical.
        data=decode(p);rows=dict(cell_rows(p,data))
        b=[4,4,4,16,16,16]
        cropped=make_packet("lab",b,bytes(x for k in itertools.product(range(1,4),repeat=3) for x in rows[k]))
        env=Environment(Volume([p],p["bounds"]),cfg)
        full,_,_=paint(env,p);small,_,_=paint(env,cropped)
        f=dict(cell_rows(full))
        self.assertTrue(all(f[k]==v for k,v in cell_rows(small)))

    def test_bad_profiles_and_scope(self):
        cfg=profile();cfg["rules"][0]["material"]="Water"
        with self.assertRaises(ValueError):validate_profile(cfg)
        cfg=profile();cfg["rules"][0]["ranges"]={"normalY":[1,-1]}
        with self.assertRaises(ValueError):validate_profile(cfg)
        cfg=profile();cfg["skyPlaneStuds"]=3
        with self.assertRaises(ValueError):validate_profile(cfg)
        p=fixture();e=Environment(Volume([p],p["bounds"]),profile())
        other=make_packet("other",p["bounds"],decode(p))
        with self.assertRaises(ValueError):paint(e,other)

    def test_integrated_geology_environment_bundle(self):
        w,_=compile_recipes(load(FIX/"geology-base.json"),load(FIX/"geology-recipes.json"))
        p=load(FIX/"geology-profile.json")
        roi=[-32,-32,-32,32,32,32]
        packets=[compile_chunk(w,k,p) for k in w.chunk_keys(roi)]
        e=Environment(Volume(packets,roi),load(FIX/"environment-profile.json"))
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"evidence";r=publish_bundle(e,packets,out)
            self.assertGreater(r["changedMaterials"],0)
            self.assertTrue(all(x["solidPreserved"] and x["liquidPreserved"] and x["inverseVerified"] for x in r["targets"]))
            self.assertFalse(r["clientRendered"])
            self.assertEqual(r["manifestDigest"],digest({k:v for k,v in r.items() if k!="manifestDigest"}))
            self.assertEqual(json.loads((out/"manifest.json").read_text()),r)
            for f in r["files"]:
                self.assertEqual(hashlib.sha256((out/f["path"]).read_bytes()).hexdigest(),f["sha256"])
if __name__=="__main__":unittest.main()
