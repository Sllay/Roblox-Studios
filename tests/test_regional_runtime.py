import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from regional_runtime import build,replay,reverse,migrate,lab
from terrain_compiler import make_packet,patch,decode
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.b=[0,0,0,8,8,8];self.base=make_packet("test-world",self.b,bytes(24))
        d=bytearray(24);d[:3]=bytes([1,255,0]);self.after=make_packet("test-world",self.b,d)
        self.changes=[{"operationId":"edit-a","patch":patch(self.base,self.after)}]
    def test_replay_and_reverse(self):
        j,out=build([self.base],"v1",self.changes)
        self.assertEqual(decode(replay([self.base],j)[0]),decode(self.after))
        self.assertEqual(decode(reverse(out,j,[self.base])[0]),decode(self.base))
        tampered=copy.deepcopy(j);tampered["entries"][0]["sequence"]=2
        with self.assertRaises(ValueError):replay([self.base],tampered)
    def test_protected_and_duplicate(self):
        with self.assertRaises(ValueError):build([self.base],"v1",self.changes,[[0,0,0,4,4,4]])
        with self.assertRaises(ValueError):build([self.base],"v1",self.changes*2)
        with self.assertRaises(ValueError):build([self.base,self.base],"v1",self.changes)
    def test_migration_conflict(self):
        j,_=build([self.base],"v1",self.changes)
        with self.assertRaises(ValueError):migrate([self.base],j,[self.after],"v2")
        d=bytearray(24);d[-3:]=bytes([2,255,0]);new=make_packet("test-world",self.b,d)
        k,p=migrate([self.base],j,[new],"v2")
        self.assertEqual(k["worldVersion"],"v2")
        self.assertEqual(decode(p[0])[-3:],bytes([2,255,0]))
        self.assertEqual(decode(p[0])[:3],bytes([1,255,0]))
    def test_lab(self):
        self.assertTrue(lab()["inverseVerified"])
    def test_runtime_configuration(self):
        g=ROOT/"games/maps/light-in-the-abyss/game/places/main"
        project=json.loads((g/"default.project.json").read_text())
        self.assertTrue(project["tree"]["Workspace"]["$properties"]["StreamingEnabled"])
        s=g/"src/ServerScriptService"
        self.assertIn('persistenceMode="session-only"',(s/"RuntimeProfile.luau").read_text())
        runtime=(s/"RuntimeService.luau").read_text()
        self.assertIn(":UpdateAsync(",runtime);self.assertNotIn(":SetAsync(",runtime)
        self.assertIn("Runtime.prepareSpawn",(s/"CharacterController.luau").read_text())
        self.assertIn("Runtime.finishSpawn",(s/"CharacterController.luau").read_text())
        self.assertIn("Region.start()", (s/"Boot.server.luau").read_text())
if __name__=="__main__":unittest.main()
