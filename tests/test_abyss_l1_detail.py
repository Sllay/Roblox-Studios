from pathlib import Path
import sys, unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"games/maps/light-in-the-abyss/game/tests"))
import l1_detail_evidence as detail
class L1DetailTests(unittest.TestCase):
    def test_formations_and_connection(self):
        r=detail.inspect()
        self.assertEqual(r["recipes"],10)
        self.assertGreater(r["connectionSamples"],100)
        self.assertFalse(r["runtimeTraversabilityCertified"] or r["interface"]["connected"])
    def test_recipe_order_independence(self):
        from geology_operators import compile_recipes
        from l1_macro_evidence import source,DOC
        from spatial_core import load
        w,_,_=source()
        recipe=load(DOC/"l1/detail-recipes.json")
        a,_=compile_recipes(w.spec,recipe)
        recipe["recipes"].reverse()
        b,_=compile_recipes(w.spec,recipe)
        self.assertEqual(a.world_digest,b.world_digest)
if __name__=="__main__":unittest.main()
