#!/usr/bin/env python3
"""Gemini CLI v0.41.1 OAuth 多账号配置切换工具。

本工具只保存/恢复 Gemini CLI 浏览器 OAuth 登录产生的文件态凭据。
它不负责登录、刷新 token、监控额度、安装 hooks，也不热切换运行中的
Gemini CLI 进程。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


OAUTH_CREDS_FILE = "oauth_creds.json"
GOOGLE_ACCOUNTS_FILE = "google_accounts.json"
PROFILES_DIR_NAME = "oauth_profiles"
CURRENT_PROFILE_FILE = ".current_profile"
BACKUPS_DIR_NAME = ".switch-backups"
ENCRYPTED_STORAGE_ENV = "GEMINI_FORCE_ENCRYPTED_FILE_STORAGE"
PROFILE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
WINDOWS_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


class ProfileError(Exception):
    """User-facing error."""


@dataclass(frozen=True)
class Paths:
    gemini_home: Path
    gemini_dir: Path
    oauth_creds: Path
    google_accounts: Path
    profiles_dir: Path
    current_profile: Path
    backups_dir: Path


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def timestamp_for_filename() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def get_paths() -> Paths:
    env_home = os.environ.get("GEMINI_CLI_HOME")
    home = Path(env_home) if env_home else Path.home()
    gemini_dir = home / ".gemini"
    profiles_dir = gemini_dir / PROFILES_DIR_NAME
    return Paths(
        gemini_home=home,
        gemini_dir=gemini_dir,
        oauth_creds=gemini_dir / OAUTH_CREDS_FILE,
        google_accounts=gemini_dir / GOOGLE_ACCOUNTS_FILE,
        profiles_dir=profiles_dir,
        current_profile=profiles_dir / CURRENT_PROFILE_FILE,
        backups_dir=profiles_dir / BACKUPS_DIR_NAME,
    )


def ensure_supported_storage() -> None:
    if os.environ.get(ENCRYPTED_STORAGE_ENV, "").strip().lower() == "true":
        raise ProfileError(
            f"检测到 {ENCRYPTED_STORAGE_ENV}=true。Gemini CLI 会使用加密/钥匙串"
            "存储，而不是 oauth_creds.json；为了避免误操作，文件式切换已禁用。"
        )


def validate_profile_name(raw_name: str) -> str:
    name = raw_name.strip().lower()
    if not PROFILE_RE.fullmatch(name):
        raise ProfileError(
            "配置名不合法。请使用 1-32 个字符，以英文字母开头，只包含英文字母、"
            "数字、连字符或下划线。"
        )
    if name in WINDOWS_RESERVED_NAMES:
        raise ProfileError(f'配置名 "{raw_name}" 是 Windows 保留名，不能使用。')
    return name


def secure_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def secure_copy(src: Path, dest: Path) -> None:
    secure_write(dest, src.read_bytes())


def read_json_file(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ProfileError(f"文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ProfileError(f"JSON 文件格式无效：{path}；{exc}") from exc


def write_json_file(path: Path, data: Any) -> None:
    encoded = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
    secure_write(path, encoded + b"\n")


def read_optional_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return read_json_file(path)
    except ProfileError:
        return default


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_accounts(paths: Paths) -> dict[str, Any]:
    raw = read_optional_json(paths.google_accounts, {"active": None, "old": []})
    if not isinstance(raw, dict):
        return {"active": None, "old": []}
    active = raw.get("active")
    old = raw.get("old")
    return {
        "active": active if isinstance(active, str) else None,
        "old": [item for item in old if isinstance(item, str)]
        if isinstance(old, list)
        else [],
    }


def save_accounts(paths: Paths, accounts: dict[str, Any]) -> None:
    write_json_file(paths.google_accounts, accounts)


def set_active_account(paths: Paths, email: str | None) -> None:
    accounts = load_accounts(paths)
    previous = accounts.get("active")
    old = list(accounts.get("old") or [])

    if previous and previous != email and previous not in old:
        old.append(previous)

    if email:
        old = [item for item in old if item != email]
        accounts["active"] = email
    else:
        accounts["active"] = None

    accounts["old"] = old
    save_accounts(paths, accounts)


def extract_email_from_creds(creds: Any) -> str | None:
    if not isinstance(creds, dict):
        return None
    email = creds.get("email")
    if isinstance(email, str) and email.strip():
        return email.strip()
    claims = creds.get("id_token_claims")
    if isinstance(claims, dict):
        claim_email = claims.get("email")
        if isinstance(claim_email, str) and claim_email.strip():
            return claim_email.strip()
    return None


def active_email(paths: Paths) -> str | None:
    accounts = load_accounts(paths)
    email = accounts.get("active")
    if isinstance(email, str) and email.strip():
        return email.strip()
    if paths.oauth_creds.exists():
        return extract_email_from_creds(read_optional_json(paths.oauth_creds, {}))
    return None


def profile_dir(paths: Paths, profile: str) -> Path:
    return paths.profiles_dir / validate_profile_name(profile)


def profile_meta_path(paths: Paths, profile: str) -> Path:
    return profile_dir(paths, profile) / "profile.json"


def profile_creds_path(paths: Paths, profile: str) -> Path:
    return profile_dir(paths, profile) / OAUTH_CREDS_FILE


def profile_accounts_path(paths: Paths, profile: str) -> Path:
    return profile_dir(paths, profile) / GOOGLE_ACCOUNTS_FILE


def read_profile_meta(paths: Paths, profile: str) -> dict[str, Any]:
    meta = read_optional_json(profile_meta_path(paths, profile), {})
    return meta if isinstance(meta, dict) else {}


def write_current_profile(paths: Paths, profile: str) -> None:
    secure_write(paths.current_profile, f"{profile}\n".encode("utf-8"))


def read_current_profile(paths: Paths) -> str | None:
    try:
        value = paths.current_profile.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return value or None


def command_save(args: argparse.Namespace, paths: Paths) -> int:
    ensure_supported_storage()
    profile = validate_profile_name(args.profile)

    if not paths.oauth_creds.exists():
        raise ProfileError(
            f"没有找到 Gemini CLI OAuth 凭据文件：{paths.oauth_creds}。"
            "请先运行 `gemini`，通过浏览器完成 OAuth 登录，退出后再保存。"
        )

    creds = read_json_file(paths.oauth_creds)
    if not isinstance(creds, dict):
        raise ProfileError(f"期望 {paths.oauth_creds} 是 JSON 对象。")

    target_dir = profile_dir(paths, profile)
    existed = profile_creds_path(paths, profile).exists()
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target_dir, 0o700)
    except OSError:
        pass

    secure_copy(paths.oauth_creds, profile_creds_path(paths, profile))
    accounts_hash = None
    if paths.google_accounts.exists():
        secure_copy(paths.google_accounts, profile_accounts_path(paths, profile))
        accounts_hash = sha256_file(paths.google_accounts)

    email = active_email(paths) or extract_email_from_creds(creds)
    meta = {
        "profile": profile,
        "saved_at": utc_now(),
        "email": email,
        "source_gemini_dir": str(paths.gemini_dir),
        "oauth_sha256": sha256_file(paths.oauth_creds),
        "google_accounts_sha256": accounts_hash,
    }
    write_json_file(profile_meta_path(paths, profile), meta)
    write_current_profile(paths, profile)

    action = "已更新" if existed else "已保存"
    email_text = f" ({email})" if email else ""
    print(f"{action}配置 '{profile}'{email_text}。")
    print("切换只影响新的 Gemini CLI 会话；如果 gemini 正在运行，请重启后生效。")
    return 0


def list_profile_names(paths: Paths) -> list[str]:
    if not paths.profiles_dir.exists():
        return []
    names: list[str] = []
    for entry in paths.profiles_dir.iterdir():
        if entry.is_dir() and entry.name != BACKUPS_DIR_NAME:
            creds = entry / OAUTH_CREDS_FILE
            if creds.exists():
                names.append(entry.name)
    return sorted(names)


def command_list(args: argparse.Namespace, paths: Paths) -> int:
    del args
    ensure_supported_storage()
    names = list_profile_names(paths)
    current = read_current_profile(paths)
    if not names:
        print("还没有保存任何配置。")
        print(f"配置目录：{paths.profiles_dir}")
        return 0

    print("已保存配置：")
    for name in names:
        meta = read_profile_meta(paths, name)
        marker = " *" if name == current else "  "
        email = meta.get("email") if isinstance(meta.get("email"), str) else "-"
        saved_at = (
            meta.get("saved_at") if isinstance(meta.get("saved_at"), str) else "-"
        )
        print(f"{marker} {name:<32} {email:<36} {saved_at}")
    print("* 表示本工具上次选择的配置。")
    return 0


def next_backup_path(paths: Paths, filename: str) -> Path:
    stem = Path(filename).stem
    suffix = Path(filename).suffix or ".bak"
    base = paths.backups_dir / f"{stem}.{timestamp_for_filename()}{suffix}"
    if not base.exists():
        return base
    counter = 1
    while True:
        candidate = paths.backups_dir / (
            f"{stem}.{timestamp_for_filename()}.{counter}{suffix}"
        )
        if not candidate.exists():
            return candidate
        counter += 1


def command_switch(args: argparse.Namespace, paths: Paths) -> int:
    ensure_supported_storage()
    profile = validate_profile_name(args.profile)
    source = profile_creds_path(paths, profile)
    if not source.exists():
        available = ", ".join(list_profile_names(paths)) or "无"
        raise ProfileError(f"没有找到配置 '{profile}'。可用配置：{available}")

    if paths.oauth_creds.exists():
        backup_path = next_backup_path(paths, OAUTH_CREDS_FILE)
        secure_copy(paths.oauth_creds, backup_path)
        print(f"已备份当前 OAuth 凭据到：{backup_path}")
    if paths.google_accounts.exists():
        accounts_backup_path = next_backup_path(paths, GOOGLE_ACCOUNTS_FILE)
        secure_copy(paths.google_accounts, accounts_backup_path)
        print(f"已备份当前账号元数据到：{accounts_backup_path}")

    secure_copy(source, paths.oauth_creds)
    write_current_profile(paths, profile)

    meta = read_profile_meta(paths, profile)
    email = meta.get("email") if isinstance(meta.get("email"), str) else None
    if not email:
        email = extract_email_from_creds(read_json_file(source))

    accounts_source = profile_accounts_path(paths, profile)
    if accounts_source.exists():
        secure_copy(accounts_source, paths.google_accounts)
    else:
        set_active_account(paths, email)

    if is_gemini_running():
        print("检测到 Gemini CLI 可能正在运行。请重启 gemini 后让本次切换生效。")
    else:
        print("如果之前已有 Gemini CLI 会话打开，请重启后生效。")

    email_text = f" ({email})" if email else ""
    print(f"已切换到配置 '{profile}'{email_text}。")
    return 0


def command_current(args: argparse.Namespace, paths: Paths) -> int:
    del args
    ensure_supported_storage()
    current = read_current_profile(paths)
    email = active_email(paths)
    print(f"Gemini 目录  ：{paths.gemini_dir}")
    print(f"当前配置      ：{current or '-'}")
    print(f"当前账号邮箱  ：{email or '-'}")
    print(f"OAuth 文件    ：{paths.oauth_creds}")
    return 0


def command_delete(args: argparse.Namespace, paths: Paths) -> int:
    ensure_supported_storage()
    profile = validate_profile_name(args.profile)
    target = profile_dir(paths, profile)
    if not target.exists():
        raise ProfileError(f"配置 '{profile}' 不存在。")
    shutil.rmtree(target)
    if read_current_profile(paths) == profile:
        try:
            paths.current_profile.unlink()
        except FileNotFoundError:
            pass
    print(f"已删除配置 '{profile}'。当前 Gemini 凭据未被修改。")
    return 0


def command_where(args: argparse.Namespace, paths: Paths) -> int:
    del args
    print(f"GEMINI_CLI_HOME ：{os.environ.get('GEMINI_CLI_HOME') or '-'}")
    print(f"Gemini home     ：{paths.gemini_home}")
    print(f"Gemini 目录     ：{paths.gemini_dir}")
    print(f"OAuth 文件      ：{paths.oauth_creds}")
    print(f"账号元数据文件  ：{paths.google_accounts}")
    print(f"配置保存目录    ：{paths.profiles_dir}")
    if os.environ.get(ENCRYPTED_STORAGE_ENV, "").strip().lower() == "true":
        print(f"警告            ：{ENCRYPTED_STORAGE_ENV}=true；文件式切换已禁用。")
    return 0


def prompt_profile_name(action: str) -> str | None:
    raw = input(f"请输入要{action}的配置名（例如 work、personal；直接回车取消）：").strip()
    return raw or None


def run_menu_action(action, args: argparse.Namespace, paths: Paths) -> None:
    try:
        action(args, paths)
    except ProfileError as exc:
        print(f"错误：{exc}")


def command_menu(args: argparse.Namespace, paths: Paths) -> int:
    del args
    while True:
        print()
        print("=" * 58)
        print("Gemini CLI OAuth 多账号切换工具")
        print("=" * 58)
        print("1. 保存当前 Gemini 登录状态为配置")
        print("2. 列出已保存配置")
        print("3. 切换到某个配置")
        print("4. 查看当前状态")
        print("5. 删除某个配置")
        print("6. 显示正在操作的 Gemini 凭据目录")
        print("0. 退出")
        print("-" * 58)
        choice = input("请选择操作编号：").strip().lower()

        if choice in {"0", "q", "quit", "exit", "退出"}:
            print("已退出。")
            return 0
        if choice == "1":
            profile = prompt_profile_name("保存")
            if profile:
                run_menu_action(command_save, argparse.Namespace(profile=profile), paths)
        elif choice == "2":
            run_menu_action(command_list, argparse.Namespace(), paths)
        elif choice == "3":
            profile = prompt_profile_name("切换")
            if profile:
                run_menu_action(command_switch, argparse.Namespace(profile=profile), paths)
        elif choice == "4":
            run_menu_action(command_current, argparse.Namespace(), paths)
        elif choice == "5":
            profile = prompt_profile_name("删除")
            if profile:
                confirm = input(f"确认删除配置 '{profile.strip().lower()}'？输入 y 确认：").strip().lower()
                if confirm == "y":
                    run_menu_action(command_delete, argparse.Namespace(profile=profile), paths)
                else:
                    print("已取消删除。")
        elif choice == "6":
            run_menu_action(command_where, argparse.Namespace(), paths)
        else:
            print("无效选项，请输入 0-6。")

        input("\n按 Enter 返回菜单...")


def is_gemini_running() -> bool:
    try:
        if os.name == "nt":
            command = [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "$matches = Get-CimInstance Win32_Process | "
                    "Where-Object { $_.CommandLine -and "
                    "$_.CommandLine -match '(?i)(@google[/\\\\]gemini-cli|gemini-cli|[/\\\\]gemini(\\.cmd)?(\\s|$))' -and "
                    "$_.CommandLine -notmatch 'gemini_oauth_profiles|gemini-oauth-profiles|Get-CimInstance' }; "
                    "if ($matches) { '1' }"
                ),
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            return "1" in result.stdout

        result = subprocess.run(
            ["ps", "-eo", "args="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        current = str(Path(__file__).name)
        for line in result.stdout.splitlines():
            lowered = line.lower()
            if current.lower() in lowered:
                continue
            if "@google/gemini-cli" in lowered or re.search(r"(^|\s)gemini(\s|$)", lowered):
                return True
    except Exception:
        return False
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="保存和恢复 Gemini CLI v0.41.1 浏览器 OAuth 多账号配置。"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    save_parser = subparsers.add_parser("save", help="保存当前 Gemini OAuth 状态。")
    save_parser.add_argument("profile", help="要创建或更新的配置名。")
    save_parser.set_defaults(func=command_save)

    list_parser = subparsers.add_parser("list", help="列出已保存配置。")
    list_parser.set_defaults(func=command_list)

    switch_parser = subparsers.add_parser("switch", help="恢复指定配置。")
    switch_parser.add_argument("profile", help="要恢复的配置名。")
    switch_parser.set_defaults(func=command_switch)

    current_parser = subparsers.add_parser("current", help="查看当前状态。")
    current_parser.set_defaults(func=command_current)

    delete_parser = subparsers.add_parser("delete", help="删除已保存配置。")
    delete_parser.add_argument("profile", help="要删除的配置名。")
    delete_parser.set_defaults(func=command_delete)

    where_parser = subparsers.add_parser("where", help="显示 Gemini 凭据路径。")
    where_parser.set_defaults(func=command_where)

    menu_parser = subparsers.add_parser("menu", help="打开中文菜单。")
    menu_parser.set_defaults(func=command_menu)

    return parser


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    paths = get_paths()
    if not argv:
        return command_menu(argparse.Namespace(), paths)

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args, paths)
    except ProfileError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
