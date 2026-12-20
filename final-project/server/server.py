"""云村小站 PC 端数据与控制服务。

- ESP32 固件轮询 GET /api/state 获取当前显示数据。
- 浏览器打开 http://<电脑IP>:8787/ 可以查看当前屏幕数据、修改显示内容、
  手动切换“数据页 / 歌词氛围页”。

运行:
    python server.py

依赖:
    pip install -r requirements.txt
"""

from __future__ import annotations

import asyncio
import bisect
import copy
import json
import math
import os
import re
import secrets
import glob
import shutil
import socket
import subprocess
import struct
import sys
import threading
import time
from datetime import datetime
from io import BytesIO

import requests
from flask import Flask, Response, jsonify, request

_HTTP = requests.Session()
_HTTP.trust_env = False  # ignore the local FlClash/system proxy

try:
    from elog_watcher import CloudMusicElog
    ELOG_AVAILABLE = True
except Exception:
    CloudMusicElog = None
    ELOG_AVAILABLE = False

try:
    from preview_renderer import render_preview
    PREVIEW_AVAILABLE = True
except Exception:
    render_preview = None
    PREVIEW_AVAILABLE = False

try:
    from schedule_parser import parse_timetable_text, normalize_schedule
    SCHEDULE_PARSER_AVAILABLE = True
except Exception:
    parse_timetable_text = None
    normalize_schedule = None
    SCHEDULE_PARSER_AVAILABLE = False

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    HAS_PIL = True
except Exception:
    HAS_PIL = False

try:
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    HAS_WINSDK = True
except Exception as exc:  # 非 Windows 或未安装 winsdk 时仍能显示课表/天气
    HAS_WINSDK = False
    WINSDK_ERROR = str(exc)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
CONTROL_PATH = os.path.join(BASE_DIR, "control.json")
WALLPAPER_PATH = os.path.join(BASE_DIR, "wallpaper.raw")
WALLPAPER_SOURCE_PATH = os.path.join(BASE_DIR, "wallpaper_source.dat")
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
DISCOVERY_PORT = 8789

WMO_TEXT = {
    0: "晴",
    1: "少云",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "大毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨",
    81: "强阵雨",
    82: "暴雨",
    85: "阵雪",
    86: "强阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "强雷阵雨伴冰雹",
}

app = Flask(__name__)


def load_config():
    defaults = {
        "host": "0.0.0.0",
        "port": 8787,
        "latitude": 30.5728,
        "longitude": 104.0668,
        "weather_refresh_sec": 900,
        "lyrics_offset_sec": 0.0,
        "teaching_week": 16,
        "schedule_file": "schedule.json",
        "lyrics_dir": "lyrics",
        "lyrics_cache_dir": "lyrics_cache",
        "remote_token": "",
        "remote_gateway_port": 8788,
        "ngrok_enabled": False,
        "ngrok_url": "",
    }
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            defaults.update(json.load(f))
    return defaults


CONFIG = load_config()


