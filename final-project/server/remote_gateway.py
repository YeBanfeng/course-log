"""Token-protected public gateway for cross-network device control.

The main server stays on port 8787. Expose *this* service (default 8788)
through Cloudflare Tunnel / another HTTPS tunnel. It only forwards the
device read endpoints (state + images + page report) and requires the per-
install token that is delivered to the board over USB.

Run:
    python remote_gateway.py
"""

from __future__ import annotations

import json
import os

import requests
from flask import Flask, Response, jsonify, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


CONFIG = load_config()
TOKEN = str(CONFIG.get("remote_token") or "").strip()
GATEWAY_PORT = int(CONFIG.get("remote_gateway_port", 8788) or 8788)
UPSTREAM = "http://127.0.0.1:%d" % int(CONFIG.get("port", 8787) or 8787)
HTTP = requests.Session()
HTTP.trust_env = False
BOARD_HEADERS = {"X-Device-Link": "wifi"}

app = Flask(__name__)


def _authorized():
    supplied = request.headers.get("X-Device-Token", "")
    return bool(TOKEN) and supplied == TOKEN


@app.before_request
def _require_device_token():
    if request.path.startswith("/api/") and not _authorized():
        return jsonify({"ok": False, "error": "unauthorized"}), 401


@app.route("/api/state")
def api_state():
    try:
        r = HTTP.get(UPSTREAM + "/api/state", headers=BOARD_HEADERS, timeout=10)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502
    return Response(r.content, status=r.status_code, content_type=r.headers.get("Content-Type", "application/json"))


@app.route("/api/cover.raw")
def api_cover():
    key = request.args.get("key", "")
    try:
        r = HTTP.get(UPSTREAM + "/api/cover.raw", params={"key": key}, headers=BOARD_HEADERS, timeout=25)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502
    return Response(r.content, status=r.status_code, content_type=r.headers.get("Content-Type", "application/octet-stream"))


@app.route("/api/wallpaper.raw")
def api_wallpaper():
    try:
        r = HTTP.get(UPSTREAM + "/api/wallpaper.raw", headers=BOARD_HEADERS, timeout=15)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502
    return Response(r.content, status=r.status_code, content_type=r.headers.get("Content-Type", "application/octet-stream"))


@app.route("/api/device-page", methods=["POST"])
def api_device_page():
    payload = request.get_json(silent=True) or {}
    try:
        r = HTTP.post(UPSTREAM + "/api/device-page", json=payload, headers=BOARD_HEADERS, timeout=5)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502
    return Response(r.content, status=r.status_code, content_type=r.headers.get("Content-Type", "application/json"))


@app.route("/api/health")
def api_health():
    return jsonify({"ok": True, "gateway": True, "upstream": UPSTREAM})


if __name__ == "__main__":
    print("remote gateway listening on 127.0.0.1:%d -> %s" % (GATEWAY_PORT, UPSTREAM), flush=True)
    app.run(host="127.0.0.1", port=GATEWAY_PORT, threaded=True)
