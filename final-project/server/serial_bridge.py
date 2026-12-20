"""把电脑端 /api/state 的 JSON 通过 USB 串口推送给 ESP32-S3。

用途：当 ESP32 连不上 WiFi，或想用 USB 直接供电+通信时使用。
固件 config.h 设置 USE_SERIAL_LINK=1 后读取串口行 JSON。

运行：
    python serial_bridge.py --port COM12

依赖：
    pip install pyserial requests
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time

import requests
import serial

HTTP = requests.Session()
HTTP.trust_env = False  # localhost must never go through a system proxy


def send_frame(ser, header, data):
    """Send a header and a 10KB image frame without overrunning the UART RX buffer."""
    ser.write(header)
    ser.flush()
    time.sleep(0.06)
    for i in range(0, len(data), 2048):
        ser.write(data[i:i + 2048])
        ser.flush()
        time.sleep(0.012)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM12")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--url", default="http://127.0.0.1:8787/api/state")
    ap.add_argument("--interval", type=float, default=0.8)
    args = ap.parse_args()

    base = args.url.split("/api/state")[0]
    print("serial bridge:", args.port, args.baud, "->", args.url, flush=True)
    def open_serial():
        try:
            return serial.Serial(
                args.port,
                args.baud,
                timeout=0.15,
                write_timeout=5.0,
                dsrdtr=False,
                rtscts=False,
            )
        except Exception as exc:
            print("打开串口失败:", exc, file=sys.stderr)
            return None

    ser = open_serial()

    stop = threading.Event()
    flags = {"force_cover": True, "force_wallpaper": True}
    last_cover_key = None
    last_cover_rev = None
    last_wallpaper_rev = None

    def read_loop():
        buf = b""
        while not stop.is_set():
            if ser is None:
                time.sleep(0.2)
                continue
            try:
                data = ser.read(ser.in_waiting or 1)
            except Exception:
                time.sleep(0.2)
                continue
            if not data:
                continue
            buf += data
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                if line in ("COVER_RETRY", "COVER_FAIL"):
                    flags["force_cover"] = True
                    print("cover retry requested", flush=True)
                elif line in ("WALLPAPER_RETRY", "WALLPAPER_FAIL"):
                    flags["force_wallpaper"] = True
                    print("wallpaper retry requested", flush=True)
                if line.startswith("WIFI_"):
                    try:
                        if line == "WIFI_SCAN_BEGIN":
                            evt = {"event": "scan_begin"}
                        elif line == "WIFI_SCAN_END":
                            evt = {"event": "scan_end"}
                        elif line.startswith("WIFI_NET "):
                            parts = line[9:].split(" ", 2)
                            if len(parts) == 3:
                                evt = {
                                    "event": "network",
                                    "rssi": int(parts[0]),
                                    "auth": int(parts[1]),
                                    "ssid": parts[2],
                                }
                            else:
                                evt = None
                        elif line.startswith("WIFI_CONNECTING "):
                            evt = {"event": "connecting", "ssid": line[16:]}
                        elif line.startswith("WIFI_OK "):
                            evt = {"event": "connected", "ip": line[8:]}
                        elif line.startswith("WIFI_FAIL"):
                            evt = {"event": "failed", "reason": line[9:].strip() or "unknown"}
                        else:
                            evt = None
                        if evt is not None:
                            HTTP.post(base + "/api/wifi/event", json=evt, timeout=2)
                    except Exception as exc:
                        print("wifi event failed:", exc, flush=True)
                if line.startswith("PAGE:"):
                    try:
                        page = int(line[5:])
                        HTTP.post(
                            base + "/api/device-page",
                            json={"page": page},
                            timeout=2,
                        )
                        print("ESP32 page report:", page, flush=True)
                    except Exception as exc:
                        print("page report failed:", exc, flush=True)
                elif line.startswith("display page:") or "starting" in line or "JSON error" in line or line.startswith("LAN "):
                    print("ESP32:", line, flush=True)
                    if "starting" in line:
                        flags["force_cover"] = True
                        flags["force_wallpaper"] = True

    t = threading.Thread(target=read_loop, daemon=True)
    t.start()
    print("serial bridge running; Ctrl+C to stop", flush=True)

    try:
        while True:
            if ser is None or not ser.is_open:
                ser = open_serial()
                if ser is None:
                    time.sleep(1.0)
                    continue
                flags["force_cover"] = True
                flags["force_wallpaper"] = True
                print("serial bridge reconnected:", args.port, flush=True)
            try:
                r = HTTP.get(args.url, timeout=10)
                r.raise_for_status()
                state = r.json()
                payload = json.dumps(state, ensure_ascii=False, separators=(",", ":")) + "\n"
                ser.write(payload.encode("utf-8"))

                cover_key = (state.get("lyrics") or {}).get("cover_key", "") or ""
                cover_rev = state.get("cover_rev", 0)
                wifi_link = state.get("link") == "wifi"
                if wifi_link:
                    # The board fetches images over HTTP. Sending the same 10KB
                    # frames over USB as well can overflow the board RX buffer
                    # and corrupt the last image rows.
                    last_cover_key = None
                    last_cover_rev = None
                    last_wallpaper_rev = None
                if not wifi_link and (cover_key != last_cover_key or cover_rev != last_cover_rev or flags["force_cover"]):
                    if cover_key:
                        try:
                            cr = HTTP.get(
                                base + "/api/cover.raw",
                                params={"key": cover_key},
                                timeout=12,
                            )
                            if cr.status_code == 200 and len(cr.content) == 80 * 64 * 2:
                                header = ("COVER 80 64 %d %d\n" % (len(cr.content), sum(cr.content) & 0xFFFF)).encode("ascii")
                                send_frame(ser, header, cr.content)
                                print("sent cover %d bytes" % len(cr.content), flush=True)
                                last_cover_key = cover_key
                                last_cover_rev = cover_rev
                            else:
                                ser.write(b"COVER 0 0 0\n")
                                last_cover_key = ""
                                last_cover_rev = cover_rev
                                print("cover unavailable for", cover_key, flush=True)
                        except Exception as exc:
                            print("cover fetch failed:", exc, flush=True)
                    else:
                        ser.write(b"COVER 0 0 0\n")
                        last_cover_key = ""
                        last_cover_rev = cover_rev
                    flags["force_cover"] = False

                wallpaper_rev = state.get("wallpaper_rev")
                if not wifi_link and (wallpaper_rev != last_wallpaper_rev or flags["force_wallpaper"]):
                    try:
                        wr = HTTP.get(base + "/api/wallpaper.raw", timeout=12)
                        if wr.status_code == 200 and len(wr.content) == 80 * 64 * 2:
                            header = ("WALLPAPER 80 64 %d %d\n" % (len(wr.content), sum(wr.content) & 0xFFFF)).encode("ascii")
                            send_frame(ser, header, wr.content)
                            last_wallpaper_rev = wallpaper_rev
                            print("sent wallpaper %d bytes" % len(wr.content), flush=True)
                        else:
                            ser.write(b"WALLPAPER 0 0 0\n")
                            last_wallpaper_rev = wallpaper_rev
                            print("wallpaper unavailable", flush=True)
                    except Exception as exc:
                        print("wallpaper fetch failed:", exc, flush=True)
                    flags["force_wallpaper"] = False

                try:
                    command_response = HTTP.get(base + "/api/device-command", timeout=2)
                    if command_response.status_code == 200:
                        command = command_response.json()
                        command_line = json.dumps(command, ensure_ascii=False, separators=(",", ":")) + "\n"
                        ser.write(command_line.encode("utf-8"))
                        print("sent device command:", command.get("cmd", "?"), flush=True)
                except Exception:
                    pass

                print(
                    "sent %d bytes page=%s rev=%s lyrics=%s cover=%s"
                    % (
                        len(payload),
                        state.get("page"),
                        state.get("page_rev"),
                        state.get("lyrics", {}).get("title", ""),
                        cover_key,
                    ),
                    flush=True,
                )
            except requests.RequestException as exc:
                print("state fetch failed:", exc, flush=True)
                time.sleep(args.interval)
                continue
            except Exception as exc:
                print("send failed:", exc, flush=True)
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                time.sleep(1.0)
                continue
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        ser.close()
        print("serial bridge stopped", flush=True)


if __name__ == "__main__":
    main()