def save_config():
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(CONFIG, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print("config save failed:", exc)


def ensure_remote_token():
    token = str(CONFIG.get("remote_token") or "").strip()
    if not token:
        token = secrets.token_urlsafe(24)
        CONFIG["remote_token"] = token
        save_config()
    return token


REMOTE_TOKEN = ensure_remote_token()

CONTROL_DEFAULT = {
    "page": 0,
    "page_rev": 0,
    "wallpaper_rev": 0,
    "cover_rev": 0,
    "wifi_enabled": True,
    "appearance": {
        "main": {"brightness": 0.48, "blur": 1.2},
        "ambiance": {"brightness": 0.52, "blur": 1.6},
    },
    "week": None,
    "weather_override": {
        "enabled": False,
        "temp": 18,
        "text": "多云",
        "humidity": 60,
        "code": 2,
    },
    "lyrics_override": {
        "enabled": False,
        "playing": True,
        "title": "",
        "artist": "",
        "line": "",
        "next1": "",
        "next2": "",
        "pos": 0.0,
        "duration": 0.0,
    },
    "schedule_override": {
        "enabled": False,
        "items": [],
    },
}
CONTROL_LOCK = threading.Lock()


def load_control():
    control = copy.deepcopy(CONTROL_DEFAULT)
    if os.path.exists(CONTROL_PATH):
        try:
            with open(CONTROL_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for key in ("page", "page_rev", "week", "wallpaper_rev", "cover_rev"):
                if key in saved:
                    control[key] = saved[key]
            if "wifi_enabled" in saved:
                control["wifi_enabled"] = bool(saved["wifi_enabled"])
            for key in ("weather_override", "lyrics_override", "schedule_override"):
                if isinstance(saved.get(key), dict):
                    control[key].update(saved[key])
            saved_appearance = saved.get("appearance")
            if isinstance(saved_appearance, dict):
                for section in ("main", "ambiance"):
                    item = saved_appearance.get(section)
                    if isinstance(item, dict):
                        try:
                            brightness = max(0.05, min(1.5, float(item.get("brightness", control["appearance"][section]["brightness"]))))
                            blur = max(0.0, min(6.0, float(item.get("blur", control["appearance"][section]["blur"]))))
                            control["appearance"][section] = {"brightness": brightness, "blur": blur}
                        except Exception:
                            pass
        except Exception:
            pass
    if control.get("week") is None:
        control["week"] = CONFIG.get("teaching_week", 16)
    try:
        control["page"] = 1 if int(control.get("page", 0)) else 0
    except Exception:
        control["page"] = 0
    try:
        control["page_rev"] = int(control.get("page_rev", 0))
    except Exception:
        control["page_rev"] = 0
    try:
        control["wallpaper_rev"] = int(control.get("wallpaper_rev", 0))
    except Exception:
        control["wallpaper_rev"] = 0
    try:
        control["cover_rev"] = int(control.get("cover_rev", 0))
    except Exception:
        control["cover_rev"] = 0
    return control


CONTROL = load_control()


def appearance_for(page):
    with CONTROL_LOCK:
        item = copy.deepcopy((CONTROL.get("appearance") or {}).get(page, {}))
    if page == "main":
        return {
            "brightness": max(0.05, min(1.5, float(item.get("brightness", 0.48)))),
            "blur": max(0.0, min(6.0, float(item.get("blur", 1.2)))),
        }
    return {
        "brightness": max(0.05, min(1.5, float(item.get("brightness", 0.52)))),
        "blur": max(0.0, min(6.0, float(item.get("blur", 1.6)))),
    }


def save_control():
    try:
        with open(CONTROL_PATH, "w", encoding="utf-8") as f:
            json.dump(CONTROL, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print("保存 control.json 失败:", exc)


MEDIA_LOCK = threading.Lock()
MEDIA = {
    "available": False,
    "playing": False,
    "title": "",
    "artist": "",
    "position": 0.0,
    "duration": 0.0,
    "source": "",
    "updated": 0.0,
}
MEDIA_ERROR = "" if HAS_WINSDK else f"winsdk 不可用: {WINSDK_ERROR}"
ELOG_WATCHER = None

WIFI_LOCK = threading.Lock()
WIFI_STATE = {
    "state": "idle",
    "message": "尚未扫描 WiFi",
    "networks": [],
    "ip": "",
    "ssid": "",
    "remote_base": "",
}
DEVICE_COMMAND_LOCK = threading.Lock()
DEVICE_COMMAND = None

DEVICE_LINK_LOCK = threading.Lock()
LAST_WIFI_REQUEST = 0.0
LAST_WIFI_IP = ""

AUTOSTART_NAME = "YuncunStationServices.lnk"
AUTOSTART_VBS_NAME = "YuncunStationServices.vbs"


def autostart_dir():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return ""
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")


def autostart_path():
    directory = autostart_dir()
    return os.path.join(directory, AUTOSTART_NAME) if directory else ""


def autostart_vbs_path():
    directory = autostart_dir()
    return os.path.join(directory, AUTOSTART_VBS_NAME) if directory else ""


def autostart_command():
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pythonw):
        exe = pythonw
    app = os.path.join(os.path.dirname(BASE_DIR), "pc_app.py")
    return exe, app

NGROK_LOCK = threading.Lock()
NGROK_PROCESS = None
NGROK_LOG = None
NGROK_STATE = {"running": False, "ready": False, "message": "未启用", "url": ""}


def find_ngrok():
    found = shutil.which("ngrok")
    if found:
        return found
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "ngrok.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "ngrok", "ngrok.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ngrok", "ngrok.exe"),
    ]
    winget_match = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Ngrok.Ngrok_*\ngrok.exe")
    candidates.extend(glob.glob(winget_match))
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return ""


def ngrok_ready(url):
    try:
        r = _HTTP.get("http://127.0.0.1:4040/api/tunnels", timeout=1.5)
        if r.status_code != 200:
            return False
        data = r.json()
        wanted = str(url or "").rstrip("/")
        for tunnel in data.get("tunnels") or []:
            if str(tunnel.get("public_url", "")).rstrip("/") == wanted:
                return True
    except Exception:
        pass
    return False


def stop_ngrok():
    global NGROK_PROCESS, NGROK_LOG
    with NGROK_LOCK:
        proc = NGROK_PROCESS
        log = NGROK_LOG
        NGROK_PROCESS = None
        NGROK_LOG = None
        NGROK_STATE.update({"running": False, "ready": False, "message": "已停止"})
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    if log is not None:
        try:
            log.close()
        except Exception:
            pass


def start_ngrok():
    global NGROK_PROCESS, NGROK_LOG
    url = str(CONFIG.get("ngrok_url") or "").strip().rstrip("/")
    if not CONFIG.get("ngrok_enabled"):
        with NGROK_LOCK:
            NGROK_STATE.update({"running": False, "ready": False, "message": "未启用", "url": ""})
        return False
    if not url.startswith("https://"):
        with NGROK_LOCK:
            NGROK_STATE.update({"running": False, "ready": False, "message": "请填写 HTTPS 固定域名", "url": ""})
        return False
    exe = find_ngrok()
    if not exe:
        with NGROK_LOCK:
            NGROK_STATE.update({"running": False, "ready": False, "message": "未找到 ngrok.exe，请先安装 ngrok", "url": url})
        return False
    with NGROK_LOCK:
        if NGROK_PROCESS is not None and NGROK_PROCESS.poll() is None:
            return True
        try:
            log_path = os.path.join(os.path.dirname(BASE_DIR), "pc_ngrok.log")
            log = open(log_path, "ab", buffering=0)
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            domain = url.replace("https://", "").replace("http://", "").split("/")[0]
            NGROK_PROCESS = subprocess.Popen(
                [exe, "http", str(CONFIG.get("remote_gateway_port", 8788)), "--domain", domain,
                 "--log", "stdout", "--log-format", "logfmt"],
                stdout=log,
                stderr=log,
                stdin=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
            )
            NGROK_LOG = log
            NGROK_STATE.update({"running": True, "ready": False, "message": "ngrok 已启动，等待公网就绪...", "url": url})
            return True
        except Exception as exc:
            NGROK_STATE.update({"running": False, "ready": False, "message": "启动 ngrok 失败: %s" % exc, "url": url})
            return False


def ngrok_manager_loop():
    while True:
        try:
            if CONFIG.get("ngrok_enabled"):
                with NGROK_LOCK:
                    proc = NGROK_PROCESS
                    url = str(CONFIG.get("ngrok_url", "")).strip().rstrip("/")
                    running = proc is not None and proc.poll() is None
                if proc is None or proc.poll() is not None:
                    start_ngrok()
                elif running and not NGROK_STATE.get("ready") and ngrok_ready(url):
                    with NGROK_LOCK:
                        NGROK_STATE.update({"ready": True, "message": "ngrok 公网已就绪"})
            else:
                with NGROK_LOCK:
                    proc = NGROK_PROCESS
                if proc is not None and proc.poll() is None:
                    stop_ngrok()
        except Exception:
            pass
        time.sleep(5)


@app.before_request
def _mark_device_link():
    global LAST_WIFI_REQUEST, LAST_WIFI_IP
    if not request.path.startswith("/api/"):
        return None
    remote = (request.remote_addr or "").replace("::ffff:", "")
    is_local = remote in ("127.0.0.1", "::1", "")
    if request.headers.get("X-Device-Link") == "wifi" or not is_local:
        with DEVICE_LINK_LOCK:
            LAST_WIFI_REQUEST = time.time()
            if not is_local and remote:
                LAST_WIFI_IP = remote
    if request.path.startswith("/api/") and not is_local:
        supplied = request.headers.get("X-Device-Token", "")
        if not REMOTE_TOKEN or supplied != REMOTE_TOKEN:
            return jsonify({"ok": False, "error": "unauthorized"}), 401
    return None

LYRIC_CACHE = {}          # key -> {"id": ..., "lines": [(sec, text)], "duration": ..., "raw": ...}
LYRIC_FAIL = {}           # key -> next retry unix time
COVER_ID_CACHE = {}       # key -> (song_id, fetched)
SONG_DETAIL_CACHE = {}    # song_id -> {"name", "artist", "duration", "cover"}
COVER_URL_CACHE = {}      # song_id -> image URL
COVER_RAW_CACHE = {}      # song_id -> 80x64 RGB565 bytes
WEATHER_CACHE = {"data": None, "fetched": 0.0}
SCHEDULE_CACHE = {"data": None, "mtime": 0.0}
CACHE_LOCK = threading.Lock()


def local_now():
    return datetime.now()


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def discovery_broadcaster():
    """Announce this server on the local LAN; the board listens on UDP 8789."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while True:
        try:
            ip = local_ip()
            if ip and not ip.startswith("127."):
                message = ("YUNCUN_HTTP %s %d" % (ip, int(CONFIG["port"]))).encode("ascii")
                sock.sendto(message, ("255.255.255.255", DISCOVERY_PORT))
                if ip.count(".") == 3:
                    sock.sendto(message, (ip.rsplit(".", 1)[0] + ".255", DISCOVERY_PORT))
        except Exception:
            pass
        time.sleep(2)


def weekday_index():
    return local_now().weekday()


# ---------------------------------------------------------------------------
# 日程
# ---------------------------------------------------------------------------

def load_schedule():
    path = os.path.join(BASE_DIR, CONFIG["schedule_file"])
    if not os.path.exists(path):
        return {}
    mtime = os.path.getmtime(path)
    with CACHE_LOCK:
        if SCHEDULE_CACHE["mtime"] == mtime and SCHEDULE_CACHE["data"] is not None:
            return SCHEDULE_CACHE["data"]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    with CACHE_LOCK:
        SCHEDULE_CACHE["data"] = data
        SCHEDULE_CACHE["mtime"] = mtime
    return data


SCHEDULE_WRITE_LOCK = threading.Lock()


def save_schedule_data(data):
    normalized, err = normalize_schedule(data) if normalize_schedule else (None, "课程表解析模块不可用")
    if err:
        return None, err
    path = os.path.join(BASE_DIR, CONFIG["schedule_file"])
    with SCHEDULE_WRITE_LOCK:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(normalized, f, ensure_ascii=False, indent=2)
    with CACHE_LOCK:
        SCHEDULE_CACHE["mtime"] = 0.0
        SCHEDULE_CACHE["data"] = None
    return normalized, ""


def classes_for_today():
    if CONTROL["schedule_override"].get("enabled"):
        items = CONTROL["schedule_override"].get("items") or []
        return items if isinstance(items, list) else []
    data = load_schedule()
    if not isinstance(data, dict):
        return []
    classes = data.get(str(weekday_index() + 1), [])
    return classes if isinstance(classes, list) else []


def _time_to_minutes(value):
    try:
        parts = str(value).strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return None


def build_schedule():
    now = local_now()
    now_min = now.hour * 60 + now.minute
    classes = []
    for item in classes_for_today():
        if not isinstance(item, dict):
            continue
        start = str(item.get("start", "")).strip()
        end = str(item.get("end", "")).strip()
        if not start:
            continue
        s = _time_to_minutes(start)
        e = _time_to_minutes(end) if end else None
        if s is None:
            continue
        if e is not None and e < now_min - 10:
            continue
        if s <= now_min and (e is None or now_min <= e):
            phase = "now"
        elif e is not None and e < now_min:
            phase = "past"
        else:
            phase = "next"
        classes.append({
            "start": start,
            "end": end,
            "name": str(item.get("name", "")),
            "room": str(item.get("room", "")),
            "phase": phase,
            "_start": s,
        })
    classes.sort(key=lambda x: x["_start"])

    next_idx = None
    for idx, item in enumerate(classes):
        if item["_start"] > now_min:
            next_idx = idx
            break
    if next_idx is None:
        # 没有后续课程时，把正在上的课标亮，避免完全没有高亮
        for idx, item in enumerate(classes):
            if item["phase"] == "now":
                next_idx = idx
                break

    next_in_min = 0
    if next_idx is not None:
        target = classes[next_idx]
        start_dt = now.replace(hour=target["_start"] // 60, minute=target["_start"] % 60,
                               second=0, microsecond=0)
        delta = (start_dt - now).total_seconds()
        if delta > 0:
            next_in_min = max(1, int(math.ceil(delta / 60.0)))

    result = []
    for idx, item in enumerate(classes[:2]):
        item = dict(item)
        item["highlight"] = (idx == next_idx) if next_idx is not None else False
        item.pop("_start", None)
        result.append(item)
    return result, next_in_min


# ---------------------------------------------------------------------------
# 天气
# ---------------------------------------------------------------------------

def fetch_weather():
    now = time.time()
    with CACHE_LOCK:
        if WEATHER_CACHE["data"] is not None and now - WEATHER_CACHE["fetched"] < CONFIG["weather_refresh_sec"]:
            return dict(WEATHER_CACHE["data"])
    params = {
        "latitude": CONFIG["latitude"],
        "longitude": CONFIG["longitude"],
        "current": "temperature_2m,relative_humidity_2m,weather_code",
        "timezone": "Asia/Shanghai",
    }
    data = None
    try:
        r = _HTTP.get(
            "https://api.open-meteo.com/v1/forecast",
            params=params,
            timeout=8,
            headers={"User-Agent": "campus-desk-radio/1.0"},
        )
        r.raise_for_status()
        payload = r.json()
        cur = payload.get("current") or {}
        code = int(cur.get("weather_code", -1)) if cur.get("weather_code") is not None else -1
        data = {
            "temp": round(float(cur.get("temperature_2m", 0))),
            "humidity": int(round(float(cur.get("relative_humidity_2m", 0)))),
            "text": WMO_TEXT.get(code, "天气"),
            "code": code,
        }
        with CACHE_LOCK:
            WEATHER_CACHE["data"] = data
            WEATHER_CACHE["fetched"] = now
    except Exception as exc:
        with CACHE_LOCK:
            if WEATHER_CACHE["data"] is not None:
                data = dict(WEATHER_CACHE["data"])
            else:
                data = {"temp": 0, "humidity": 0, "text": "天气暂不可用", "code": -1, "error": str(exc)}
    return data


def effective_weather():
    ov = CONTROL["weather_override"]
    if ov.get("enabled"):
        try:
            return {
                "temp": int(round(float(ov.get("temp", 18)))),
                "humidity": int(round(float(ov.get("humidity", 60)))),
                "text": str(ov.get("text", "多云")),
                "code": int(ov.get("code", 2)),
            }
        except Exception:
            pass
    return fetch_weather()


# ---------------------------------------------------------------------------
# Windows 媒体会话（网易云当前歌曲）
# ---------------------------------------------------------------------------

class MediaWorker(threading.Thread):
    """后台线程：读取 Windows SMTC 的当前播放信息。

    网易云 3.x 在部分版本里不提供播放进度（timeline 为 0），
    这种情况下用“本次识别到歌曲后的计时”作为歌词进度兜底。
    """

    def __init__(self):
        super().__init__(daemon=True, name="MediaWorker")
        self.seen_key = None
        self.elapsed = 0.0
        self.last_tick = None
        self.last_title = ""
        self.last_artist = ""

    def run(self):
        try:
            asyncio.run(self._poll())
        except Exception as exc:
            global MEDIA_ERROR
            MEDIA_ERROR = f"媒体会话异常: {exc}"

    async def _poll(self):
        while True:
            try:
                manager = await MediaManager.request_async()
                session = None
                # 优先网易云；没有网易云会话时再跟随系统当前播放器
                try:
                    for s in manager.get_sessions():
                        app_id = (s.source_app_user_model_id or "").lower()
                        if "cloudmusic" in app_id:
                            session = s
                            break
                except Exception:
                    pass
                if session is None:
                    session = manager.get_current_session()
                if session is None:
                    self._clear("no-session")
                else:
                    props = await session.try_get_media_properties_async()
                    info = session.get_playback_info()
                    timeline = session.get_timeline_properties()
                    title = (props.title or "").strip()
                    artist = (props.artist or "").strip()
                    source = (session.source_app_user_model_id or "").strip()
                    playing = info.playback_status == PlaybackStatus.PLAYING
                    pos = timeline.position.total_seconds() if timeline.position else 0.0
                    dur = timeline.end_time.total_seconds() if timeline.end_time else 0.0
                    self._update(title, artist, playing, pos, dur, source)
            except Exception as exc:
                global MEDIA_ERROR
                MEDIA_ERROR = f"媒体会话读取失败: {exc}"
            await asyncio.sleep(0.4)

    def _clear(self, reason):
        with MEDIA_LOCK:
            MEDIA.update({
                "available": False,
                "playing": False,
                "title": "",
                "artist": "",
                "position": 0.0,
                "duration": 0.0,
                "source": "",
                "reason": reason,
                "updated": time.time(),
            })
        self.seen_key = None
        self.elapsed = 0.0
        self.last_tick = None
        self.last_title = ""
        self.last_artist = ""

    def _update(self, title, artist, playing, pos, dur, source):
        now = time.monotonic()
        key = (title, artist)
        if not title:
            self._clear("no-title")
            return
        if key != self.seen_key:
            self.seen_key = key
            self.elapsed = 0.0
            self.last_tick = now
            self.last_title = title
            self.last_artist = artist
        else:
            dt = max(0.0, now - (self.last_tick or now))
            if playing:
                self.elapsed += dt
            self.last_tick = now
        # 某些播放器能给出真实进度；网易云多数版本给 0。
        position = pos if pos > 0.05 else self.elapsed
        if pos > 0.05:
            self.elapsed = pos
        with MEDIA_LOCK:
            MEDIA.update({
                "available": True,
                "playing": bool(playing),
                "title": title,
                "artist": artist,
                "position": round(position, 2),
                "duration": round(max(0.0, dur), 2),
                "source": source,
                "reason": "ok",
                "updated": time.time(),
            })


# ---------------------------------------------------------------------------
# 歌词
# ---------------------------------------------------------------------------

LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
LRC_LENGTH_RE = re.compile(r"\[length:\s*(\d{1,3}):(\d{2})\]", re.I)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Referer": "https://music.163.com/",
}


def normalize(s):
    s = (s or "").lower()
    s = re.sub(r"[\(（].*?[\)）]", "", s)
    s = re.sub(r"[\s\-_·,，.。!！?？'\"“”]", "", s)
    return s


def artist_overlap(a, b):
    a = normalize(a)
    b = normalize(b)
    if not a or not b:
        return False
    return a in b or b in a


def search_netease(title, artist):
    query = f"{title} {artist}".strip()
    r = _HTTP.get(
        "https://music.163.com/api/search/get/web",
        params={"s": query, "type": 1, "offset": 0, "total": "true", "limit": 10},
        headers=HEADERS,
        timeout=8,
    )
    r.raise_for_status()
    songs = (r.json().get("result") or {}).get("songs") or []
    nt, na = normalize(title), normalize(artist)
    best = None
    best_score = -1
    for song in songs:
        name = song.get("name") or ""
        artists = " ".join(
            str(a.get("name", "")) for a in (song.get("artists") or []) if isinstance(a, dict)
        )
        nname = normalize(name)
        title_match = nt and (nt == nname or nt in nname or nname in nt)
        artist_match = na and artist_overlap(artist, artists)
        score = 0
        if title_match:
            score += 100
        if artist_match:
            score += 100
        if nt == nname:
            score += 30
        if na and normalize(artists) == na:
            score += 30
        if not title_match and not artist_match:
            continue
        if score > best_score:
            best_score = score
            best = song
    return best


def cover_song_id(title, artist):
    """Return a NetEase song id for the current track, cached by title/artist."""
    if not title:
        return ""
    key = f"{normalize(title)}|{normalize(artist)}"
    now = time.time()
    cached = COVER_ID_CACHE.get(key)
    if cached is not None:
        sid, fetched = cached
        if sid or now - fetched < 60:
            return sid
    try:
        song = search_netease(title, artist)
        sid = str(song.get("id", "")) if song else ""
    except Exception:
        sid = ""
    COVER_ID_CACHE[key] = (sid, now)
    return sid


def song_detail(song_id):
    if not song_id:
        return None
    if song_id in SONG_DETAIL_CACHE:
        return SONG_DETAIL_CACHE[song_id]
    detail = None
    try:
        r = _HTTP.get(
            "https://music.163.com/api/song/detail",
            params={"ids": f"[{song_id}]"},
            headers=HEADERS,
            timeout=8,
        )
        r.raise_for_status()
        songs = r.json().get("songs") or []
        if songs:
            song = songs[0]
            album = song.get("album") or {}
            url = album.get("picUrl") or album.get("blurPicUrl") or ""
            if url.startswith("http://"):
                url = "https://" + url[len("http://"):]
            artists = " / ".join(
                str(a.get("name", "")) for a in (song.get("artists") or []) if isinstance(a, dict)
            )
            detail = {
                "name": str(song.get("name", "")),
                "artist": artists,
                "duration": int(song.get("duration", 0) or 0),
                "cover": url,
            }
    except Exception:
        detail = None
    SONG_DETAIL_CACHE[song_id] = detail
    return detail


def cover_url(song_id):
    if not song_id:
        return ""
    if song_id in COVER_URL_CACHE:
        return COVER_URL_CACHE[song_id]
    detail = song_detail(song_id)
    url = detail.get("cover", "") if detail else ""
    COVER_URL_CACHE[song_id] = url
    return url


def cover_raw(song_id):
    """Download the album cover, make a small dark blurry background, and return RGB565 bytes."""
    if not song_id or not HAS_PIL:
        return None
    if song_id in COVER_RAW_CACHE:
        return COVER_RAW_CACHE[song_id]
    url = cover_url(song_id)
    if not url:
        return None
    try:
        r = _HTTP.get(url, headers=HEADERS, timeout=10)
        r.raise_for_status()
        img = Image.open(BytesIO(r.content)).convert("RGB")
        img = ImageOps.fit(img, (80, 64), method=Image.LANCZOS, centering=(0.5, 0.5))
        app = appearance_for("ambiance")
        img = img.filter(ImageFilter.GaussianBlur(float(app.get("blur", 1.6))))
        img = ImageEnhance.Brightness(img).enhance(float(app.get("brightness", 0.52)))
        raw = bytearray()
        for red, green, blue in img.getdata():
            rgb565 = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            raw.extend(struct.pack("<H", rgb565))
        data = bytes(raw)
    except Exception as exc:
        print("cover fetch failed:", exc)
        return None
    COVER_RAW_CACHE[song_id] = data
    return data


def read_wallpaper_raw():
    try:
        with open(WALLPAPER_PATH, "rb") as f:
            data = f.read()
        if len(data) == 80 * 64 * 2:
            return data
    except OSError:
        pass
    return None


def read_wallpaper_source():
    try:
        with open(WALLPAPER_SOURCE_PATH, "rb") as f:
            return f.read()
    except OSError:
        return None


def wallpaper_source_from_raw():
    raw = read_wallpaper_raw()
    if not HAS_PIL or not raw:
        return None
    try:
        img = Image.new("RGB", (80, 64))
        pixels = []
        for i in range(0, len(raw), 2):
            value = raw[i] | (raw[i + 1] << 8)
            pixels.append((((value >> 11) & 31) << 3,
                           ((value >> 5) & 63) << 2,
                           (value & 31) << 3))
        img.putdata(pixels)
        out = BytesIO()
        img.save(out, format="PNG")
        data = out.getvalue()
        with open(WALLPAPER_SOURCE_PATH, "wb") as f:
            f.write(data)
        return data
    except Exception:
        return None


def process_wallpaper(data, appearance=None):
    if not HAS_PIL or not data:
        return None
    app = appearance or appearance_for("main")
    try:
        img = Image.open(BytesIO(data)).convert("RGB")
        img = ImageOps.fit(img, (80, 64), method=Image.LANCZOS, centering=(0.5, 0.5))
        img = img.filter(ImageFilter.GaussianBlur(float(app.get("blur", 1.2))))
        img = ImageEnhance.Brightness(img).enhance(float(app.get("brightness", 0.48)))
        out = bytearray()
        for red, green, blue in img.getdata():
            rgb565 = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            out.extend(struct.pack("<H", rgb565))
        return bytes(out)
    except Exception:
        return None


def parse_lrc(text):
    entries = []
    for raw in (text or "").splitlines():
        tags = LRC_TIME_RE.findall(raw)
        if not tags:
            continue
        content = LRC_TIME_RE.sub("", raw).strip()
        if not content:
            continue
        for mm, ss, frac in tags:
            ms = int(frac.ljust(3, "0")[:3]) if frac else 0
            sec = int(mm) * 60 + int(ss) + ms / 1000.0
            entries.append((sec, content))
    entries.sort(key=lambda x: x[0])
    return entries


def find_local_lyrics(title, artist):
    folder = os.path.join(BASE_DIR, CONFIG["lyrics_dir"])
    if not os.path.isdir(folder):
        return None
    nt = normalize(title)
    na = normalize(artist)
    for name in os.listdir(folder):
        if not name.lower().endswith(".lrc"):
            continue
        base = normalize(os.path.splitext(name)[0])
        if nt and nt in base and (not na or na in base or not na):
            try:
                with open(os.path.join(folder, name), "r", encoding="utf-8", errors="replace") as f:
                    return f.read()
            except OSError:
                pass
    return None


def lrclib_lookup(title, artist, duration_hint=0.0):
    """Try LRCLIB for a synced/plain lyric fallback.

    NetEase does not have LRC for every track (especially some English/EDM
    tracks), even when the song id is correct. LRCLIB is a public fallback.
    """
    if not title:
        return None
    clean_title = re.sub(r"[\(（].*?[\)）]", "", title).strip()
    clean_artist = re.split(r"\s*(?:/|&|,|;|\bfeat\.?|\bft\.?)\s*", artist or "", flags=re.I)[0].strip()
    attempts = []
    if clean_title and clean_artist:
        attempts.append({"track_name": clean_title, "artist_name": clean_artist})
    if clean_title:
        attempts.append({"q": (clean_title + " " + clean_artist).strip()})
    headers = {"User-Agent": "CampusCast/1.0 (desk-radio)"}
    results = []
    for params in attempts:
        try:
            r = _HTTP.get("https://lrclib.net/api/search", params=params, headers=headers, timeout=10)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                results.extend(data)
        except Exception:
            pass
        if results:
            break
    if not results:
        return None

    def score(item):
        synced = bool(item.get("syncedLyrics"))
        plain = bool(item.get("plainLyrics"))
        if not (synced or plain):
            return (9, 0, 9)
        dur = 0.0
        try:
            dur = float(item.get("duration") or 0)
        except Exception:
            pass
        diff = abs(dur - float(duration_hint)) if duration_hint and dur else 0.0
        return (0 if synced else 1, len(str(item.get("syncedLyrics") or item.get("plainLyrics") or "")), diff)

    results.sort(key=score)
    for item in results:
        synced = item.get("syncedLyrics") or ""
        plain = item.get("plainLyrics") or ""
        total = 0.0
        try:
            total = float(item.get("duration") or 0)
        except Exception:
            pass
        if not total:
            total = float(duration_hint or 0)
        if synced:
            lines = parse_lrc(synced)
            if lines:
                return {
                    "raw": synced,
                    "lines": lines,
                    "duration": total or (lines[-1][0] + 5.0),
                    "source": "lrclib-synced",
                }
        if plain:
            plain_lines = [line.strip() for line in plain.splitlines() if line.strip()]
            if plain_lines:
                if not total:
                    total = max(60.0, len(plain_lines) * 6.0)
                step = total / max(1, len(plain_lines))
                # Plain lyrics have no timestamps. Distribute lines evenly across
                # the track duration so the display still advances line-by-line.
                lined = [(i * step, line) for i, line in enumerate(plain_lines)]
                return {
                    "raw": plain,
                    "lines": lined,
                    "duration": total,
                    "source": "lrclib-plain",
                }
    return None


def get_lyrics(title, artist, duration_hint=0.0):
    key = f"{normalize(title)}|{normalize(artist)}"
    now = time.time()
    if key in LYRIC_FAIL and now < LYRIC_FAIL[key]:
        return None
    if key in LYRIC_CACHE:
        return LYRIC_CACHE[key]

    raw = find_local_lyrics(title, artist)
    song_id = ""
    duration = 0.0
    source = "local"
    if not raw:
        try:
            song = search_netease(title, artist)
            if song:
                song_id = str(song.get("id", ""))
                try:
                    duration = float(song.get("duration", 0)) / 1000.0
                except Exception:
                    duration = 0.0
                r = _HTTP.get(
                    "https://music.163.com/api/song/lyric",
                    params={"id": song_id, "lv": 1, "kv": 1, "tv": -1},
                    headers=HEADERS,
                    timeout=8,
                )
                r.raise_for_status()
                raw = ((r.json().get("lrc") or {}).get("lyric")) or ""
                source = "netease"
                if raw:
                    cache_dir = os.path.join(BASE_DIR, CONFIG["lyrics_cache_dir"])
                    os.makedirs(cache_dir, exist_ok=True)
                    with open(os.path.join(cache_dir, f"{song_id}.lrc"), "w", encoding="utf-8") as f:
                        f.write(raw)
        except Exception:
            raw = ""

    lines = parse_lrc(raw) if raw else []
    if not lines:
        fallback = lrclib_lookup(title, artist, duration_hint)
        if fallback:
            raw = fallback["raw"]
            lines = fallback["lines"]
            duration = fallback["duration"]
            source = fallback["source"]
    if not lines:
        LYRIC_FAIL[key] = now + 60
        return None
    if duration <= 0.0:
        m = LRC_LENGTH_RE.search(raw or "")
        if m:
            duration = int(m.group(1)) * 60 + int(m.group(2))
        else:
            duration = lines[-1][0] + 5.0
    entry = {"id": song_id, "lines": lines, "raw": raw, "duration": duration, "source": source}
    LYRIC_CACHE[key] = entry
    return entry


def current_lyric(title, artist, position, duration_hint=0.0):
    entry = get_lyrics(title, artist, duration_hint) if title else None
    if entry is None:
        return {"line": "暂无歌词", "next1": "", "next2": "", "duration": 0.0}
    lines = entry["lines"]
    times = [x[0] for x in lines]
    pos = max(0.0, position - float(CONFIG.get("lyrics_offset_sec", 0.0)))
    idx = bisect.bisect_right(times, pos) - 1
    if idx < 0:
        idx = 0
    cur = lines[idx][1] if lines else ""
    next1 = lines[idx + 1][1] if idx + 1 < len(lines) else ""
    next2 = lines[idx + 2][1] if idx + 2 < len(lines) else ""
    return {
        "line": cur,
        "next1": next1,
        "next2": next2,
        "duration": float(entry.get("duration", 0.0)),
    }


# ---------------------------------------------------------------------------
# 状态
# ---------------------------------------------------------------------------

def effective_lyrics(media):
    ov = CONTROL["lyrics_override"]
    if ov.get("enabled"):
        try:
            pos = float(ov.get("pos", 0.0) or 0.0)
        except Exception:
            pos = 0.0
        try:
            duration = float(ov.get("duration", 0.0) or 0.0)
        except Exception:
            duration = 0.0
        return {
            "playing": bool(ov.get("playing", True)),
            "title": str(ov.get("title", "")),
            "artist": str(ov.get("artist", "")),
            "line": str(ov.get("line", "")),
            "next1": str(ov.get("next1", "")),
            "next2": str(ov.get("next2", "")),
            "pos": pos,
            "duration": duration,
            "cover_key": cover_song_id(str(ov.get("title", "")), str(ov.get("artist", ""))),
            "source": "manual",
        }

    title = media.get("title", "")
    artist = media.get("artist", "")
    pos = float(media.get("position", 0.0))
    position_source = "timer"
    cover_key_override = ""
    if ELOG_WATCHER is not None and "cloudmusic" in str(media.get("source", "")).lower():
        elog = ELOG_WATCHER.get_state()
        if elog.get("available") and elog.get("track_id"):
            ep = elog.get("position_sec")
            if ep is not None:
                pos = float(ep)
                position_source = "elog"
            detail = song_detail(elog["track_id"])
            if detail:
                title = detail.get("name") or title
                artist = detail.get("artist") or artist
                if detail.get("duration", 0) > 0:
                    media = dict(media)
                    media["duration"] = float(detail["duration"]) / 1000.0
                cover_key_override = elog["track_id"]
            ed = float(elog.get("duration_ms", 0) or 0) / 1000.0
            if "cover_key_override" not in locals() or not cover_key_override:
                cover_key_override = elog["track_id"]
            if ed > 0:
                media = dict(media)
                media["duration"] = ed
    if title:
        lyric = current_lyric(title, artist, pos, float(media.get("duration", 0.0)))
        duration = float(media.get("duration", 0.0))
        if duration <= 0.0:
            duration = lyric["duration"]
        line = lyric["line"]
        next1 = lyric["next1"]
        next2 = lyric["next2"]
    else:
        duration = 0.0
        line, next1, next2 = "未检测到播放", "", ""
    return {
        "playing": bool(media.get("playing")),
        "title": title,
        "artist": artist,
        "line": line,
        "next1": next1,
        "next2": next2,
        "pos": pos,
        "duration": duration,
        "cover_key": cover_key_override if cover_key_override else cover_song_id(title, artist),
        "position_source": position_source,
        "source": media.get("source", ""),
    }


def device_link_is_wifi():
    with CONTROL_LOCK:
        enabled = bool(CONTROL.get("wifi_enabled", True))
    return enabled and (time.time() - LAST_WIFI_REQUEST < 5)


def build_state():
    now = local_now()
    with MEDIA_LOCK:
        media = dict(MEDIA)
    with CONTROL_LOCK:
        control = copy.deepcopy(CONTROL)
    schedule, next_in_min = build_schedule()
    lyrics = effective_lyrics(media)
    week = control.get("week")
    if week is None:
        week = CONFIG.get("teaching_week", 16)
    return {
        "time": now.strftime("%H:%M"),
        "date": now.strftime("%Y-%m-%d"),
        "weekday": WEEKDAY_CN[now.weekday()],
        "page": int(control.get("page", 0)),
        "page_rev": int(control.get("page_rev", 0)),
        "wallpaper_rev": int(control.get("wallpaper_rev", 0)),
        "cover_rev": int(control.get("cover_rev", 0)),
        "wifi_enabled": bool(control.get("wifi_enabled", True)),
        "link": "wifi" if device_link_is_wifi() else "usb",
        "remote_base": (
            str(CONFIG.get("ngrok_url", "")).strip().rstrip("/")
            if CONFIG.get("ngrok_enabled") and NGROK_STATE.get("ready") else ""
        ),
        "has_wallpaper": read_wallpaper_raw() is not None,
        "week": int(week) if week is not None else 0,
        "next_in_min": int(next_in_min or 0),
        "weather": effective_weather(),
        "schedule": schedule,
        "lyrics": lyrics,
        "server": {
            "time": now.isoformat(timespec="seconds"),
            "media_available": bool(media.get("available")),
            "media_error": MEDIA_ERROR,
            "media_reason": media.get("reason", ""),
        },
    }


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.route("/api/state")
def api_state():
    return jsonify(build_state())


@app.route("/api/preview.png")
def api_preview():
    if not PREVIEW_AVAILABLE:
        return jsonify({"ok": False, "error": "preview unavailable"}), 503
    state = build_state()
    page = request.args.get("page", type=int)
    if page not in (0, 1):
        page = int(state.get("page", 0))
    cover_key = (state.get("lyrics") or {}).get("cover_key", "") or ""
    cover = cover_raw(cover_key) if cover_key else None
    wallpaper = read_wallpaper_raw()
    try:
        img = render_preview(state, cover, page, wallpaper)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    buf = BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), mimetype="image/png")


@app.route("/api/wallpaper.raw", methods=["GET"])
def api_wallpaper_raw():
    data = read_wallpaper_raw()
    if not data:
        return Response(status=404)
    return Response(data, mimetype="application/octet-stream")


@app.route("/api/wallpaper", methods=["POST", "DELETE"])
def api_wallpaper():
    if request.method == "DELETE":
        for path in (WALLPAPER_PATH, WALLPAPER_SOURCE_PATH):
            try:
                os.remove(path)
            except OSError:
                pass
        with CONTROL_LOCK:
            CONTROL["wallpaper_rev"] = int(CONTROL.get("wallpaper_rev", 0)) + 1
            rev = CONTROL["wallpaper_rev"]
            save_control()
        return jsonify({"ok": True, "wallpaper_rev": rev, "has_wallpaper": False})
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"ok": False, "error": "no file"}), 400
    source = upload.read()
    raw = process_wallpaper(source)
    if not raw:
        return jsonify({"ok": False, "error": "图片无法处理"}), 400
    with open(WALLPAPER_SOURCE_PATH, "wb") as f:
        f.write(source)
    with open(WALLPAPER_PATH, "wb") as f:
        f.write(raw)
    with CONTROL_LOCK:
        CONTROL["wallpaper_rev"] = int(CONTROL.get("wallpaper_rev", 0)) + 1
        rev = CONTROL["wallpaper_rev"]
        save_control()
    return jsonify({"ok": True, "wallpaper_rev": rev, "has_wallpaper": True})


@app.route("/api/cover.raw")
def api_cover():
    key = request.args.get("key", "").strip()
    if not key:
        return jsonify({"ok": False, "error": "key required"}), 404
    data = cover_raw(key)
    if not data:
        return jsonify({"ok": False, "error": "cover unavailable"}), 404
    return Response(data, mimetype="application/octet-stream")


@app.route("/api/health")
def api_health():
    return jsonify({
        "ok": True,
        "winsdk": HAS_WINSDK,
        "time": time.time(),
        "media": MEDIA,
        "weather_cached": WEATHER_CACHE["data"] is not None,
        "control": CONTROL,
        "elog": ELOG_WATCHER.get_state() if ELOG_WATCHER is not None else None,
    })


@app.route("/api/control", methods=["GET", "POST"])
def api_control():
    if request.method == "GET":
        with CONTROL_LOCK:
            return jsonify(copy.deepcopy(CONTROL))

    patch = request.get_json(silent=True)
    if not isinstance(patch, dict):
        return jsonify({"ok": False, "error": "JSON body required"}), 400
    error = None
    with CONTROL_LOCK:
        try:
            if "page" in patch:
                page = int(patch["page"])
                if page not in (0, 1):
                    raise ValueError("page 只能是 0 或 1")
                CONTROL["page"] = page
                CONTROL["page_rev"] = int(CONTROL.get("page_rev", 0)) + 1
            if "week" in patch:
                week = int(patch["week"])
                if week < 0 or week > 60:
                    raise ValueError("week 不合理")
                CONTROL["week"] = week
            for key in ("weather_override", "lyrics_override", "schedule_override"):
                if key in patch:
                    val = patch[key]
                    if not isinstance(val, dict):
                        raise ValueError(f"{key} 必须是对象")
                    if key == "schedule_override" and "items" in val:
                        items = val["items"]
                        if not isinstance(items, list):
                            raise ValueError("schedule_override.items 必须是数组")
                        cleaned = []
                        for item in items:
                            if not isinstance(item, dict):
                                raise ValueError("schedule item 必须是对象")
                            start = str(item.get("start", "")).strip()
                            end = str(item.get("end", "")).strip()
                            if not start:
                                raise ValueError("schedule item 缺少 start")
                            cleaned.append({
                                "start": start,
                                "end": end,
                                "name": str(item.get("name", "")),
                                "room": str(item.get("room", "")),
                            })
                        val = dict(val)
                        val["items"] = cleaned
                    allowed = {
                        "weather_override": ("enabled", "temp", "text", "humidity", "code"),
                        "lyrics_override": ("enabled", "playing", "title", "artist", "line", "next1", "next2", "pos", "duration"),
                        "schedule_override": ("enabled", "items"),
                    }[key]
                    for k, v in val.items():
                        if k in allowed:
                            CONTROL[key][k] = v
            save_control()
        except Exception as exc:
            error = str(exc)
    if error:
        return jsonify({"ok": False, "error": error}), 400
    with CONTROL_LOCK:
        return jsonify({"ok": True, "control": copy.deepcopy(CONTROL)})


APPEARANCE_RANGES = {
    "brightness": (0.05, 1.5),
    "blur": (0.0, 6.0),
}


def _clamp_setting(field, value):
    low, high = APPEARANCE_RANGES[field]
    try:
        value = float(value)
    except Exception:
        return None
    return max(low, min(high, value))


@app.route("/api/tunnel", methods=["GET", "POST"])
def api_tunnel():
    global CONFIG
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        url = str(payload.get("url", CONFIG.get("ngrok_url", ""))).strip().rstrip("/")
        enabled = bool(payload.get("enabled", False))
        authtoken = str(payload.get("authtoken", "") or "").strip()
        if enabled and not url.startswith("https://"):
            return jsonify({"ok": False, "error": "ngrok 固定域名必须以 https:// 开头"}), 400
        if authtoken:
            exe = find_ngrok()
            if not exe:
                return jsonify({"ok": False, "error": "未找到 ngrok.exe，请先安装 ngrok"}), 400
            try:
                result = subprocess.run(
                    [exe, "config", "add-authtoken", authtoken],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=20,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception as exc:
                return jsonify({"ok": False, "error": "配置 ngrok authtoken 失败: %s" % exc}), 500
            if result.returncode != 0:
                return jsonify({"ok": False, "error": "ngrok authtoken 配置失败"}), 400
        CONFIG["ngrok_enabled"] = enabled
        CONFIG["ngrok_url"] = url
        save_config()
        if enabled:
            start_ngrok()
        else:
            stop_ngrok()
    with NGROK_LOCK:
        state = dict(NGROK_STATE)
    return jsonify({"ok": True, "enabled": bool(CONFIG.get("ngrok_enabled")), "url": CONFIG.get("ngrok_url", ""), **state})


@app.route("/api/autostart", methods=["GET", "POST"])
def api_autostart():
    path = autostart_path()
    if not path:
        return jsonify({"ok": False, "error": "APPDATA not available"}), 500
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", False))
        vbs_path = autostart_vbs_path()
        if enabled:
            exe, app = autostart_command()
            if not os.path.exists(app):
                return jsonify({"ok": False, "error": "pc_app.py not found"}), 500
            os.makedirs(os.path.dirname(path), exist_ok=True)
            made_lnk = False
            try:
                import win32com.client
                shell = win32com.client.Dispatch("WScript.Shell")
                shortcut = shell.CreateShortCut(path)
                shortcut.TargetPath = exe
                shortcut.Arguments = '"%s" --services-only' % app
                shortcut.WorkingDirectory = os.path.dirname(app)
                shortcut.WindowStyle = 7
                shortcut.Save()
                made_lnk = True
            except Exception:
                made_lnk = False
            if not made_lnk:
                safe_exe = exe.replace('"', '""')
                safe_app = app.replace('"', '""')
                content = (
                    'Set shell = CreateObject("WScript.Shell")\r\n'
                    'shell.Run """%s"" ""%s"" --services-only", 0, False\r\n'
                    % (safe_exe, safe_app)
                )
                with open(vbs_path, "w", encoding="ascii", errors="replace") as f:
                    f.write(content)
        else:
            for item in (path, vbs_path):
                try:
                    os.remove(item)
                except OSError:
                    pass
    return jsonify({"ok": True, "enabled": os.path.exists(path) or os.path.exists(vbs_path), "path": path})


