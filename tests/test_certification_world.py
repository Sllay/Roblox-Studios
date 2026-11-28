"""R20 integration test; laboratory evidence, not a published or engine-rendered Place."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import composition_atmosphere as composition
import ecology_compiler as ecology
import regional_runtime as regional
import release_safety as release
import project_context as context
import deploy
from spatial_core import canonical,digest,load
from terrain_compiler import CODES,coord_index,decode,make_packet,patch,apply_patch
from world_observatory import Volume,difference,section
from world_repository import Store

PROJECT="light-in-the-abyss"
FIX=ROOT/"games/maps"/PROJECT/"docs/fixtures"

class CertificationWorldTests(unittest.TestCase):
    def test_integrated_generation_edit_restore(self):
        v,eco,comp,proof,index,packets=composition.lab(FIX,include_packets=True)
        v2,eco2,comp2,proof2,_,packets2=composition.lab(FIX,include_packets=True)
        self.assertEqual((v.receipt(),eco,comp,proof,packets),(v2.receipt(),eco2,comp2,proof2,packets2))
        self.assertTrue(v.receipt()["completeCoverage"])
        self.assertEqual(comp["status"],"offline_pass")
        self.assertTrue(proof["solidPreserved"] and proof["liquidPreserved"])
        self.assertGreater(proof["wetCells"],0)
        self.assertEqual(set(eco["countsBySurface"]),{"floor","wall","ceiling"})
        # A real support voxel in the generated laboratory, not a synthetic unrelated packet.
        cell=tuple(eco["placements"][0]["supportCell"])
        old=next(p for p in packets if all(p["bounds"][i]//4<=cell[i]<p["bounds"][i+3]//4 for i in range(3)))
        offset=coord_index(old,cell)
        data=bytearray(decode(old))
        self.assertIn(data[offset],(CODES["Rock"],CODES["Ground"]))
        data[offset]=CODES["Ground"] if data[offset]==CODES["Rock"] else CODES["Rock"]
        new=make_packet(old["worldId"],old["bounds"],data,evidence="offline_patched")
        delta=patch(old,new)
        self.assertEqual(len(delta["changes"]),1)
        journal,edited=regional.build(packets,"r20-lab-v1",[{"operationId":"paint-support","patch":delta}])
        self.assertEqual(regional.replay(packets,journal),edited)
        self.assertEqual(regional.baseline(regional.reverse(edited,journal,packets))[2],regional.baseline(packets)[2])
        with self.assertRaises(ValueError):apply_patch(new,delta)
        changed=Volume(edited,v.bounds)
        diff=difference(v,changed)
        self.assertTrue(diff["completeComparison"])
        self.assertEqual(diff["channelChanges"].get("material"),1)
        self.assertEqual(diff["channelChanges"].get("solid",0),0)
        self.assertEqual(diff["channelChanges"].get("liquid",0),0)
        self.assertNotEqual(section(v,"y",cell[1]),section(changed,"y",cell[1]))
        profile=load(FIX/"composition-profile.json")
        ep=load(FIX/"composition-environment.json")
        ec=load(FIX/"ecology-profile.json")
        ec["reservedBounds"] += [x["bounds"] for x in composition.vista_reservations(composition.validate(profile))]
        for rule in ec["rules"]:rule["materials"]=["Rock","Ground"]
        revised=ecology.plan(changed,ep,ec,index)
        revised_comp=composition.compile_composition(changed,revised,profile,index)
        self.assertEqual(revised_comp["status"],"offline_pass")
        # Material eligibility is unchanged; placement identity/anchor must be stable.
        self.assertEqual([(x["id"],x["anchorStuds"]) for x in eco["placements"]],
                         [(x["id"],x["anchorStuds"]) for x in revised["placements"]])
        reconciliation=ecology.reconcile(eco,revised,list(v.bounds))
        self.assertEqual(reconciliation["status"],"review_required")
        self.assertFalse(reconciliation["remoteMutationAuthorized"])
        self.assertFalse(revised_comp["runtimeApplied"])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            src=root/"source";src.mkdir()
            def write(name,value):
                (src/name).write_bytes(canonical(value)+b"\n")
            def snapshot(parent):
                files=[{"path":p.name,"role":"world" if p.name=="packets.json" else "evidence"}
                       for p in sorted(src.iterdir())]
                return store.snapshot(src,{"schemaVersion":1,"project":PROJECT,
                    "sourceCommit":context.head(),"parent":parent,"coverage":"generated_world","files":files})["snapshotId"]
            store=Store(root/"cas")
            write("packets.json",packets);write("ecology.json",eco);write("composition.json",comp);write("generation.json",proof)
            before=snapshot(None)
            write("packets.json",edited);write("ecology.json",revised);write("composition.json",revised_comp)
            write("delta.json",journal);write("diff.json",diff);write("reconcile.json",reconciliation)
            release_info=None
            release_dir=os.environ.get("R20_RELEASE_BUNDLE")
            if release_dir:
                bundle=Path(release_dir).resolve()
                manifest,build,rollback=release.verify_bundle(bundle)
                self.assertEqual(manifest["sourceCommit"],context.head())
                games,targets=deploy.load_all()
                plan=release.plan(bundle,"staging",games,targets)
                self.assertEqual(plan["status"],"blocked")
                self.assertFalse(plan["remoteMutationAuthorized"])
                release_info={"sourceCommit":manifest["sourceCommit"],"artifact":build["artifact"],
                    "bundleDigest":manifest["receiptDigest"],"rollbackDigest":rollback["receiptDigest"],
                    "planDigest":plan["receiptDigest"],"labEmbeddedInPlace":False}
                write("release-binding.json",release_info)
                for name in ("manifest.json","build.json","rollback.json","candidate.rbxlx","rollback-rehearsal.zip"):
                    shutil.copyfile(bundle/name,src/("release-"+name))
            after=snapshot(before)
            self.assertIn("packets.json",store.diff(before,after)["changed"])
            export=root/"world-history.zip";transfer=store.export(after,export)
            other=Store(root/"independent")
            other.import_bundle(export,after,transfer["bundleSha256"])
            for id,expected in ((before,packets),(after,edited)):
                destination=root/("restore-"+id);other.restore(id,destination)
                restored=json.loads((destination/"packets.json").read_text())
                self.assertEqual(restored,expected)
                self.assertEqual(Volume(restored,v.bounds).receipt()["volumeSha256"],
                                 Volume(expected,v.bounds).receipt()["volumeSha256"])
            handoff=context.build(PROJECT,"validar workspace",store=other.root,snapshots=[before,after])
            self.assertTrue(context.verify(handoff,store=other.root)["verified"])
            self.assertFalse(handoff["remoteMutationAuthorized"])
            receipt={"schemaVersion":1,"sourceCommit":context.head(),"knownCells":v.known,
                "packetCount":len(packets),"baselineVolumeSha256":v.receipt()["volumeSha256"],
                "editedVolumeSha256":changed.receipt()["volumeSha256"],"generation":proof,
                "materialChanges":1,"solidChanges":0,"liquidChanges":0,"deltaDigest":journal["journalDigest"],
                "baselineSnapshotId":before,"editedSnapshotId":after,"bundleSha256":transfer["bundleSha256"],
                "handoffDigest":handoff["contextDigest"],"release":release_info,"engineVerified":False,
                "clientVerified":False,"remoteMutationAuthorized":False}
            receipt["receiptDigest"]=digest(receipt)
            out=os.environ.get("R20_EVIDENCE_DIR")
            if out:
                self.assertIsNotNone(release_info)
                dest=Path(out).resolve();dest.mkdir(parents=True,exist_ok=False)
                shutil.copyfile(export,dest/"world-history.zip")
                (dest/"receipt.json").write_bytes(canonical(receipt)+b"\n")
                (dest/"handoff.json").write_bytes(canonical(handoff)+b"\n")
                print("CERTIFICATION_R20_PASS "+json.dumps(receipt))
if __name__=="__main__":unittest.main()
