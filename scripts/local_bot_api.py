from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
SOURCE_DIR = ROOT_DIR / "tools" / "telegram-bot-api-src"
BUILD_DIR = ROOT_DIR / "tools" / "telegram-bot-api-build"
BINARY_PATH = BUILD_DIR / "telegram-bot-api.exe"
DATA_DIR = ROOT_DIR / "tools" / "telegram-bot-api-data"
TEMP_DIR = DATA_DIR / "temp"
LOG_DIR = ROOT_DIR / "tools" / "telegram-bot-api-logs"
LOG_PATH = LOG_DIR / "telegram-bot-api.log"
PID_PATH = ROOT_DIR / "tools" / "telegram-bot-api.pid"
LOCAL_BOT_API_URL = "http://127.0.0.1:8081"
MSYS_BIN_DIR = Path(r"C:\msys64\mingw64\bin")
SUBST_DRIVE = "T:"


def parse_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in raw_line:
            continue
        key, value = raw_line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


def update_env_file(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = updates.copy()
    result: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            result.append(line)
            continue

        key, _ = line.split("=", 1)
        key = key.strip()
        if key in remaining:
            result.append(f"{key}={remaining.pop(key)}")
        else:
            result.append(line)

    if result and result[-1] != "":
        result.append("")
    for key, value in remaining.items():
        result.append(f"{key}={value}")

    path.write_text("\n".join(result) + "\n", encoding="utf-8")


def run_command(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT_DIR,
        check=check,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def ensure_binary_dependencies() -> None:
    if not MSYS_BIN_DIR.exists():
        raise RuntimeError(f"MSYS2 runtime directory is missing: {MSYS_BIN_DIR}")


def ensure_source_checkout() -> None:
    if not SOURCE_DIR.exists():
        raise RuntimeError(
            f"Source directory is missing: {SOURCE_DIR}\n"
            "Clone https://github.com/tdlib/telegram-bot-api into tools/telegram-bot-api-src first."
        )


def ensure_subst_drive() -> None:
    run_command(["cmd", "/c", "subst", SUBST_DRIVE, str(ROOT_DIR)])


def subst_path(path: Path) -> str:
    relative = path.resolve().relative_to(ROOT_DIR.resolve())
    if not str(relative):
        return f"{SUBST_DRIVE}\\"
    return f"{SUBST_DRIVE}\\{relative.as_posix().replace('/', '\\')}"


def call_bot_api(base_url: str, bot_token: str, method: str) -> dict[str, object]:
    url = f"{base_url}/bot{bot_token}/{method}"
    request = urllib.request.Request(url, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} failed with HTTP {exc.code}: {payload}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method} request failed: {exc.reason}") from exc


def log_out_from_cloud(bot_token: str) -> None:
    try:
        payload = call_bot_api("https://api.telegram.org", bot_token, "logOut")
    except RuntimeError as exc:
        message = str(exc)
        if 'HTTP 400' in message and '"description":"Logged out"' in message:
            print("Cloud Bot API already logged out.")
            return
        raise
    if payload.get("ok"):
        print("Cloud Bot API logOut completed.")
        return

    description = str(payload.get("description") or "Unknown error")
    raise RuntimeError(f"logOut failed: {description}")


def configure_local_env(api_id: str, api_hash: str) -> None:
    update_env_file(
        ENV_PATH,
        {
            "USE_LOCAL_BOT_API": "true",
            "BOT_API_SERVER": LOCAL_BOT_API_URL,
            "MAX_UPLOAD_SIZE_MB": "1900",
            "TELEGRAM_API_ID": api_id,
            "TELEGRAM_API_HASH": api_hash,
        },
    )


def configure_cloud_env() -> None:
    update_env_file(
        ENV_PATH,
        {
            "USE_LOCAL_BOT_API": "false",
            "BOT_API_SERVER": LOCAL_BOT_API_URL,
            "MAX_UPLOAD_SIZE_MB": "50",
        },
    )


def require_local_server_credentials(env: dict[str, str]) -> tuple[str, str]:
    api_id = env.get("TELEGRAM_API_ID", "").strip()
    api_hash = env.get("TELEGRAM_API_HASH", "").strip()
    if not api_id or not api_hash:
        raise RuntimeError(
            "TELEGRAM_API_ID and TELEGRAM_API_HASH are required. "
            "Get them from https://my.telegram.org and put them into .env."
        )
    return api_id, api_hash


def read_pid() -> int | None:
    if not PID_PATH.exists():
        return None
    try:
        return int(PID_PATH.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def is_process_alive(pid: int) -> bool:
    result = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        check=False,
        capture_output=True,
    )
    return f'"{pid}"'.encode("ascii") in result.stdout


def ensure_not_running() -> None:
    pid = read_pid()
    if pid is None:
        return
    if is_process_alive(pid):
        raise RuntimeError(f"Local Bot API is already running with PID {pid}.")
    PID_PATH.unlink(missing_ok=True)


def wait_until_local_api_is_ready(bot_token: str, timeout_seconds: int = 30) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            payload = call_bot_api(LOCAL_BOT_API_URL, bot_token, "getMe")
        except RuntimeError:
            time.sleep(1)
            continue

        if payload.get("ok"):
            return
        time.sleep(1)
    raise RuntimeError("Local Bot API didn't become ready in time. Check the log file.")


def cmd_build(_: argparse.Namespace) -> int:
    ensure_source_checkout()
    ensure_binary_dependencies()
    ensure_subst_drive()

    source_path = subst_path(SOURCE_DIR)
    build_path = subst_path(BUILD_DIR)
    configure_args = [
        "cmake",
        "-S",
        source_path,
        "-B",
        build_path,
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_C_COMPILER=C:/msys64/mingw64/bin/gcc.exe",
        "-DCMAKE_CXX_COMPILER=C:/msys64/mingw64/bin/g++.exe",
        "-DCMAKE_C_STANDARD=11",
        "-DCMAKE_C_EXTENSIONS=ON",
        "-DOPENSSL_ROOT_DIR=C:/msys64/mingw64",
        "-DZLIB_ROOT=C:/msys64/mingw64",
    ]
    build_args = ["cmake", "--build", build_path, "--parallel", "4"]

    for args in (configure_args, build_args):
        result = subprocess.run(args, cwd=ROOT_DIR, text=True, encoding="utf-8")
        if result.returncode != 0:
            raise RuntimeError(f"Command failed: {' '.join(args)}")

    print(f"Built {BINARY_PATH}")
    return 0


def cmd_up(args: argparse.Namespace) -> int:
    env = parse_env_file(ENV_PATH)
    api_id, api_hash = require_local_server_credentials(env)
    bot_token = env.get("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is missing in .env.")

    if not BINARY_PATH.exists():
        if args.skip_build:
            raise RuntimeError(f"Binary is missing: {BINARY_PATH}. Run the build command first.")
        cmd_build(args)

    ensure_not_running()

    if not args.skip_logout:
        log_out_from_cloud(bot_token)

    if args.configure_env:
        configure_local_env(api_id, api_hash)
        print("Updated .env for local Bot API mode.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    child_env = os.environ.copy()
    child_env["PATH"] = f"{MSYS_BIN_DIR};{child_env.get('PATH', '')}"
    child_env["TELEGRAM_API_ID"] = api_id
    child_env["TELEGRAM_API_HASH"] = api_hash

    args_list = [
        str(BINARY_PATH),
        "--local",
        "--http-port=8081",
        f"--dir={DATA_DIR}",
        f"--temp-dir={TEMP_DIR}",
        f"--log={LOG_PATH}",
        "--verbosity=2",
    ]

    process = subprocess.Popen(
        args_list,
        cwd=BINARY_PATH.parent,
        env=child_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    PID_PATH.write_text(str(process.pid), encoding="utf-8")

    try:
        wait_until_local_api_is_ready(bot_token)
    except RuntimeError:
        if is_process_alive(process.pid):
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False)
        PID_PATH.unlink(missing_ok=True)
        raise

    print(f"Local Bot API is running with PID {process.pid} at {LOCAL_BOT_API_URL}")
    print(f"Log file: {LOG_PATH}")
    return 0


def cmd_down(args: argparse.Namespace) -> int:
    pid = read_pid()
    if pid is None:
        raise RuntimeError("PID file is missing. Local Bot API is not managed by this script.")

    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False, capture_output=True)
    PID_PATH.unlink(missing_ok=True)

    if args.restore_cloud_env:
        configure_cloud_env()
        print("Updated .env for cloud Bot API mode.")

    print(f"Stopped local Bot API process {pid}.")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    pid = read_pid()
    if pid is None:
        print("Local Bot API is not running.")
        return 0

    if not is_process_alive(pid):
        PID_PATH.unlink(missing_ok=True)
        print("PID file was stale. Local Bot API is not running.")
        return 0

    print(f"Local Bot API is running with PID {pid}.")
    print(f"Binary: {BINARY_PATH}")
    print(f"Log file: {LOG_PATH}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage a local telegram-bot-api binary for this bot."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="Configure and build telegram-bot-api.exe.")
    build_parser.set_defaults(func=cmd_build)

    up_parser = subparsers.add_parser("up", help="Start local telegram-bot-api.exe.")
    up_parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Fail instead of building automatically if telegram-bot-api.exe is missing.",
    )
    up_parser.add_argument(
        "--skip-logout",
        action="store_true",
        help="Do not call logOut on the cloud Bot API before switching.",
    )
    up_parser.add_argument(
        "--no-configure-env",
        action="store_false",
        dest="configure_env",
        help="Do not switch USE_LOCAL_BOT_API/MAX_UPLOAD_SIZE_MB in .env.",
    )
    up_parser.set_defaults(configure_env=True, func=cmd_up)

    down_parser = subparsers.add_parser("down", help="Stop the local telegram-bot-api.exe process.")
    down_parser.add_argument(
        "--restore-cloud-env",
        action="store_true",
        help="Switch .env back to the default cloud Bot API limits.",
    )
    down_parser.set_defaults(func=cmd_down)

    status_parser = subparsers.add_parser("status", help="Show process status.")
    status_parser.set_defaults(func=cmd_status)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