@app.route("/api/appearance", methods=["GET", "POST"])
def api_appearance():
    if request.method == "GET":
        with CONTROL_LOCK:
            current = copy.deepcopy(CONTROL.get("appearance", {}))
        return jsonify({"ok": True, "appearance": current, "ranges": APPEARANCE_RANGES})

    payload = request.get_json(silent=True) or {}
    updates = {}
    # Accept {main:{brightness,blur}, ambiance:{...}} and the shorthand
    # {page:"main", brightness:..., blur:...}.
    for section in ("main", "ambiance"):
        item = payload.get(section)
        if isinstance(item, dict):
            updates.setdefault(section, {}).update(item)
    page = payload.get("page")
    if page in ("main", "ambiance"):
        updates.setdefault(page, {})
        for field in ("brightness", "blur"):
            if field in payload:
                updates[page][field] = payload[field]
    if not updates:
        return jsonify({"ok": False, "error": "nothing to update"}), 400

    changed = {}
    with CONTROL_LOCK:
        appearance = CONTROL.setdefault("appearance", {})
        for section, fields in updates.items():
            current = appearance.setdefault(section, {})
            changed_section = False
            for field in ("brightness", "blur"):
                if field not in fields:
                    continue
                value = _clamp_setting(field, fields[field])
                if value is None:
                    continue
                if abs(float(current.get(field, -1)) - value) > 1e-6:
                    current[field] = value
                    changed_section = True
            if changed_section:
                changed[section] = True
        save_control()

    if changed.get("main"):
        source = read_wallpaper_source()
        if source is None:
            source = wallpaper_source_from_raw()
        if source:
            raw = process_wallpaper(source, appearance_for("main"))
            if raw:
                with open(WALLPAPER_PATH, "wb") as f:
                    f.write(raw)
        with CONTROL_LOCK:
            CONTROL["wallpaper_rev"] = int(CONTROL.get("wallpaper_rev", 0)) + 1
            save_control()

    if changed.get("ambiance"):
        COVER_RAW_CACHE.clear()
        with CONTROL_LOCK:
            CONTROL["cover_rev"] = int(CONTROL.get("cover_rev", 0)) + 1
            save_control()

    with CONTROL_LOCK:
        current = copy.deepcopy(CONTROL.get("appearance", {}))
    return jsonify({"ok": True, "appearance": current, "changed": changed})


