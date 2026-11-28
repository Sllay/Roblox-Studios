import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"games/maps/light-in-the-abyss/game/tests"))
import l1_certification as cert
from terrain_compiler import make_packet
class L1CertificationTests(unittest.TestCase):
    def test_rle_lossless(self):
        raw=bytes([0,0,0]*17+[1,255,0]*42+[0,0,128]*3)
        self.assertEqual(cert.unrle(cert.rle(raw)),raw)
    def test_payload_overlap_rejected(self):
        p=make_packet("light-in-the-abyss",[0,0,0,32,32,32],bytes([0,0,0]*512))
        policy={"worldId":"light-in-the-abyss","preview":{"bounds":[0,0,0,32,32,32],"spawnStuds":[0,0,0],"maxChunks":192}}
        self.assertEqual(len(cert.payload([p],policy)["chunks"]),1)
        with self.assertRaises(ValueError):cert.payload([p,p],policy)
if __name__=="__main__":unittest.main()
