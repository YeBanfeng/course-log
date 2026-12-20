"""云村小站 PC 端入口。

双击桌面快捷方式后：
1. 如果本地服务没有运行，隐藏启动 server.py；
2. 如果串口桥没有运行，隐藏启动 serial_bridge.py；
3. 用 Edge 的 --app 模式打开控制/投影窗口（没有标签栏和地址栏）。

这样板子和屏幕装进盒子后，不需要再按底板上的 BOOT 键，页面切换、天气、
歌词、课程、教学周和壁纸都可以在这个电脑窗口里操作。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
import webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(BASE, "server")
APP_URL = "http://127.0.0.1:8787/"
HEALTH_URL = "http://127.0.0.1:8787/api/health"
PROFILE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", BASE), "CampusCast", "EdgeProfile")


def healthy(timeout=1.5):
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def process_running(script_name):
    try:
        import psutil

        for p in psutil.process_iter(["name", "cmdline"]):
            name = (p.info.get("name") or "").lower()
            cmd = " ".join(p.info.get("cmdline") or [])
            if name in ("python.exe", "pythonw.exe") and script_name in cmd:
                return True
    except Exception:
        pass
    return False


def bridge_running():
    return process_running("serial_bridge.py")


def gateway_running():
    return process_running("remote_gateway.py")


def hidden_popen(args, log_name):
    os.makedirs(os.path.dirname(os.path.join(BASE, log_name)), exist_ok=True)
    log = open(os.path.join(BASE, log_name), "ab", buffering=0)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(
        args,
        cwd=SERVER_DIR,
        stdout=log,
        stderr=log,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    log.close()
    return p


def start_server():
    hidden_popen([sys.executable, "server.py"], "pc_server.log")


def start_bridge():
    if bridge_running():
        return
    hidden_popen([sys.executable, "serial_bridge.py", "--port", "COM12"], "pc_bridge.log")


def start_gateway():
    if gateway_running():
        return
    hidden_popen([sys.executable, "remote_gateway.py"], "pc_gateway.log")


def find_edge():
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return ""


def open_app_window():
    edge = find_edge()
    if not edge:
        webbrowser.open(APP_URL)
        return
    os.makedirs(PROFILE_DIR, exist_ok=True)
    subprocess.Popen(
        [
            edge,
            "--app=" + APP_URL,
            "--user-data-dir=" + PROFILE_DIR,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=msEdgeFirstRunExperience",
            "--window-size=1280,1000",
        ]
    )


def main():
    services_only = "--services-only" in sys.argv
    no_open = "--no-open" in sys.argv

    if not healthy():
        start_server()
        for _ in range(50):
            if healthy(timeout=1.0):
                break
            time.sleep(0.5)
    start_gateway()
    start_bridge()

    if healthy() and not no_open and not services_only:
        open_app_window()
    elif not healthy() and not no_open:
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0,
                "云村小站 PC 服务启动失败。\n请查看 pc_server.log，或手动运行 server\\server.py。",
                "云村小站",
                0x10,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
