"""Render a 160x128 preview of the current ESP32 screen state.

This is a PC-side projection/preview rendered from the same data that is sent
to the firmware. It is intentionally close to the firmware layout and uses the
same palette/font sizes, so the user can see the current screen while the
board is enclosed in an enclosure.
"""

from __future__ import annotations

import io
import os
from datetime import datetime
import time

from PIL import Image, ImageDraw, ImageFont

S = 4
W, H = 160 * S, 128 * S

BG = (14, 23, 38)
PRIMARY = (242, 244, 248)
SECONDARY = (159, 176, 199)
ACCENT = (91, 155, 255)
GREEN = (34, 197, 94)
GREEN_TEXT = (8, 20, 38)
WARN_YELLOW = (255, 209, 102)
DANGER_RED = (255, 107, 107)
HIGHLIGHT = (36, 74, 122)
LINE = (38, 50, 68)
TRACK = (51, 74, 99)

FONT_CJK = r"C:\Windows\Fonts\simhei.ttf"
FONT_UI = r"C:\Windows\Fonts\segoeui.ttf"
ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _font(size, ui=False):
    path = FONT_UI if ui else FONT_CJK
    try:
        return ImageFont.truetype(path, size * S)
    except Exception:
        try:
            return ImageFont.truetype(FONT_CJK, size * S)
        except Exception:
            return ImageFont.load_default()


F8 = _font(8)
F10 = _font(10)
F12 = _font(12)
F14 = _font(14)
F16 = _font(16)
F16_UI = _font(16, True)


def _xy(x, y):
    return x * S, y * S


def _text(d, x, y, text, font, fill=PRIMARY, anchor="la"):
    if text is None:
        text = ""
    d.text(_xy(x, y), str(text), font=font, fill=fill, anchor=anchor)


def _scroll_text(img, d, box, text, font, fill, origin, anchor, phase):
    """Draw a label like the firmware: align when it fits, marquee when it does not."""
    text = str(text or "")
    x, y, w, h = box
    if font.getlength(text) <= w * S:
        _text(d, origin[0], origin[1], text, font, fill, anchor)
        return
    temp = Image.new("RGBA", (max(1, int(w * S)), max(1, int(h * S))), (0, 0, 0, 0))
    td = ImageDraw.Draw(temp)
    gap = font.getlength(" ") * 3
    total = font.getlength(text) + gap
    offset = (phase * 43.0 * S) % total if total > 0 else 0
    ty = (origin[1] - y) * S
    td.text((-offset, ty), text, font=font, fill=fill, anchor="la")
    img.paste(temp, (int(x * S), int(y * S)), temp)


def _clip(text, font, max_width):
    text = str(text or "")
    if font.getlength(text) <= max_width * S:
        return text
    ell = "…"
    while text and font.getlength(text + ell) > max_width * S:
        text = text[:-1]
    return text + ell


def _rect(d, x, y, w, h, fill, radius=0, outline=None, width=0):
    box = [x * S, y * S, (x + w) * S, (y + h) * S]
    if radius:
        d.rounded_rectangle(box, radius=radius * S, fill=fill, outline=outline, width=width * S)
    else:
        d.rectangle(box, fill=fill, outline=outline, width=width * S)


_IMAGE_CACHE = {}


def _bitmap_asset(name):
    if name not in _IMAGE_CACHE:
        _IMAGE_CACHE[name] = Image.open(os.path.join(ASSET_DIR, name)).convert("RGBA")
    return _IMAGE_CACHE[name]


def _weather_asset_name(code):
    if code == 0:
        return "weather_sun.png"
    if code in (1, 2):
        return "weather_partly.png"
    if code in (3, 45, 48):
        return "weather_cloud.png"
    if (51 <= code <= 67) or (80 <= code <= 82):
        return "weather_rain.png"
    if (71 <= code <= 77) or (85 <= code <= 86):
        return "weather_snow.png"
    if code >= 95:
        return "weather_storm.png"
    return "weather_cloud.png"


def _weather_icon(img, code, x, y):
    """Use the exact 20x14 transparent icons shown on the board."""
    icon = _bitmap_asset(_weather_asset_name(code)).resize((20 * S, 14 * S), Image.NEAREST)
    img.paste(icon, (x * S, y * S), icon)