@app.route("/api/wifi/status", methods=["GET"])
def api_wifi_status():
    with WIFI_LOCK:
        result = {"ok": True, **WIFI_STATE}
        result["enabled"] = bool(CONTROL.get("wifi_enabled", True))
    if result.get("state") == "idle" and device_link_is_wifi():
        result["state"] = "connected"
        result["message"] = "WiFi 已连接（板子正在无线轮询）"
        result["ip"] = result.get("ip") or LAST_WIFI_IP
    return jsonify(result)


@app.route("/api/wifi/scan", methods=["POST"])
def api_wifi_scan():
    global DEVICE_COMMAND
    with WIFI_LOCK:
        WIFI_STATE.update({
            "state": "scanning",
            "message": "正在扫描 WiFi...",
            "networks": [],
        })
    with DEVICE_COMMAND_LOCK:
        DEVICE_COMMAND = {"cmd": "wifi_scan"}
    return jsonify({"ok": True})


@app.route("/api/wifi/off", methods=["POST"])
def api_wifi_off():
    global DEVICE_COMMAND
    with WIFI_LOCK:
        WIFI_STATE.update({
            "state": "idle",
            "message": "已断开 WiFi，使用 USB 连接",
            "ip": "",
            "ssid": "",
            "networks": WIFI_STATE.get("networks", []),
        })
    with CONTROL_LOCK:
        CONTROL["wifi_enabled"] = False
        save_control()
    with DEVICE_COMMAND_LOCK:
        DEVICE_COMMAND = {"cmd": "wifi_off"}
    return jsonify({"ok": True})


