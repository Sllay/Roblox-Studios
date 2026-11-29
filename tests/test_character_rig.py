"""R15 profile, generated module and lifecycle contract checks (not engine execution)."""
import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from character_rig import validate,module_text,PROFILE,MODULE
from character_rig_probe import validate_report
from spatial_core import load
class RigTests(unittest.TestCase):
    def test_profile_and_generated_module(self):
        p=load(PROFILE);r=validate(p)
        self.assertEqual((r["bodyParts"],r["motorJoints"],r["sockets"]),(15,15,15))
        self.assertAlmostEqual(r["heightStuds"],5.5)
        self.assertEqual(MODULE.read_text(),module_text(PROFILE.read_text()))
        self.assertFalse(r["engineVerified"])
    def test_reject_wrong_joint(self):
        p=load(PROFILE);p["joints"][4]["parent"]="Head"
        with self.assertRaises(ValueError):validate(p)
    def test_reject_external_shape_or_scale(self):
        p=load(PROFILE);p["parts"][0]["assetId"]=123
        with self.assertRaises(ValueError):validate(p)
        p=load(PROFILE);p["parts"][0]["size"]=[2,4,1]
        with self.assertRaises(ValueError):validate(p)
    def test_socket_and_symmetry(self):
        p=load(PROFILE);p["sockets"][0]["part"]="LeftFoot"
        with self.assertRaises(ValueError):validate(p)
        p=load(PROFILE);next(x for x in p["parts"] if x["name"]=="LeftHand")["size"][0]=.8
        with self.assertRaises(ValueError):validate(p)
    def test_spawn_source_policy(self):
        place=MODULE.parents[2]
        project=json.loads((place/"default.project.json").read_text())
        self.assertFalse(project["tree"]["Players"]["$properties"]["CharacterAutoLoads"])
        self.assertFalse(project["tree"]["StarterPlayer"]["$properties"]["LoadCharacterAppearance"])
        src=(place/"src/ServerScriptService/CharacterController.luau").read_text()
        self.assertIn("player:LoadCharacterAsync()",src)
        self.assertIn("Players:CreateHumanoidModelFromDescriptionAsync(d,Enum.HumanoidRigType.R15)",src)
        self.assertIn("d.UseAvatarSettings=false",src)
        self.assertIn("Runtime.configureNativeBody(template)",src)
        self.assertNotIn("FixedBlockyRig",src)
        self.assertNotIn("Rig.applyPalette",src)
        self.assertLess(src.index("player:LoadCharacterAsync()"),src.index("Runtime.finishSpawn(player,model,reservation)"))
        runtime=(place/"src/ServerScriptService/RuntimeService.luau").read_text()
        self.assertIn("h.HipHeight+root.Size.Y/2",runtime)
        self.assertIn("CFrame.lookAt(pos,pos+Vector3.new(0,0,-1))",runtime)
        self.assertIn("hit.Instance~=workspace.Terrain",runtime)
        self.assertNotIn("GetHumanoidDescriptionFromUserId",src)
        self.assertNotIn("OnServerEvent",src)
    def test_structural_probe_identity(self):
        e=validate(load(PROFILE));target={"universeId":"1","placeId":"2"}
        r={"schemaVersion":1,**target,"loadedVersion":5,"profileId":e["profileId"],"noPlaceWrites":True,"clientTested":False,
           "physicsTested":False,"spawnTested":False,"fixedCheck":{"ok":True,"failures":[],"parts":16,"motors":15,"sockets":15},
           "fixed":{"parts":16,"motors":15,"rigType":"R15","animator":True},"native":{"parts":16,"rigType":"R15"},
           "nativeSucceeded":True,"fixedConstructionSeconds":.1,"nativeConstructionSeconds":.2}
        self.assertEqual(validate_report(r,target,5,e)["status"],"structural_comparison_pass")
        with self.assertRaises(ValueError):validate_report(r,target,6,e)
        self.assertFalse(validate_report(r,target,5,e)["runtimeCertified"])
        r["fixedCheck"]["motors"]=14
        self.assertEqual(validate_report(r,target,5,e)["status"],"structural_comparison_failed")
if __name__=="__main__":unittest.main()
