from PIL import Image, ImageDraw, ImageFont

S = 4
W, H = 160 * S, 128 * S
BG = (14, 23, 38)
PRIMARY = (242, 244, 248)
SECONDARY = (159, 176, 199)
ACCENT = (91, 155, 255)
HIGHLIGHT = (30, 51, 84)
LINE = (38, 50, 68)
TRACK = (51, 74, 99)

f14 = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 14 * S)
f10 = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 10 * S)
f14_mono = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 14 * S)

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

def text(x, y, s, font, fill=PRIMARY, anchor="la", shadow=False):
    if shadow:
        d.text((x * S + 1, y * S + 1), s, font=font, fill=(0, 0, 0), anchor=anchor)
    d.text((x * S, y * S), s, font=font, fill=fill, anchor=anchor)

# header
text(4, 0, "20:05", f14, PRIMARY)
text(4, 18, "周六 12/19", f10, SECONDARY)
text(58, 1, "第16周", f10, ACCENT)
# countdown pill
d.rounded_rectangle([56 * S, 16 * S, 116 * S, 32 * S], radius=4 * S, fill=HIGHLIGHT)
text(86, 17, "距下节 33分", f10, ACCENT, anchor="ma")
text(156, 2, "多云 18°C", f10, PRIMARY, anchor="ra")
# weather icon placeholder (sun/cloud)
d.ellipse([126 * S, 18 * S, 136 * S, 28 * S], fill=(242, 188, 66))
d.ellipse([119 * S, 22 * S, 139 * S, 31 * S], fill=(176, 190, 210))
d.rectangle([4 * S, 33 * S, 156 * S, 34 * S], fill=LINE)

# schedule title + song title
text(4, 34, "今日日程", f10, ACCENT)
text(115, 34, "晴天", f10, ACCENT)
text(115, 47, "周杰伦", f10, SECONDARY)

rows = [
    ("16:00 数据结构实验", "B202"),
    ("18:00 计算机网络", "A101"),
    ("20:00 社团例会", "C303"),
]
for i, (lesson, room) in enumerate(rows):
    y = 47 + i * 12
    if i == 0:
        d.rounded_rectangle([3 * S, (y - 2) * S, 111 * S, (y + 11) * S], radius=3 * S, fill=HIGHLIGHT)
    text(5, y, lesson, f10, ACCENT if i == 0 else PRIMARY)
    text(111, y, room, f10, ACCENT if i == 0 else SECONDARY, anchor="ra")

# progress
d.rounded_rectangle([5 * S, 86 * S, 84 * S, 89 * S], radius=1 * S, fill=TRACK)
d.rounded_rectangle([5 * S, 86 * S, 25 * S, 89 * S], radius=1 * S, fill=ACCENT)
text(156, 82, "00:20 / 04:32", f10, SECONDARY, anchor="ra")

# lyrics (only two lines)
text(4, 93, "随记忆一直晃到现在", f14, ACCENT)
text(4, 111, "Re So So Si Do Si Do", f10, PRIMARY)

# screen border
d.rounded_rectangle([0, 0, W - 1, H - 1], radius=6 * S, outline=(40, 55, 78), width=2 * S)
img.save(r"D:\DSH-Work\desk_radio\design\landscape_160x128_mockup_v5_dark.png")
print("saved", img.size)
