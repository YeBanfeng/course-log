from PIL import Image, ImageDraw, ImageFont

S = 4
W, H = 160 * S, 128 * S

font_path = r"C:\Windows\Fonts\simhei.ttf"
font_title = ImageFont.truetype(font_path, 9 * S)
font_small = ImageFont.truetype(font_path, 7 * S)
font_time = ImageFont.truetype(font_path, 8 * S)
font_current = ImageFont.truetype(font_path, 16 * S)
font_next = ImageFont.truetype(font_path, 11 * S)

# dark, weather-like background
img = Image.new("RGB", (W, H))
px = img.load()
for y in range(H):
    t = y / max(1, H - 1)
    r = int(9 + (30 - 9) * t)
    g = int(22 + (63 - 22) * t)
    b = int(48 + (95 - 48) * t)
    for x in range(W):
        px[x, y] = (r, g, b)

overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
od = ImageDraw.Draw(overlay)

# large soft sun / moon glow
cx, cy = 131 * S, 31 * S
for radius, alpha in ((34 * S, 12), (25 * S, 18), (17 * S, 30)):
    od.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 213, 130, alpha))

# soft clouds
for (x, y, w, h) in [
    (106, 43, 34, 13),
    (127, 36, 26, 12),
    (141, 52, 22, 10),
    (12, 63, 32, 10),
    (112, 62, 42, 12),
]:
    od.ellipse([x * S, y * S, (x + w) * S, (y + h) * S], fill=(185, 210, 245, 24))

# a few faint stars
for (x, y) in [(22, 16), (44, 30), (73, 13), (89, 24), (148, 20), (18, 45)]:
    od.ellipse([x * S - 1 * S, y * S - 1 * S, x * S + 1 * S, y * S + 1 * S], fill=(255, 255, 255, 80))

img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
d = ImageDraw.Draw(img)

def text(x, y, s, font, fill=(255, 255, 255), anchor="la", shadow=True):
    if shadow:
        d.text((x * S + 2, y * S + 2), s, font=font, fill=(0, 0, 0), anchor=anchor)
    d.text((x * S, y * S), s, font=font, fill=fill, anchor=anchor)

# top: song title / artist + clock
text(6, 4, "晴天", font_title, (255, 255, 255))
text(6, 16, "周杰伦", font_small, (184, 203, 230))
text(154, 4, "12:58", font_time, (220, 232, 250), anchor="ra")

# current lyric + next two lines
text(80, 47, "随记忆一直晃到现在", font_current, (168, 212, 255), anchor="mm")
text(80, 77, "Re So So Si Do Si Do", font_next, (220, 232, 248), anchor="mm")
text(80, 94, "La So Si Si Si La Si La So", font_next, (188, 205, 230), anchor="mm")

# progress bar row, time on the far right
text(154, 110, "00:20 / 04:32", font_small, (188, 205, 230), anchor="ra")
d.rounded_rectangle([6 * S, 113 * S, 104 * S, 116 * S], radius=1 * S, fill=(90, 110, 140))
d.rounded_rectangle([6 * S, 113 * S, 30 * S, 116 * S], radius=1 * S, fill=(120, 180, 255))

# screen border
d.rounded_rectangle([0, 0, W - 1, H - 1], radius=6 * S, outline=(80, 100, 130), width=2 * S)

img.save(r"D:\DSH-Work\desk_radio\design\landscape_lyrics_ambient_160x128.png")
print("saved", img.size)
