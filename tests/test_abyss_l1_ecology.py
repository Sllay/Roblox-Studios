import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"games/maps/light-in-the-abyss/game/tests"))
import l1_ecology_evidence as ecology
from spatial_core import load
from ecology_compiler import validate,reviewed_asset
from assets.intelligence import build_index
from terrain_compiler import make_packet
from world_observatory import Volume
from composition_atmosphere import trace
class L1EcologyTests(unittest.TestCase):
    def test_pinned_catalog(self):
        p=validate(load(ecology.DOC/"l1/ecology-profile.json"));index=build_index(ROOT,p["project"])
        for r in p["rules"]:
            a=reviewed_asset(index,r["assetModelKey"])
            self.assertEqual(a["sourceProject"],"mapa-principal")
            self.assertFalse(a["importAuthorized"])
        self.assertEqual({reviewed_asset(index,r["assetModelKey"])["name"] for r in p["rules"]},{"Bush_01","Tree_01","Tree_08"})
    def test_vista_resolves_known_geometry(self):
        data=bytearray()
        for x in range(8):
            for y in range(8):
                for z in range(8):data.extend((1,255,0) if x==7 else (0,0,0))
        p=make_packet("test-world",[0,0,0,32,32,32],data);v=Volume([p],p["bounds"])
        mark,view=ecology.choose_vista(v)
        self.assertTrue(trace(v,view,mark,[])["visible"])
if __name__=="__main__":unittest.main()
