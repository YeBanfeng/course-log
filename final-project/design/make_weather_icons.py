from PIL import Image, ImageDraw
import struct

S = 4
W, H = 20, 14
BG = (14, 23, 38)
YELLOW = (242, 188, 66)
ORANGE = (245, 160, 45)
CLOUD = (176, 190, 210)
CLOUD_DARK = (135, 151, 174)
RAIN = (90, 155, 225)
SNOW = (225, 238, 252)
BOLT = (247, 201, 68)


def new_canvas():
    return Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))


def scale_point(x, y):
    return x * S, y * S


def save_icon(im, name):
    im = im.resize((W, H), Image.LANCZOS).convert("RGBA")
    px = im.load()
    data = bytearray()
    for y in range(H):
        for x in range(W):
            r, g, b, a = px[x, y]
            rgb565 = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
            data.extend(struct.pack("<H", rgb565))
            data.append(a)
    out = []
    out.append("const uint8_t %s_map[] = {" % name)
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        out.append("    " + ", ".join("0x%02x" % b for b in chunk) + ",")
    out.append("};")
    out.append("const lv_img_dsc_t %s = {" % name)
    out.append("    .header.cf = LV_IMG_CF_TRUE_COLOR_ALPHA,")
    out.append("    .header.always_zero = 0,")
    out.append("    .header.reserved = 0,")
    out.append("    .header.w = %d," % W)
    out.append("    .header.h = %d," % H)
    out.append("    .data_size = %d," % len(data))
    out.append("    .data = %s_map," % name)
    out.append("};")
    out.append("")
    return "\n".join(out)


def sun(d, cx, cy, r):
    d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=YELLOW)
    for i in range(8):
        import math
        a = i * math.pi / 4
        x1 = cx + math.cos(a) * (r + 1.2)
        y1 = cy + math.sin(a) * (r + 1.2)
        x2 = cx + math.cos(a) * (r + 3.2)
        y2 = cy + math.sin(a) * (r + 3.2)
        d.line([x1 * S, y1 * S, x2 * S, y2 * S], fill=ORANGE, width=2 * S)


def cloud(d, cx, cy, scale=1.0, color=CLOUD):
    # a few overlapping ellipses
    ellipses = [
        (-7, 0, 0, 7),
        (-2, -4, 9, 7),
        (3, -1, 13, 6),
        (-4, 3, 10, 9),
    ]
    for x1, y1, x2, y2 in ellipses:
        d.ellipse([
            (cx + x1 * scale) * S, (cy + y1 * scale) * S,
            (cx + x2 * scale) * S, (cy + y2 * scale) * S
        ], fill=color)


icons = {}
# sunny
im = new_canvas(); d = ImageDraw.Draw(im); sun(d, 12, 8, 4); icons["weather_sun"] = save_icon(im, "weather_sun")
# partly cloudy
im = new_canvas(); d = ImageDraw.Draw(im); sun(d, 8, 6, 3.5); cloud(d, 13, 10, 0.85); icons["weather_partly"] = save_icon(im, "weather_partly")
# cloudy
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 8, 1.0); icons["weather_cloud"] = save_icon(im, "weather_cloud")
# rain
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
for x in (7, 12, 17):
    d.line([x * S, 12 * S, (x - 1) * S, 15 * S], fill=RAIN, width=2 * S)
icons["weather_rain"] = save_icon(im, "weather_rain")
# snow
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
for x, y in ((7, 13), (12, 14), (17, 12)):
    d.ellipse([(x - 1) * S, (y - 1) * S, (x + 1) * S, (y + 1) * S], fill=SNOW)
icons["weather_snow"] = save_icon(im, "weather_snow")
# thunder
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
d.polygon([(12 * S, 9 * S), (9 * S, 14 * S), (12 * S, 14 * S), (10 * S, 15 * S), (16 * S, 12 * S), (13 * S, 12 * S), (15 * S, 8 * S)], fill=BOLT)
icons["weather_storm"] = save_icon(im, "weather_storm")

header = """// Generated weather icons for the Desk Radio UI.
// 20x14 RGB565 + alpha icons, transparent background.
#include <lvgl.h>

"""
open(r"D:\DSH-Work\desk_radio\firmware\desk_radio\weather_icons.c", "w", encoding="utf-8").write(header + "\n".join(icons.values()))
print("saved", len(icons), "icons")
