"""R09 multi-packet coverage, projections, diffs, and real compiled laboratory."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from PIL import Image
from spatial_core import World,load,digest
from terrain_compiler import make_packet,compile_chunk
from world_observatory import *

FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"
def packet(b,data,world="lab"):
    return make_packet(world,b,bytes(data))

class ObservatoryTests(unittest.TestCase):
    def test_unknown_not_air(self):
        v=Volume([packet([0,0,0,4,4,4],[1,255,0])],[0,0,0,4,8,4])
        self.assertEqual(v.receipt()["unknownCells"],1)
        self.assertEqual(projection(v,"y")["statuses"],["unknown_occlusion"])
        self.assertEqual(projection(v,"y","min")["depthStuds"],[2])
        self.assertEqual(section(v,"y",1)["values"],[UNKNOWN])

    def test_duplicate_overlap_and_conflict(self):
        p=packet([0,0,0,4,4,4],[1,255,0])
        self.assertEqual(Volume([p,p],p["bounds"]).known,1)
        q=packet(p["bounds"],[0,0,0])
        with self.assertRaises(ValueError):Volume([p,q],p["bounds"])
        with self.assertRaises(ValueError):Volume([p,packet(p["bounds"],[1,255,0],"other")],p["bounds"])

    def test_axis_and_negative_coordinates(self):
        b=[-4,-4,-4,4,4,4]
        p=packet(b,[1,255,0,0,0,0]*4)
        v=Volume([p],b)
        self.assertEqual(section(v,"z",-1)["values"],[(1,255,0)]*4)
        s=section(v,"x",-1)
        self.assertEqual(s["rowOrder"],"descending")
        self.assertEqual(s["values"],[(1,255,0),(0,0,0)]*2)
        self.assertEqual(projection(v,"z")["depthStuds"],[-2]*4)

    def test_column_cave(self):
        b=[0,-8,0,4,8,4]
        v=Volume([packet(b,[1,255,0,0,0,0,1,255,0,0,0,255])],b)
        self.assertEqual([r["kind"] for r in column_intervals(v,0,0)["intervals"]],["solid","air_or_below_threshold","solid","liquid"])

    def test_diff_scope_and_unknown(self):
        b=[0,0,0,4,12,4]
        a=Volume([packet([0,0,0,4,8,4],[1,255,0,0,0,0])],b)
        z=Volume([packet(b,[0,0,0,2,255,0,1,255,0])],b)
        r=difference(a,z)
        self.assertEqual(r["counts"],{"removed":1,"added":1,"unknown":1})
        self.assertEqual(r["changedBounds"],[0,0,0,4,8,4])
        self.assertFalse(r["completeComparison"])
        self.assertEqual(r["channelChanges"],{"material":2,"solid":2,"liquid":0})

    def test_budget_and_tamper(self):
        p=packet([0,0,0,4,4,4],[1,255,0])
        with self.assertRaises(ValueError):Volume([p],[0,0,0,2048,2048,2048])
        p["payloadSha256"]="0"*64
        with self.assertRaises(ValueError):Volume([p],p["bounds"])

    def test_compiled_lab_bundle(self):
        w=World(load(FIX/"spatial-lab.json"));cfg=load(FIX/"voxel-lab-profile.json")
        b=[-32,-32,-32,32,32,32]
        keys=list(itertools.product((-1,0),repeat=3))
        packets=[compile_chunk(w,k,cfg) for k in keys]
        a=Volume(packets,b)
        self.assertTrue(a.receipt()["completeCoverage"])
        intervals=column_intervals(a,0,0)["intervals"]
        self.assertGreaterEqual(len(intervals),3)
        cfg["waterVolumes"]=[]
        z=Volume([compile_chunk(w,k,cfg) for k in keys],b)
        self.assertGreater(difference(a,z)["channelChanges"]["liquid"],0)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"report";r=bundle(z,out,before=a,column=(0,0))
            self.assertFalse(r["clientRendered"])
            self.assertEqual(r["manifestDigest"],digest({k:v for k,v in r.items() if k!="manifestDigest"}))
            self.assertEqual(json.loads((out/"manifest.json").read_text()),r)
            for f in r["files"]:
                data=(out/f["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(),f["sha256"])
                if f["path"].endswith(".png"):
                    with Image.open(out/f["path"]) as im:im.verify()
            self.assertTrue((out/"isometric.png").is_file())
            self.assertTrue((out/"diff-y.png").is_file())
            with self.assertRaises(ValueError):bundle(z,out)

if __name__=="__main__":unittest.main()