def _link_icon(d, link, x, y):
    """Draw the same Font Awesome WiFi/USB glyphs as LV_SYMBOL_WIFI/USB."""
    glyph = "\uf1eb" if link == "wifi" else "\uf287"
    color = (46, 158, 91) if link == "wifi" else (47, 107, 216)
    try:
        font_name = "fa-solid-900.ttf" if link == "wifi" else "fa-brands-400.ttf"
        font = ImageFont.truetype(os.path.join(ASSET_DIR, font_name), 10 * S)
        d.text((x * S, y * S), glyph, font=font, fill=color, anchor="la")
    except Exception:
        _text(d, x, y, "WiFi" if link == "wifi" else "USB", F8, color, "la")


def _legacy_weather_icon(d, code, x, y):
    """Draw a small simple weather pictogram on the data-page header."""
    # sun behind cloud for partly cloudy
    if code == 0:
        d.ellipse([(x + 6) * S, (y + 1) * S, (x + 16) * S, (y + 11) * S], fill=(242, 188, 66))
        return
    if code in (1, 2):
        d.ellipse([(x + 4) * S, (y + 1) * S, (x + 12) * S, (y + 9) * S], fill=(242, 188, 66))
        d.ellipse([(x + 2) * S, (y + 5) * S, (x + 18) * S, (y + 13) * S], fill=(176, 190, 210))
        return
    if (51 <= code <= 67) or (80 <= code <= 82) or code >= 95:
        d.ellipse([(x + 2) * S, (y + 2) * S, (x + 18) * S, (y + 10) * S], fill=(176, 190, 210))
        for i in range(3):
            d.line([(x + 5 + i * 4) * S, (y + 11) * S, (x + 4 + i * 4) * S, (y + 14) * S],
                   fill=(90, 155, 225), width=2 * S)
        return
    if (71 <= code <= 77) or (85 <= code <= 86):
        d.ellipse([(x + 2) * S, (y + 2) * S, (x + 18) * S, (y + 10) * S], fill=(176, 190, 210))
        for i in range(3):
            d.ellipse([(x + 3 + i * 4) * S, (y + 11) * S, (x + 6 + i * 4) * S, (y + 14) * S], fill=(225, 238, 252))
        return
    # cloudy / unknown
    d.ellipse([(x + 2) * S, (y + 3) * S, (x + 15) * S, (y + 11) * S], fill=(176, 190, 210))
    d.ellipse([(x + 7) * S, (y) * S, (x + 20) * S, (y + 10) * S], fill=(176, 190, 210))


def _gradient(w=W, h=H, top=(11, 27, 58), bottom=(30, 63, 98)):
    img = Image.new("RGB", (w, h), top)
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        for x in range(w):
            px[x, y] = (r, g, b)
    return img


def _fallback_ambiance_bg():
    img = _gradient()
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    cx, cy = 131 * S, 31 * S
    for radius, alpha in ((34 * S, 12), (25 * S, 18), (17 * S, 30)):
        od.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 213, 130, alpha))
    for x, y, w, h in ((106, 43, 34, 13), (127, 36, 26, 12), (141, 52, 22, 10), (12, 63, 32, 10), (112, 62, 42, 12)):
        od.ellipse([x * S, y * S, (x + w) * S, (y + h) * S], fill=(185, 210, 245, 24))
    for x, y in ((22, 16), (44, 30), (73, 13), (89, 24), (148, 20), (18, 45)):
        od.ellipse([x * S - S, y * S - S, x * S + S, y * S + S], fill=(255, 255, 255, 80))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _decode_rgb565(data, w=80, h=64):
    pixels = []
    for i in range(0, min(len(data), w * h * 2), 2):
        v = data[i] | (data[i + 1] << 8)
        pixels.append((((v >> 11) & 31) << 3, ((v >> 5) & 63) << 2, (v & 31) << 3))
    if len(pixels) != w * h:
        return None
    img = Image.new("RGB", (w, h))
    img.putdata(pixels)
    return img


