"""T1-R01 canonical manifest mirror, existing spatial contract and cumulative context."""
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import project_context
from spatial_core import World
BASE=ROOT/"games/maps/light-in-the-abyss"
SRC=BASE/"game/places/main/src"
def lua(v):
    if isinstance(v,bool):return str(v).lower()
    if isinstance(v,str):return json.dumps(v,ensure_ascii=False)
    if isinstance(v,int):return str(v)
    if isinstance(v,list):return "{"+",".join(map(lua,v))+"}"
    return "{"+",".join(k+"="+lua(v[k]) for k in sorted(v))+"}"
class FoundationTests(unittest.TestCase):
    def test_manifest_mirror_and_streaming(self):
        m=json.loads((BASE/"docs/WORLD_MANIFEST.json").read_text())
        state=json.loads((BASE/"WORLD_STATE.json").read_text())
        self.assertEqual((SRC/"ReplicatedStorage/WorldManifest.luau").read_text(),
            "-- Generated mirror of docs/WORLD_MANIFEST.json; verified in CI.\nreturn "+lua(m)+"\n")
        self.assertEqual(state["world"]["candidateBounds"],m["bounds"])
        self.assertEqual(state["world"]["version"],m["worldVersion"])
        self.assertEqual(state["world"]["seed"],m["seed"])
        self.assertIsNone(state["world"]["coordinateEnvelope"])
        self.assertEqual(state["world"]["chunkSize"],m["chunkCells"]*m["voxelStuds"])
        self.assertFalse(m["geometryGenerated"] or m["engineVerified"] or m["remoteMutationAuthorized"])
        self.assertEqual([x["id"] for x in m["layers"]],["l"+str(i) for i in range(1,8)])
        self.assertEqual([x["displayName"] for x in m["layers"]],["L"+str(i) for i in range(1,8)])
        self.assertEqual([(x["id"],x["displayName"]) for x in state["world"]["layers"]],[(x["id"],x["displayName"]) for x in m["layers"]])
        self.assertTrue(all("bounds" not in x for x in m["layers"][1:]))
        w=World({"schemaVersion":1,"worldId":m["worldId"],"seed":m["seed"],"bounds":m["bounds"],
            "chunkCells":m["chunkCells"],"haloCells":m["haloCells"],"bandStuds":8,
            "nodes":[{"id":m["layers"][0]["id"],"kind":"layer","parent":None,"bounds":m["bounds"]}],"features":[]})
        self.assertEqual(w.owner((-1,-1,-1)),(-1,-1,-1))
        tree=json.loads((BASE/"game/places/main/default.project.json").read_text())["tree"]
        props=tree["Workspace"]["$properties"]
        self.assertTrue(props["StreamingEnabled"])
        self.assertEqual(props["StreamingMinRadius"],m["streaming"]["minRadius"])
        self.assertEqual(props["StreamingTargetRadius"],m["streaming"]["targetRadius"])
        self.assertEqual(props["StreamingIntegrityMode"],m["streaming"]["integrityMode"])
    def test_historical_handoff(self):
        p=project_context.build("light-in-the-abyss","validar workspace")
        state=json.loads((BASE/"WORLD_STATE.json").read_text())
        self.assertEqual(p["engineering"]["currentRun"],state["engineering"]["currentRun"])
        self.assertGreaterEqual(p["engineering"]["completed"],21)
        self.assertGreaterEqual(p["engineering"]["total"],30)
        self.assertTrue(any(r["id"]=="T0-R20" and r["status"]=="complete" for r in p["engineering"]["runs"]))
        self.assertTrue(project_context.verify(p)["verified"])
        self.assertFalse(p["remoteMutationAuthorized"])
if __name__=="__main__":unittest.main()
