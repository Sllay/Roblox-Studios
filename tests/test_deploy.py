import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("deploy", ROOT / "tools" / "deploy.py")
import sys
sys.path.insert(0, str(ROOT / "tools"))
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class DeployTests(unittest.TestCase):
    def test_all_configs_validate(self):
        games, targets = deploy.load_all()
        self.assertIn("sandbox-demo", games)
        self.assertEqual(set(targets["sandbox-demo"]["environments"]), {"staging", "production"})

    def test_missing_ids_prevent_publication(self):
        games, targets = deploy.load_all()
        with self.assertRaisesRegex(deploy.WorkspaceError, "not configured"):
            deploy.resolve(games, targets, "sandbox-demo", "lobby", "staging")

    def test_id_validation(self):
        self.assertEqual(deploy.normalized_id("12345", "test"), "12345")
        self.assertEqual(deploy.normalized_id(12345, "test"), "12345")
        self.assertIsNone(deploy.normalized_id(None, "test"))
        for invalid in (0, -2, True, 1.3, "00", "123abc", "../../secret"):
            with self.subTest(value=invalid), self.assertRaises(deploy.WorkspaceError):
                deploy.normalized_id(invalid, "test")

    def test_reject_duplicate_place_ids_and_universe(self):
        games, original = deploy.load_all()
        config = json.loads(json.dumps(original["sandbox-demo"]))
        config["environments"]["staging"]["universeId"] = "12345"
        config["environments"]["staging"]["placeIds"]["lobby"] = "7777"
        config["environments"]["staging"]["placeIds"]["arena"] = "7777"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "sandbox-demo").mkdir()
            (path / "sandbox-demo" / "deploy.targets.json").write_text(json.dumps(config), encoding="utf-8")
            base = deploy.MAPS
            try:
                deploy.MAPS = path
                with self.assertRaisesRegex(deploy.WorkspaceError, "duplicate Place ID"):
                    deploy.load_targets("sandbox-demo", games["sandbox-demo"])
            finally:
                deploy.MAPS = base

    def test_cross_game_target_alias_rejected(self):
        cfg = lambda env, u, p: {"environments": {env: {"universeId": u, "placeIds": {"main": p}}}}
        with self.assertRaisesRegex(deploy.WorkspaceError, "shared across"):
            deploy.validate_global_targets({"a":cfg("production","1","2"),"b":cfg("staging","1","3")})
        with self.assertRaisesRegex(deploy.WorkspaceError, "shared by"):
            deploy.validate_global_targets({"a":cfg("production","1","2"),"b":cfg("staging","3","2")})
        deploy.validate_global_targets({"a":cfg("production","1","2"),"b":cfg("staging","3","4")})

    def test_partial_place_cannot_be_replaced(self):
        games, targets = deploy.load_all()
        target = deploy.resolve(games, targets, "mapa-principal", "main", "production")
        self.assertFalse(target["fullPlaceBuildAuthoritative"])
        with self.assertRaisesRegex(deploy.WorkspaceError, "Full Place replacement blocked"):
            deploy.publish(target, "unused")

    def _publish_target(self, tmp, game="slime-io", authoritative=True):
        artifact = Path(tmp) / "main.rbxlx"
        artifact.write_bytes(b"<roblox></roblox>")
        return {"game": game, "place": "main", "environment": "staging",
                "universeId": "10769712427", "placeId": "85688010648427",
                "fullPlaceBuildAuthoritative": authoritative, "file": artifact}

    def test_publish_without_confirmation_still_runs_inventory_guard(self):
        import scene_sync
        with tempfile.TemporaryDirectory() as tmp:
            target = self._publish_target(tmp)
            with patch.object(scene_sync, "require_current",
                              side_effect=deploy.WorkspaceError("stale baseline")) as guard, \
                 patch.object(deploy, "_publish_verified_artifact") as upload:
                with self.assertRaisesRegex(deploy.WorkspaceError, "stale baseline"):
                    deploy.publish(target, "unused")
            guard.assert_called_once_with(target, "unused")
            upload.assert_not_called()

    def test_publish_confirmed_full_replacement_skips_inventory_guard(self):
        import scene_sync
        with tempfile.TemporaryDirectory() as tmp:
            target = self._publish_target(tmp)
            out = io.StringIO()
            with patch.object(scene_sync, "require_current",
                              side_effect=AssertionError("guard must be skipped")) as guard, \
                 patch.object(deploy, "_publish_verified_artifact",
                              return_value={"isPublished": True}) as upload, \
                 contextlib.redirect_stdout(out):
                result = deploy.publish(target, "unused", confirm_full_replacement=True)
            self.assertEqual(result, {"isPublished": True})
            guard.assert_not_called()
            upload.assert_called_once_with(target, "unused", target["file"])
            self.assertIn("owner confirmed full Place replacement", out.getvalue())

    def test_publish_confirmed_replacement_still_blocked_for_abyss(self):
        import scene_sync
        with tempfile.TemporaryDirectory() as tmp:
            target = self._publish_target(tmp, game="light-in-the-abyss")
            with patch.object(scene_sync, "require_current") as guard, \
                 patch.object(deploy, "_publish_verified_artifact") as upload:
                with self.assertRaisesRegex(deploy.WorkspaceError, "R18 release gate"):
                    deploy.publish(target, "unused", confirm_full_replacement=True)
            guard.assert_not_called()
            upload.assert_not_called()

    def test_publish_confirmed_replacement_still_requires_authoritative(self):
        import scene_sync
        with tempfile.TemporaryDirectory() as tmp:
            target = self._publish_target(tmp, authoritative=False)
            with patch.object(scene_sync, "require_current") as guard, \
                 patch.object(deploy, "_publish_verified_artifact") as upload:
                with self.assertRaisesRegex(deploy.WorkspaceError, "Full Place replacement blocked"):
                    deploy.publish(target, "unused", confirm_full_replacement=True)
            guard.assert_not_called()
            upload.assert_not_called()

    def test_multipart_body_contains_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "test.rbxlx"
            file.write_bytes(b"<roblox></roblox>")
            content_type, payload = deploy.multipart_place_file("12345", file)
            self.assertTrue(content_type.startswith("multipart/form-data; boundary="))
            self.assertIn(b'"assetId": 12345', payload)
            self.assertIn(b'"assetType": "Place"', payload)
            self.assertIn(b'"published": true', payload)
            self.assertIn(b"<roblox></roblox>", payload)


if __name__ == "__main__":
    unittest.main()
