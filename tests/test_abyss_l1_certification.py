import sys,unittest,tempfile
import xml.etree.ElementTree as ET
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
    def test_preview_xml_source_encodings(self):
        for tag in ("string","ProtectedString"):
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as folder:
                root=ET.Element("roblox",{"version":"4"})
                def item(parent,cls,name):
                    i=ET.SubElement(parent,"Item",{"class":cls})
                    p=ET.SubElement(i,"Properties");ET.SubElement(p,"string",{"name":"Name"}).text=name
                    return i,p
                ss,_=item(root,"ServerScriptService","ServerScriptService")
                _,boot=item(ss,"Script","Boot")
                ET.SubElement(boot,tag,{"name":"Source"}).text='--!strict\nrequire(script.Parent:WaitForChild("ExplorationLab")).start()\nRuntime.start()'
                w,_=item(root,"Workspace","Workspace")
                item(w,"Model","ExplorationLab");item(w,"Model","StartArea")
                src=Path(folder)/"source.rbxlx";dst=Path(folder)/"preview.rbxlx"
                ET.ElementTree(root).write(src,encoding="utf-8")
                cfg={"schemaVersion":1,"worldId":"light-in-the-abyss","chunks":[]}
                lua,boot_source=cert.preview_place(src,dst,cfg)
                self.assertTrue(boot_source.startswith("--!strict\nif not"))
                self.assertLess(boot_source.index("L1Preview"),boot_source.index("Runtime.start()"))
                reread=ET.parse(dst).getroot()
                mod=next(i for i in reread.iter("Item") if cert.name(i)=="L1Preview")
                self.assertEqual(cert.script_source(mod).tag,tag)
                self.assertEqual(cert.script_source(mod).text,lua)
                self.assertFalse(any(cert.name(i)=="ExplorationLab" for i in reread.iter("Item")))
    def test_ambiguous_script_source_rejected(self):
        i=ET.fromstring('<Item><Properties><string name="Source">a</string><ProtectedString name="Source">b</ProtectedString></Properties></Item>')
        with self.assertRaises(ValueError):cert.script_source(i)
if __name__=="__main__":unittest.main()