@app.route("/api/wifi/on", methods=["POST"])
def api_wifi_on():
    global DEVICE_COMMAND
    with CONTROL_LOCK:
        CONTROL["wifi_enabled"] = True
        save_control()
    with WIFI_LOCK:
        WIFI_STATE.update({
            "state": "connecting",
            "message": "正在开启 WiFi...",
            "networks": WIFI_STATE.get("networks", []),
        })
    with DEVICE_COMMAND_LOCK:
        DEVICE_COMMAND = {"cmd": "wifi_on", "token": REMOTE_TOKEN}
    return jsonify({"ok": True})


@app.route("/api/wifi/connect", methods=["POST"])
def api_wifi_connect():
    global DEVICE_COMMAND
    payload = request.get_json(silent=True) or {}
    ssid = str(payload.get("ssid", "")).strip()
    password = str(payload.get("password", ""))
    if not ssid:
        return jsonify({"ok": False, "error": "请选择 WiFi"}), 400
    requested_base = str(payload.get("api_base", "")).strip().rstrip("/")
    if requested_base:
        if not requested_base.startswith("https://"):
            return jsonify({"ok": False, "error": "远程地址必须使用 https://"}), 400
        api_base = requested_base
    else:
        api_base = "http://%s:%s" % (local_ip(), CONFIG["port"])
    with WIFI_LOCK:
        WIFI_STATE.update({
            "state": "connecting",
            "message": "正在连接 WiFi：%s..." % ssid,
            "ssid": ssid,
            "remote_base": requested_base,
            "networks": WIFI_STATE.get("networks", []),
        })
    with CONTROL_LOCK:
        CONTROL["wifi_enabled"] = True
        save_control()
    command = {
        "cmd": "wifi_connect",
        "ssid": ssid,
        "password": password,
        "api_base": api_base,
        "token": REMOTE_TOKEN,
    }
    with DEVICE_COMMAND_LOCK:
        DEVICE_COMMAND = command
    return jsonify({"ok": True, "api_base": api_base})


