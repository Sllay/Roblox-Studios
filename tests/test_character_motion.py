"""R16 source integration contracts; executable math is tested in official Luau VM."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
P=ROOT/"games/maps/light-in-the-abyss/game/places/main/src"
class MotionIntegrationTests(unittest.TestCase):
    def test_authority_and_lifecycle(self):
        server=(P/"ServerScriptService/MotionServer.luau").read_text()
        ctl=(P/"ServerScriptService/CharacterController.luau").read_text()
        boot=(P/"ServerScriptService/Boot.server.luau").read_text()
        self.assertIn("motion.start()",boot)
        self.assertIn("Motion.attach(player,model)",ctl)
        self.assertIn("Core.validCommand(kind,value)",server)
        self.assertIn("workspace:Raycast",server)
        self.assertIn("workspace:Blockcast",server)
        self.assertIn("SetNetworkOwner(nil)",server)
        self.assertIn("commandLease",server)
        self.assertIn("RequiresNeck=false",server)
        self.assertIn("CollisionGroupSetCollidable(RAGDOLL,RAGDOLL,false)",server)
    def test_pose_and_contact_sources(self):
        client=(P/"StarterPlayer/StarterPlayerScripts/MotionClient.client.luau").read_text()
        # The portable R16 math remains covered separately. R12 deliberately
        # retires the legacy per-frame motor pose writer in this map.
        self.assertIn("RunService.Heartbeat",client)
        self.assertIn("Core.phaseAdvance",client)
        self.assertIn("workspace:Raycast",client)
        self.assertIn("animator:LoadAnimation(clip)",client)
        self.assertIn("Controls.touchLayout",client)
        self.assertIn("UserInputService.InputEnded",client)
        self.assertIn("GuiService.MenuOpened",client)
        self.assertIn("BindAction(a.name,action,false",client)
        self.assertNotIn("animate.Disabled",client)
        self.assertNotIn("m.Transform=",client)
        self.assertNotIn("Core.twoBone",client)
        self.assertIn("stepSignal:Fire",client)
        self.assertNotIn("SetNetworkOwner",client)
        self.assertNotIn("LoadCharacter",client)
    def test_audio_assets_not_invented(self):
        s=(P/"ReplicatedStorage/FootstepProfile.luau").read_text()
        self.assertIn("approvedAssets=table.freeze({})",s)
        self.assertNotIn("rbxassetid://",s)
if __name__=="__main__":unittest.main()