def _data_weather_bg(code):
    bottom = (22, 43, 66)
    if code == 0:
        bottom = (28, 58, 80)
    elif code in (1, 2):
        bottom = (24, 48, 71)
    elif (51 <= code <= 67) or (80 <= code <= 82):
        bottom = (15, 34, 51)
    elif (71 <= code <= 77) or (85 <= code <= 86):
        bottom = (26, 48, 69)
    elif code >= 95:
        bottom = (11, 20, 34)
    img = _gradient(W, H, (14, 23, 38), bottom).convert("RGBA")
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    sun = code in (0, 1, 2)
    clouds = code not in (0,)
    if sun:
        cx, cy = 138 * S, 62 * S
        for radius, alpha in ((34 * S, 10), (25 * S, 15), (17 * S, 25)):
            od.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 213, 130, alpha))
    if clouds:
        for x, y, w, h in ((78, 57, 62, 18), (8, 73, 60, 18), (108, 79, 46, 16)):
            od.ellipse([x * S, y * S, (x + w) * S, (y + h) * S], fill=(185, 210, 245, 14))
    return Image.alpha_composite(img, ov).convert("RGB")


def render_preview(state, cover_bytes=None, page=None, wallpaper_bytes=None):
    page = int(state.get("page", 0) if page is None else page)
    phase = time.time()
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    if page == 1:
        cover_loaded = False
        if cover_bytes:
            try:
                # decode 80x64 RGB565
                pixels = []
                for i in range(0, min(len(cover_bytes), 80 * 64 * 2), 2):
                    v = cover_bytes[i] | (cover_bytes[i + 1] << 8)
                    pixels.append((((v >> 11) & 31) << 3, ((v >> 5) & 63) << 2, (v & 31) << 3))
                if len(pixels) == 80 * 64:
                    cover = Image.new("RGB", (80, 64))
                    cover.putdata(pixels)
                    img = cover.resize((W, H), Image.LANCZOS).convert("RGB")
                    d = ImageDraw.Draw(img)
                    cover_loaded = True
            except Exception:
                pass
        if not cover_loaded:
            img = _fallback_ambiance_bg()
            d = ImageDraw.Draw(img)
        title = state.get("lyrics", {}).get("title") or "未连接"
        artist = state.get("lyrics", {}).get("artist") or ""
        line = state.get("lyrics", {}).get("line") or "暂无歌词"
        next1 = state.get("lyrics", {}).get("next1") or ""
        next2 = state.get("lyrics", {}).get("next2") or ""
        _scroll_text(img, d, (6, 2, 110, 16), title, F14, (255, 255, 255), (6, 2), "la", phase)
        _scroll_text(img, d, (6, 18, 110, 15), artist, F12, (184, 203, 230), (6, 19), "la", phase)
        _text(d, 154, 2, state.get("time", "--:--"), F10, (220, 232, 250), "ra")
        _scroll_text(img, d, (4, 38, 152, 20), line, F16, (168, 212, 255), (80, 40), "ma", phase)
        _scroll_text(img, d, (4, 68, 152, 13), next1, F10, (220, 232, 248), (80, 72), "ma", phase)
        _scroll_text(img, d, (4, 82, 152, 13), next2, F10, (188, 205, 230), (80, 87), "ma", phase)
        _rect(d, 6, 104, 148, 2, TRACK, 1)
        val = progress_value(state)
        _rect(d, 6, 104, max(0, int(148 * val)), 2, ACCENT, 1)
        lyrics_state = state.get("lyrics", {}) or {}
        try:
            pcur = max(0, int(float(lyrics_state.get("pos", 0) or 0) + 0.5))
            ptot = int(float(lyrics_state.get("duration", 0) or 0) + 0.5)
        except Exception:
            pcur, ptot = 0, 0
        if ptot > 0:
            time_text = "%d:%02d / %d:%02d" % (pcur // 60, pcur % 60, ptot // 60, ptot % 60)
        else:
            time_text = "%d:%02d / --:--" % (pcur // 60, pcur % 60)
        _text(d, 154, 112, _clip(time_text, F10, 58), F10, (159, 176, 199), "ra")
        _rect(d, 0, 0, 160, 128, None, 0, outline=(70, 96, 132), width=1)
        return img

    # data page
    weather = state.get("weather", {}) or {}
    try:
        wcode = int(weather.get("code", -1))
    except Exception:
        wcode = -1
    bg_img = None
    if wallpaper_bytes:
        bg_img = _decode_rgb565(wallpaper_bytes)
    if bg_img is not None:
        img = bg_img.resize((W, H), Image.LANCZOS).convert("RGB")
    else:
        img = _data_weather_bg(wcode)
    d = ImageDraw.Draw(img)
    _text(d, 4, 0, state.get("time", "--:--"), F16_UI, PRIMARY)
    date_text = state.get("date", "")
    short = date_text
    if len(date_text) >= 10:
        short = date_text[5:7] + "/" + date_text[8:10]
    _scroll_text(img, d, (4, 20, 60, 15), (state.get("weekday", "") + " " + short).strip(), F12, SECONDARY, (4, 20), "la", phase)
    _scroll_text(img, d, (56, 2, 40, 15), "第%d周" % int(state.get("week", 0)), F12, ACCENT, (76, 2), "ma", phase)

    next_min = int(state.get("next_in_min", 0) or 0)
    sched = state.get("schedule", []) or []
    has_now = any(c.get("phase") == "now" for c in sched)
    if has_now:
        countdown = "正在上课"
        countdown_color = DANGER_RED
    elif next_min > 0:
        countdown = "下节 %d分" % next_min
        countdown_color = WARN_YELLOW if next_min <= 30 else PRIMARY
    else:
        countdown = "今日无课"
        countdown_color = SECONDARY
    _scroll_text(img, d, (67, 20, 56, 14), countdown, F12, countdown_color, (95, 20), "ma", phase)

    _scroll_text(img, d, (98, 3, 60, 15), "%s %s°C" % (weather.get("text", "天气"), weather.get("temp", 0)), F12, PRIMARY, (158, 3), "ra", phase)
    _weather_icon(img, wcode, 126, 20)
    # connection icon mirrors the board icon: WiFi when the UI is on the
    # wireless link, USB when the serial bridge is carrying the data.
    _link_icon(d, "wifi" if state.get("link") == "wifi" else "usb", 148, 20)

    _text(d, 4, 37, "今日日程", F12, ACCENT)
    song = state.get("lyrics", {}).get("title") or "未连接"
    artist = state.get("lyrics", {}).get("artist") or ""
    if artist:
        song += " / " + artist
    _scroll_text(img, d, (64, 37, 94, 16), song, F12, PRIMARY, (156, 37), "ra", phase)

    for i, c in enumerate(sched[:2]):
        y = 55 + i * 17
        text = "%s %s" % (c.get("start", ""), c.get("name", ""))
        room = c.get("room", "") or ""
        if room:
            text += " " + room
        if c.get("phase") == "now":
            row_color = DANGER_RED
        elif c.get("highlight") and 0 < next_min <= 30:
            row_color = WARN_YELLOW
        else:
            row_color = PRIMARY
        _scroll_text(img, d, (4, y, 152, 15), text, F12, row_color, (4, y), "la", phase)
    if not sched:
        _text(d, 4, 55, "今日无课", F12, SECONDARY)

    # progress bar is the separator; no playback time
    _rect(d, 4, 90, 152, 2, TRACK, 1)
    val = progress_value(state)
    _rect(d, 4, 90, max(0, int(152 * val)), 2, ACCENT, 1)

    _scroll_text(img, d, (4, 96, 152, 16), state.get("lyrics", {}).get("line") or "暂无歌词", F14, ACCENT, (4, 96), "la", phase)
    _scroll_text(img, d, (4, 112, 152, 13), state.get("lyrics", {}).get("next1") or "", F10, PRIMARY, (4, 113), "la", phase)
    _rect(d, 0, 0, 160, 128, None, 0, outline=(70, 96, 132), width=1)
    return img


def progress_value(state):
    lyrics = state.get("lyrics", {}) or {}
    try:
        pos = float(lyrics.get("pos", 0) or 0)
        dur = float(lyrics.get("duration", 0) or 0)
    except Exception:
        return 0
    if dur <= 0:
        return 0
    return max(0.0, min(1.0, pos / dur))
