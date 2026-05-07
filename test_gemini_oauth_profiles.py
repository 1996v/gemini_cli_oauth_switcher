import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).with_name("gemini_oauth_profiles.py")
SPEC = importlib.util.spec_from_file_location("gemini_oauth_profiles", MODULE_PATH)
profiles = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = profiles
SPEC.loader.exec_module(profiles)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


class GeminiOauthProfilesTest(unittest.TestCase):
    def run_cli(self, home: Path, *args: str, encrypted: bool = False):
        env = {"GEMINI_CLI_HOME": str(home)}
        if encrypted:
            env["GEMINI_FORCE_ENCRYPTED_FILE_STORAGE"] = "true"

        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = profiles.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_paths_follow_gemini_cli_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": str(home)}, clear=True):
                paths = profiles.get_paths()
            self.assertEqual(paths.gemini_home, home)
            self.assertEqual(paths.gemini_dir, home / ".gemini")
            self.assertEqual(paths.oauth_creds, home / ".gemini" / "oauth_creds.json")

    def test_gemini_cli_home_uses_raw_env_value(self):
        with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": "~"}, clear=True):
            paths = profiles.get_paths()
        self.assertEqual(paths.gemini_home, Path("~"))
        self.assertEqual(paths.gemini_dir, Path("~") / ".gemini")

    def test_save_list_switch_current_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            gemini_dir = home / ".gemini"

            work_creds = {"access_token": "work-access", "refresh_token": "work-refresh"}
            work_accounts = {
                "active": "work@example.com",
                "old": ["first-old@example.com", "second-old@example.com"],
            }
            personal_creds = {
                "access_token": "personal-access",
                "refresh_token": "personal-refresh",
            }
            personal_accounts = {
                "active": "personal@example.com",
                "old": ["work@example.com"],
            }

            write_json(gemini_dir / "oauth_creds.json", work_creds)
            write_json(gemini_dir / "google_accounts.json", work_accounts)

            code, out, err = self.run_cli(home, "save", "work")
            self.assertEqual(code, 0, err)
            self.assertIn("已保存配置 'work' (work@example.com)", out)

            write_json(gemini_dir / "oauth_creds.json", personal_creds)
            write_json(gemini_dir / "google_accounts.json", personal_accounts)
            code, out, err = self.run_cli(home, "save", "personal")
            self.assertEqual(code, 0, err)
            self.assertIn("已保存配置 'personal' (personal@example.com)", out)

            code, out, err = self.run_cli(home, "list")
            self.assertEqual(code, 0, err)
            self.assertIn("work@example.com", out)
            self.assertIn("personal@example.com", out)

            with mock.patch.object(profiles, "is_gemini_running", return_value=True):
                code, out, err = self.run_cli(home, "switch", "work")
            self.assertEqual(code, 0, err)
            self.assertIn("检测到 Gemini CLI 可能正在运行", out)
            self.assertEqual(read_json(gemini_dir / "oauth_creds.json"), work_creds)
            self.assertEqual(read_json(gemini_dir / "google_accounts.json"), work_accounts)

            backup_dir = gemini_dir / "oauth_profiles" / ".switch-backups"
            oauth_backups = list(backup_dir.glob("oauth_creds.*.json"))
            account_backups = list(backup_dir.glob("google_accounts.*.json"))
            self.assertEqual(len(oauth_backups), 1)
            self.assertEqual(len(account_backups), 1)
            self.assertEqual(read_json(oauth_backups[0]), personal_creds)
            self.assertEqual(read_json(account_backups[0]), personal_accounts)

            code, out, err = self.run_cli(home, "current")
            self.assertEqual(code, 0, err)
            self.assertIn("当前配置      ：work", out)
            self.assertIn("当前账号邮箱  ：work@example.com", out)

            code, out, err = self.run_cli(home, "delete", "work")
            self.assertEqual(code, 0, err)
            self.assertIn("已删除配置 'work'", out)
            self.assertFalse((gemini_dir / "oauth_profiles" / "work").exists())

    def test_save_without_oauth_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _out, err = self.run_cli(Path(tmp), "save", "work")
            self.assertEqual(code, 1)
            self.assertIn("没有找到 Gemini CLI OAuth 凭据文件", err)

    def test_invalid_profile_name_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_json(home / ".gemini" / "oauth_creds.json", {"access_token": "a"})
            code, _out, err = self.run_cli(home, "save", "../bad")
            self.assertEqual(code, 1)
            self.assertIn("配置名不合法", err)

    def test_switch_missing_profile_reports_available_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_json(home / ".gemini" / "oauth_creds.json", {"access_token": "a"})
            write_json(home / ".gemini" / "google_accounts.json", {"active": "a@example.com", "old": []})
            self.assertEqual(self.run_cli(home, "save", "alpha")[0], 0)

            code, _out, err = self.run_cli(home, "switch", "beta")
            self.assertEqual(code, 1)
            self.assertIn("没有找到配置 'beta'。可用配置：alpha", err)

    def test_encrypted_storage_env_disables_file_switcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_json(home / ".gemini" / "oauth_creds.json", {"access_token": "a"})
            code, _out, err = self.run_cli(home, "save", "work", encrypted=True)
            self.assertEqual(code, 1)
            self.assertIn("GEMINI_FORCE_ENCRYPTED_FILE_STORAGE=true", err)

            code, out, err = self.run_cli(home, "where", encrypted=True)
            self.assertEqual(code, 0, err)
            self.assertIn("文件式切换已禁用", out)

    def test_switch_repairs_invalid_google_accounts_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            gemini_dir = home / ".gemini"
            write_json(gemini_dir / "oauth_creds.json", {"access_token": "a"})
            (gemini_dir / "google_accounts.json").write_text("not-json", encoding="utf-8")

            paths = profiles.get_paths()
            with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": str(home)}, clear=True):
                paths = profiles.get_paths()
                target = paths.profiles_dir / "work"
                target.mkdir(parents=True)
                write_json(target / "oauth_creds.json", {"access_token": "work"})
                write_json(
                    target / "profile.json",
                    {"profile": "work", "email": "work@example.com"},
                )

            code, _out, err = self.run_cli(home, "switch", "work")
            self.assertEqual(code, 0, err)
            self.assertEqual(
                read_json(gemini_dir / "google_accounts.json"),
                {"active": "work@example.com", "old": []},
            )

    def test_no_args_opens_chinese_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": str(home)}, clear=True):
                with mock.patch("builtins.input", return_value="0"):
                    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        code = profiles.main([])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("Gemini CLI OAuth 多账号切换工具", stdout.getvalue())
            self.assertIn("已退出", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
