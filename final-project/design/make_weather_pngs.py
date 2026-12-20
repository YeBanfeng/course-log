from PIL import Image, ImageDraw
import os
import math

S = 4
W, H = 20, 14
YELLOW = (242, 188, 66)
ORANGE = (245, 160, 45)
CLOUD = (176, 190, 210)
RAIN = (90, 155, 225)
SNOW = (225, 238, 252)
BOLT = (247, 201, 68)


def new_canvas():
    return Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))


def sun(d, cx, cy, r):
    d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=YELLOW)
    for i in range(8):
        a = i * math.pi / 4
        x1 = cx + math.cos(a) * (r + 1.2)
        y1 = cy + math.sin(a) * (r + 1.2)
        x2 = cx + math.cos(a) * (r + 3.2)
        y2 = cy + math.sin(a) * (r + 3.2)
        d.line([x1 * S, y1 * S, x2 * S, y2 * S], fill=ORANGE, width=2 * S)


def cloud(d, cx, cy, scale=1.0, color=CLOUD):
    for x1, y1, x2, y2 in ((-7, 0, 0, 7), (-2, -4, 9, 7), (3, -1, 13, 6), (-4, 3, 10, 9)):
        d.ellipse([(cx + x1 * scale) * S, (cy + y1 * scale) * S,
                   (cx + x2 * scale) * S, (cy + y2 * scale) * S], fill=color)


out = r"D:\DSH-Work\desk_radio\server\assets"
os.makedirs(out, exist_ok=True)

icons = {}
im = new_canvas(); d = ImageDraw.Draw(im); sun(d, 12, 8, 4); icons["weather_sun"] = im
im = new_canvas(); d = ImageDraw.Draw(im); sun(d, 8, 6, 3.5); cloud(d, 13, 10, 0.85); icons["weather_partly"] = im
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 8, 1.0); icons["weather_cloud"] = im
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
for x in (7, 12, 17):
    d.line([x * S, 12 * S, (x - 1) * S, 15 * S], fill=RAIN, width=2 * S)
icons["weather_rain"] = im
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
for x, y in ((7, 13), (12, 14), (17, 12)):
    d.ellipse([(x - 1) * S, (y - 1) * S, (x + 1) * S, (y + 1) * S], fill=SNOW)
icons["weather_snow"] = im
im = new_canvas(); d = ImageDraw.Draw(im); cloud(d, 12, 7, 0.95)
d.polygon([(12 * S, 9 * S), (9 * S, 14 * S), (12 * S, 14 * S), (10 * S, 15 * S), (16 * S, 12 * S), (13 * S, 12 * S), (15 * S, 8 * S)], fill=BOLT)
icons["weather_storm"] = im

for name, im in icons.items():
    im.resize((W, H), Image.LANCZOS).convert("RGBA").save(os.path.join(out, name + ".png"))
print("saved", len(icons))
