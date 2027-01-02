"""Run from the repository root with Python 3.12+. Ctrl+C stops both servers."""

import argparse
import os
import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
backend = root / "backend"
frontend = root / "frontend"
python = backend / (
    ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
)
vite = frontend / "node_modules/vite/bin/vite.js"


def api(*args):
    subprocess.run([str(python), "-m", *args], cwd=backend, check=True)


def open_role_windows():
    from ctypes import windll, wintypes

    edge = next(
        (
            Path(os.environ[key]) / "Microsoft/Edge/Application/msedge.exe"
            for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
            if key in os.environ
            and (Path(os.environ[key]) / "Microsoft/Edge/Application/msedge.exe").is_file()
        ),
        None,
    )
    if edge is None:
        print("请在两个独立浏览器配置中分别打开 /passenger 和 /driver。")
        return
    profiles = Path(os.environ["LOCALAPPDATA"]) / "Tongtu" / "DemoBrowser"
    for role in ("passenger", "driver"):
        window = subprocess.Popen(
            [
                str(edge),
                f"--user-data-dir={profiles / role}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--new-window",
                f"http://127.0.0.1:5173/login?localDemo={role}",
            ]
        )
        if role == "passenger":
            windll.user32.WaitForInputIdle(wintypes.HANDLE(int(window._handle)), 8000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Install, migrate, and seed a local development database",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run backend and frontend checks instead of starting",
    )
    parser.add_argument("--no-browser", action="store_true", help="Skip local role windows on Windows")
    args = parser.parse_args()
    node = shutil.which("node")
    pnpm = shutil.which("pnpm.cmd" if os.name == "nt" else "pnpm")
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    package = [pnpm] if pnpm else [npx, "--yes", "pnpm@11.25.0"]
    if not node or ((args.setup or args.check) and not (pnpm or npx)):
        sys.exit("需要 Node.js 24 和 pnpm 11，请查看 README。")
    if args.setup:
        if sys.version_info < (3, 12):
            sys.exit("请使用 Python 3.12 或更新版本。")
        if not python.exists():
            venv.create(backend / ".venv", with_pip=True)
        api("pip", "install", "-c", "requirements.lock", "-e", ".[dev]")
        subprocess.run(
            [*package, "install", "--frozen-lockfile"], cwd=frontend, check=True
        )
        api("app.seed", "--migrate")
        return
    if not python.exists() or not vite.exists():
        sys.exit("请先运行 python scripts/dev.py --setup")
    if args.check:
        subprocess.run(
            [sys.executable, str(root / "scripts/check_team_plan.py")], check=True
        )
        subprocess.run(
            [sys.executable, str(root / "scripts/test_team_plan.py")], check=True
        )
        api("ruff", "check", "app", "tests", "mysql_tests", "migrations")
        api("ruff", "format", "--check", "app", "tests", "mysql_tests", "migrations")
        api("pytest", "-q")
        for task in ("format:check", "test", "build"):
            subprocess.run([*package, "run", task], cwd=frontend, check=True)
        return
    processes = []
    try:
        processes.append(
            subprocess.Popen(
                [
                    str(python),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                    "--no-access-log",
                ],
                cwd=backend,
            )
        )
        processes.append(subprocess.Popen([node, str(vite)], cwd=frontend))
        processes.append(
            subprocess.Popen(
                [str(python), "-m", "app.workers", "--scan-orders", "--watch", "--limit", "100"],
                cwd=backend,
            )
        )
        if os.name == "nt" and not args.no_browser and not os.getenv("CI"):
            for _ in range(60):
                if any(child.poll() is not None for child in processes):
                    break
                try:
                    with (
                        urlopen("http://127.0.0.1:5173", timeout=1),
                        urlopen("http://127.0.0.1:8000/api/v1/health", timeout=1),
                    ):
                        pass
                except OSError:
                    time.sleep(0.5)
                    continue
                open_role_windows()
                break
        while all(child.poll() is None for child in processes):
            time.sleep(0.5)
        sys.exit("一个服务已停止，请查看上面的日志。")
    except KeyboardInterrupt:
        pass
    finally:
        for child in processes:
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__ == "__main__":
    main()