@app.route("/api/device-command", methods=["GET"])
def api_device_command():
    global DEVICE_COMMAND
    with DEVICE_COMMAND_LOCK:
        command = DEVICE_COMMAND
        DEVICE_COMMAND = None
    if not command:
        return Response(status=204)
    return jsonify(command)


@app.route("/api/wifi/event", methods=["POST"])
def api_wifi_event():
    payload = request.get_json(silent=True) or {}
    event = str(payload.get("event", ""))
    with WIFI_LOCK:
        if event == "scan_begin":
            WIFI_STATE.update({
                "state": "scanning",
                "message": "正在扫描 WiFi...",
                "networks": [],
            })
        elif event == "network":
            ssid = str(payload.get("ssid", "")).strip()
            if ssid:
                try:
                    rssi = int(payload.get("rssi", -100))
                except Exception:
                    rssi = -100
                networks = list(WIFI_STATE.get("networks", []))
                for item in networks:
                    if item.get("ssid") == ssid:
                        if rssi > int(item.get("rssi", -100)):
                            item["rssi"] = rssi
                            item["auth"] = int(payload.get("auth", 0) or 0)
                        break
                else:
                    networks.append({
                        "ssid": ssid,
                        "rssi": rssi,
                        "auth": int(payload.get("auth", 0) or 0),
                    })
                networks.sort(key=lambda x: x.get("rssi", -100), reverse=True)
                WIFI_STATE["networks"] = networks
                WIFI_STATE["state"] = "scanning"
                WIFI_STATE["message"] = "正在扫描 WiFi... 已发现 %d 个网络" % len(networks)
        elif event == "scan_end":
            networks = WIFI_STATE.get("networks", [])
            WIFI_STATE["state"] = "networks" if networks else "idle"
            WIFI_STATE["message"] = (
                "扫描完成，发现 %d 个 2.4GHz WiFi" % len(networks)
                if networks else "没有发现 2.4GHz WiFi"
            )
        elif event == "connecting":
            ssid = str(payload.get("ssid", ""))
            WIFI_STATE["state"] = "connecting"
            WIFI_STATE["message"] = "正在连接 WiFi：%s..." % ssid
            WIFI_STATE["ssid"] = ssid
        elif event == "connected":
            global LAST_WIFI_REQUEST
            with DEVICE_LINK_LOCK:
                LAST_WIFI_REQUEST = time.time()
            ip = str(payload.get("ip", ""))
            WIFI_STATE["state"] = "connected"
            WIFI_STATE["ip"] = ip
            WIFI_STATE["message"] = "WiFi 连接成功，IP：%s（板子已切换到无线模式）" % ip
        elif event == "failed":
            reason = str(payload.get("reason", "未知原因"))
            WIFI_STATE["state"] = "failed"
            WIFI_STATE["message"] = "WiFi 连接失败：%s" % reason
    return jsonify({"ok": True})


