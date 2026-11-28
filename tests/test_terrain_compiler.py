"""R08 offline compilation, patch/restore, native receipt guards and CAS handoff."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World,load
from terrain_compiler import *
from terrain_native_probe import config,compose,validate_result
from world_repository import Store

FIX=ROOT/"games/maps/light-in-the-abyss/docs/fixtures"
PROJECT="light-in-the-abyss"
def world():return World(load(FIX/"spatial-lab.json"))
def cfg():return load(FIX/"voxel-lab-profile.json")

class CompilerTests(unittest.TestCase):
    def test_seam_all_axes(self):
        w=world();c=cfg()
        a=compile_chunk(w,(0,0,0),c,include_halo=True)
        for k in ((-1,0,0),(0,-1,0),(0,0,-1)):
            r=compare(a,compile_chunk(w,k,c,include_halo=True))
            self.assertTrue(r["equal"]);self.assertGreater(r["sharedCells"],0)

    def test_solid_liquid_and_air_channels(self):
        p=compile_chunk(world(),(0,0,0),cfg())
        data=decode(p)
        s=channel_stats(p)
        self.assertGreater(s["solidVoxels"],0)
        self.assertGreater(s["liquidVoxels"],0)
        self.assertTrue(all(s+l<=255 for s,l in zip(data[1::3],data[2::3])))
        self.assertTrue(all((m==0)==(s==0) for m,s in zip(data[::3],data[1::3])))
        self.assertGreater(s["materials"].get("Grass",0),0)

    def test_subvoxel_fraction(self):
        s={"schemaVersion":1,"worldId":"half","seed":0,"bounds":[0,0,0,16,16,16],"chunkCells":4,"haloCells":1,"bandStuds":4,
           "nodes":[{"id":"layer","kind":"layer","parent":None,"bounds":[0,0,0,16,16,16]}],
           "features":[{"id":"block","node":"layer","order":0,"op":"union","shape":{"kind":"box","bounds":[0,0,0,16,2,16]}}]}
        w=World(s);c={"schemaVersion":1,"samplesPerAxis":4,"defaultMaterial":"Rock","materialVolumes":[],"waterVolumes":[]}
        p=compile_chunk(w,(0,0,0),c)
        d=decode(p);self.assertEqual(d[coord_index(p,(1,0,1))+1],128)
        self.assertEqual(d[coord_index(p,(1,1,1))+1],0)

    def test_cave_and_island_survive_compilation(self):
        w=world();c=cfg()
        p=compile_chunk(w,(0,0,0),c);d=decode(p)
        self.assertEqual(d[coord_index(p,(0,0,0))+1],0)
        self.assertGreater(d[coord_index(p,(0,5,0))+1],0)
        island=compile_chunk(w,(1,1,1),c)
        self.assertGreater(decode(island)[coord_index(island,(12,12,12))+1],0)

    def test_determinism_core_and_halo(self):
        w=world();c=cfg();a=compile_chunk(w,(0,0,0),c)
        self.assertEqual(a,compile_chunk(w,(0,0,0),c))
        self.assertTrue(compare(a,compile_chunk(w,(0,0,0),c,include_halo=True))["equal"])

    def test_local_edit_patch_and_reverse(self):
        w=world();c=cfg();a=compile_chunk(w,(0,0,0),c)
        c["materialVolumes"]=[{"bounds":[0,0,0,16,32,16],"material":"Sand"}]
        b=compile_chunk(w,(0,0,0),c)
        p=patch(a,b);self.assertGreater(len(p["changes"]),0)
        out=apply_patch(a,p);self.assertEqual(decode(out),decode(b))
        self.assertEqual(decode(apply_patch(out,p,reverse=True)),decode(a))
        changed={x["index"] for x in p["changes"]}
        ad,bd=decode(a),decode(b)
        self.assertTrue(all(ad[i*3:i*3+3]==bd[i*3:i*3+3] for i in range(len(ad)//3) if i not in changed))
        with self.assertRaises(ValueError):apply_patch(b,p)

    def test_patch_tampering_and_scope(self):
        w=world();c=cfg();a=compile_chunk(w,(0,0,0),c)
        c["defaultMaterial"]="Mud";b=compile_chunk(w,(0,0,0),c)
        p=patch(a,b);p["changes"][0]["after"]=[0,0,0]
        with self.assertRaises(ValueError):apply_patch(a,p)
        with self.assertRaises(ValueError):patch(a,compile_chunk(w,(1,0,0),c))

    def test_bad_packet_profile(self):
        p=compile_chunk(world(),(0,0,0),cfg());p["payloadSha256"]="0"*64
        with self.assertRaises(ValueError):decode(p)
        c=cfg();c["defaultMaterial"]="Water"
        with self.assertRaises(ValueError):compile_chunk(world(),(0,0,0),c)

    def test_unaffected_chunk_dependency(self):
        w=world();c=cfg();a=compile_chunk(w,(-4,-4,-4),c)
        c["materialVolumes"].append({"bounds":[0,0,0,4,4,4],"material":"Sand"})
        self.assertEqual(a,compile_chunk(w,(-4,-4,-4),c))

    def test_cas_restore_exact_bytes(self):
        a=compile_chunk(world(),(0,0,0),cfg())
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/"source";src.mkdir()
            raw=canonical(a);(src/"chunk.json").write_bytes(raw)
            cas=Store(root/"cas")
            proof=cas.snapshot(src,{"schemaVersion":1,"project":PROJECT,"sourceCommit":"a"*40,"parent":None,"coverage":"generated_world","files":[{"path":"chunk.json","role":"world"}]})
            cas.restore(proof["snapshotId"],root/"out")
            self.assertEqual((root/"out/chunk.json").read_bytes(),raw)
            self.assertEqual(decode(json.loads(raw)),decode(a))

    def test_native_receipt_guards(self):
        p=compile_chunk(world(),(0,0,0),cfg())
        target={"environment":"staging","universeId":"1","placeId":"2"}
        c=config(target,"roundtrip",p["bounds"],p)
        self.assertNotIn("__RS_VOXEL_CONFIG__",compose(c))
        r={**{k:c[k] for k in ("universeId","placeId","mode","bounds")},"schemaVersion":1,"loadedVersion":5,
           "rows":c["rows"],"saved":False,"published":False,"noSessionWrites":False,"attemptSucceeded":True,"restored":True,"haloUnchanged":True}
        self.assertEqual(validate_result(r,c,5,p["worldId"],p)["status"],"roundtrip_pass")
        self.assertEqual(validate_result({**r,"restored":False},c,5,p["worldId"],p)["status"],"roundtrip_failed")
        with self.assertRaises(ValueError):validate_result(r,c,6,p["worldId"],p)
        with self.assertRaises(ValueError):config({**target,"environment":"production"},"read",p["bounds"])

    def test_native_material_quantization_mismatch(self):
        p=compile_chunk(world(),(0,0,0),cfg())
        c=config({"environment":"staging","universeId":"1","placeId":"2"},"roundtrip",p["bounds"],p)
        rows=copy.deepcopy(c["rows"])
        i=next(i for i,v in enumerate(rows) if v[1]>0)
        rows[i]=["Air",0,0]
        r={**{k:c[k] for k in ("universeId","placeId","mode","bounds")},"schemaVersion":1,"loadedVersion":5,"rows":rows,
           "saved":False,"published":False,"noSessionWrites":False,"attemptSucceeded":True,"restored":True,"haloUnchanged":True}
        self.assertEqual(validate_result(r,c,5,p["worldId"],p)["status"],"roundtrip_failed")

if __name__=="__main__":unittest.main()
