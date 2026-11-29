import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from deploy import multipart_place_file
class BinaryTransportTests(unittest.TestCase):
    def test_binary_multipart_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"candidate.rbxl";raw=b"<roblox!"+bytes(range(32));p.write_bytes(raw)
            content_type,body=multipart_place_file("123",p)
            self.assertIn("multipart/form-data",content_type)
            self.assertIn(b'filename="place.rbxl"',body)
            self.assertIn(b'Content-Type: application/octet-stream',body)
            self.assertIn(raw,body)
    def test_xml_multipart_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"candidate.rbxlx";p.write_bytes(b"<roblox/>")
            _,body=multipart_place_file("123",p)
            self.assertIn(b'filename="place.rbxlx"',body)
            self.assertIn(b'Content-Type: application/xml',body)