@app.route("/api/schedule", methods=["GET", "POST"])
def api_schedule():
    if request.method == "GET":
        return jsonify({"ok": True, "schedule": load_schedule(), "weekday": weekday_index() + 1})
    if not SCHEDULE_PARSER_AVAILABLE:
        return jsonify({"ok": False, "error": "课程表解析模块不可用"}), 503
    payload = request.get_json(silent=True) or {}
    data = payload.get("schedule", payload) if isinstance(payload, dict) else payload
    schedule, err = save_schedule_data(data)
    if err:
        return jsonify({"ok": False, "error": err}), 400
    count = sum(len(v) for v in schedule.values())
    return jsonify({"ok": True, "count": count, "schedule": schedule})


@app.route("/api/schedule/parse", methods=["POST"])
def api_schedule_parse():
    if not SCHEDULE_PARSER_AVAILABLE:
        return jsonify({"ok": False, "error": "课程表解析模块不可用"}), 503
    payload = request.get_json(silent=True) or {}
    text = payload.get("text", "") if isinstance(payload, dict) else ""
    if not str(text).strip():
        return jsonify({"ok": False, "error": "请粘贴或上传课程表文本"}), 400
    return jsonify({"ok": True, **parse_timetable_text(text)})


@app.route("/api/page", methods=["POST"])
def api_page():
    patch = request.get_json(silent=True) or {}
    try:
        page = int(patch.get("page", 0))
    except Exception:
        return jsonify({"ok": False, "error": "page 必须是 0 或 1"}), 400
    if page not in (0, 1):
        return jsonify({"ok": False, "error": "page 必须是 0 或 1"}), 400
    with CONTROL_LOCK:
        CONTROL["page"] = page
        CONTROL["page_rev"] = int(CONTROL.get("page_rev", 0)) + 1
        save_control()
        return jsonify({"ok": True, "page": page, "page_rev": CONTROL["page_rev"]})


