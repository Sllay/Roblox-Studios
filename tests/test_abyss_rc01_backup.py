import gzip,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"games/maps/light-in-the-abyss/game/tests"))
import rc01_release as R
class RC01BackupTests(unittest.TestCase):
    def test_transport_gzip_and_raw(self):
        raw=b'<roblox version="4"><Item class="Workspace"><Item class="Terrain"/></Item></roblox>'
        self.assertEqual(R.unwrap_backup(raw),raw)
        self.assertEqual(R.unwrap_backup(gzip.compress(raw)),raw)
if __name__=="__main__":unittest.main()
