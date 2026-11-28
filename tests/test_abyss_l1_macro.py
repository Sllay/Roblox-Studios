import importlib.util
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/"games/maps/light-in-the-abyss/game/tests/l1_macro_evidence.py"
spec=importlib.util.spec_from_file_location("l1_macro_evidence",FILE)
macro=importlib.util.module_from_spec(spec)
spec.loader.exec_module(macro)
class L1MacroTests(unittest.TestCase):
    def test_layout_and_sampled_clearance(self):
        r=macro.inspect()
        self.assertEqual(len(r["routes"]),2)
        self.assertTrue(r["views"][0]["clearSampled"])
        self.assertFalse(r["interface"]["connected"])
        self.assertFalse(r["engineVerified"] or r["fullVoxelCoverage"] or r["nativeTerrainWritten"])
    def test_determinism(self):
        w,_,p=macro.source()
        from terrain_compiler import compile_chunk
        k=(0,-1,-10)
        self.assertEqual(compile_chunk(w,k,p),compile_chunk(w,k,p))
if __name__=="__main__":unittest.main()
