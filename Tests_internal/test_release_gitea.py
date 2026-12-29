import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

_release_path = (
    Path(__file__).resolve().parents[1]
    / "internal"
    / "internal_dev_scripts"
    / "release"
    / "release_from_gitea.py"
)
_spec = importlib.util.spec_from_file_location("release", _release_path)
assert _spec is not None and _spec.loader is not None
release = importlib.util.module_from_spec(_spec)
sys.modules["release"] = release
_spec.loader.exec_module(release)


class TestGiteaRepoInfo(unittest.TestCase):
    def test_ssh_url_with_port(self):
        info = release.get_gitea_repo_info(
            "ssh://git@dev.senseglove.com:3181/R1/r1_api_dev.git"
        )
        self.assertEqual(info, ("R1", "r1_api_dev", "https://dev.senseglove.com"))

    def test_ssh_at_url(self):
        info = release.get_gitea_repo_info("git@dev.senseglove.com:R1/r1_api_dev.git")
        self.assertEqual(info, ("R1", "r1_api_dev", "https://dev.senseglove.com"))

    def test_https_url(self):
        info = release.get_gitea_repo_info(
            "https://dev.senseglove.com/R1/r1_api_dev.git"
        )
        self.assertEqual(info, ("R1", "r1_api_dev", "https://dev.senseglove.com"))

    def test_gitlab_url_returns_none(self):
        self.assertIsNone(
            release.get_gitea_repo_info(
                "git@gitlab.com:senseglove/rembrandt/rembrandt-api.git"
            )
        )

    def test_github_url_returns_none(self):
        self.assertIsNone(
            release.get_gitea_repo_info("git@github.com:SenseGlove/Rx_api_python_internal.git")
        )


class TestSyncPackageVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self._tmp_dir())
        (self.tmp / "setup.cfg").write_text(
            "[metadata]\nname = Rx_API\nversion = 0.1\n", encoding="utf-8"
        )
        (self.tmp / "pyproject.toml").write_text(
            '[project]\nname = "Rx_API"\nversion = "0.1"\n', encoding="utf-8"
        )

    def _tmp_dir(self):
        import tempfile

        self._tmpdir = tempfile.TemporaryDirectory()
        return self._tmpdir.name

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_package_version_number(self):
        self.assertEqual(release.package_version_number("v0.1.3"), "0.1.3")
        with self.assertRaises(release.ReleaseError):
            release.package_version_number("0.1.3")

    def test_sync_updates_setup_cfg_and_pyproject(self):
        changed = release.sync_package_version("v0.1.3", root=self.tmp)
        self.assertTrue(changed)
        self.assertIn("version = 0.1.3", (self.tmp / "setup.cfg").read_text(encoding="utf-8"))
        self.assertIn('version = "0.1.3"', (self.tmp / "pyproject.toml").read_text(encoding="utf-8"))

    def test_sync_noop_when_already_current(self):
        release.sync_package_version("v0.1.3", root=self.tmp)
        changed = release.sync_package_version("v0.1.3", root=self.tmp)
        self.assertFalse(changed)

    def test_sync_dry_run_does_not_write(self):
        changed = release.sync_package_version("v0.1.3", root=self.tmp, dry_run=True)
        self.assertTrue(changed)
        self.assertIn("version = 0.1", (self.tmp / "setup.cfg").read_text(encoding="utf-8"))
        self.assertNotIn("0.1.3", (self.tmp / "setup.cfg").read_text(encoding="utf-8"))

    def test_require_version_missing_raises(self):
        with patch.object(
            release,
            "check_version_in_release_notes",
            return_value=(False, "missing"),
        ):
            with self.assertRaises(release.ReleaseError):
                release.require_version_in_release_notes("v9.9.9")


class TestCreateGiteaRelease(unittest.TestCase):
    def test_dry_run_does_not_call_api(self):
        with patch("urllib.request.urlopen") as mock_urlopen:
            result = release.create_gitea_release(
                "R1",
                "r1_api_dev",
                "Release/v0.0.99",
                "Test release notes",
                dry_run=True,
            )
        self.assertTrue(result)
        mock_urlopen.assert_not_called()

    def test_missing_token_skips_api_call(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("release.get_gitea_token", return_value=None):
                with patch("urllib.request.urlopen") as mock_urlopen:
                    result = release.create_gitea_release(
                        "R1",
                        "r1_api_dev",
                        "Release/v0.0.99",
                        "Test release notes",
                    )
        self.assertTrue(result)
        mock_urlopen.assert_not_called()

    def test_existing_release_skips_create(self):
        with patch(
            "release.check_gitea_release_exists", return_value=True
        ) as mock_exists:
            with patch("urllib.request.urlopen") as mock_urlopen:
                result = release.create_gitea_release(
                    "R1",
                    "r1_api_dev",
                    "Release/v0.0.99",
                    "Test release notes",
                    gitea_token="test-token",
                )
        self.assertTrue(result)
        mock_exists.assert_called_once()
        mock_urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
