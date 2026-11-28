from pathlib import Path
import copy,sys,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"games/maps/light-in-the-abyss/game/tests"))
import l1_water_evidence as water
from terrain_compiler import make_packet
from world_observatory import Volume
from environment_fields import validate_profile
class L1WaterTests(unittest.TestCase):
    def test_scope_and_fields(self):
        w,_,search,fields=water.source();water.validate_scope(w,search);validate_profile(fields)
        bad=copy.deepcopy(search);bad["regions"][0]["bounds"]=[-32,-32,-320,32,32,-256]
        with self.assertRaises(ValueError):water.validate_scope(w,bad)
    def test_deterministic_supported_drop(self):
        # x=0..7, y=0..7, z=0..7: dry stepped floor with a 4-stud drop.
        cells=bytearray()
        for x in range(8):
            for y in range(8):
                for z in range(8):cells.extend((1,255,0) if y<(3 if x<4 else 2) else (0,0,0))
        p=make_packet("test-world",[0,0,0,32,32,32],cells)
        v=Volume([p],p["bounds"])
        region={"id":"test","selection":"maximum_supported_drop","bedBandY":[0,6],"depthStuds":2,"maxDropStuds":8,"relativeDischarge":1,"minimumPathCells":4}
        a=water.choose_river(v,region);self.assertEqual(a,water.choose_river(v,region))
        self.assertLess(a["sourceXZ"][0],4);self.assertGreaterEqual(a["outletXZ"][0],4)
if __name__=="__main__":unittest.main()