@app.route("/api/device-page", methods=["POST"])
def api_device_page():
    """由固件在本地 BOOT 键切页后上报实际页面，只同步状态不重新下发。"""
    patch = request.get_json(silent=True) or {}
    try:
        page = int(patch.get("page", 0))
    except Exception:
        return jsonify({"ok": False}), 400
    if page not in (0, 1):
        return jsonify({"ok": False}), 400
    with CONTROL_LOCK:
        CONTROL["page"] = page
        save_control()
    return jsonify({"ok": True, "page": page})


# ---------------------------------------------------------------------------
# 电脑端控制页面
# ---------------------------------------------------------------------------

CONTROL_HTML_PATH = os.path.join(BASE_DIR, "control_page.html")
try:
    with open(CONTROL_HTML_PATH, "r", encoding="utf-8") as _f:
        CONTROL_HTML = _f.read()
except OSError:
    CONTROL_HTML = "<h1>控制台页面缺失</h1><p>请检查 server/control_page.html</p>"



@app.route("/")
def control_page():
    resp = Response(CONTROL_HTML, mimetype="text/html")
    resp.headers["Cache-Control"] = "no-store"
    return resp


def main():
    print("=" * 56)
    print("  云村小站 · PC 数据与控制服务")
    print("=" * 56)
    print("配置:", CONFIG)
    print("API: http://%s:%s/api/state" % (local_ip(), CONFIG["port"]))
    print("控制台: http://%s:%s/" % (local_ip(), CONFIG["port"]))
    print("本机测试: http://127.0.0.1:%s/" % CONFIG["port"])
    print("Windows 媒体会话:", "可用" if HAS_WINSDK else f"不可用 ({MEDIA_ERROR})")
    with CONTROL_LOCK:
        print("当前页面:", "歌词氛围页" if CONTROL["page"] else "数据页", "rev", CONTROL["page_rev"])
    if HAS_WINSDK:
        MediaWorker().start()
    threading.Thread(target=discovery_broadcaster, daemon=True).start()
    threading.Thread(target=ngrok_manager_loop, daemon=True).start()
    print("LAN discovery broadcast UDP", DISCOVERY_PORT)
    global ELOG_WATCHER
    if ELOG_AVAILABLE:
        ELOG_WATCHER = CloudMusicElog()
        ELOG_WATCHER.start()
        print("网易云日志进度: 已启用")
    else:
        print("网易云日志进度: 不可用")
    print("服务启动，按 Ctrl+C 停止。")
    app.run(host=CONFIG["host"], port=int(CONFIG["port"]), threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
