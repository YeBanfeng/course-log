from PIL import Image, ImageDraw, ImageFont

S = 4
W, H = 160 * S, 128 * S
BG = (247, 241, 232)
DARK = (38, 38, 38)
MUTED = (116, 108, 98)
ACCENT = (47, 107, 216)
GREEN = (46, 158, 91)
YELLOW = (242, 188, 66)
CLOUD = (180, 194, 212)
LINE = (225, 217, 205)

font_path = r"C:\Windows\Fonts\simhei.ttf"
font_time = ImageFont.truetype(font_path, 14 * S)
font_week = ImageFont.truetype(font_path, 7 * S)
font_date = ImageFont.truetype(font_path, 7 * S)
font_small = ImageFont.truetype(font_path, 7 * S)
font_title = ImageFont.truetype(font_path, 8 * S)
font_schedule = ImageFont.truetype(font_path, 8 * S)
font_lyrics = ImageFont.truetype(font_path, 11 * S)

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

def text(x, y, s, font, fill=DARK, anchor="la"):
    d.text((x * S, y * S), s, font=font, fill=fill, anchor=anchor)

def right(x, y, s, font, fill=DARK):
    text(x, y, s, font, fill, anchor="ra")

def rect(box, fill, radius=0):
    x1, y1, x2, y2 = [v * S for v in box]
    if radius:
        d.rounded_rectangle([x1, y1, x2, y2], radius=radius * S, fill=fill)
    else:
        d.rectangle([x1, y1, x2, y2], fill=fill)

# header left
text(4, 3, "12:58", font_time, DARK)
text(4, 19, "周六 12/19", font_date, MUTED)

# center: teaching week above countdown
text(57, 3, "第16周", font_week, ACCENT)
rect((51, 13, 100, 25), (226, 235, 250), 4)
text(54, 14, "距下一节 62分", font_small, ACCENT)

# right: weather text and weather icon below it; small WiFi icon
right(156, 3, "多云 18°C", font_title, DARK)

# sun + cloud weather icon, below weather
cx, cy = 129 * S, 20 * S
d.ellipse([cx - 5 * S, cy - 6 * S, cx + 5 * S, cy + 4 * S], fill=YELLOW)
d.ellipse([cx - 5 * S, cy + 1 * S, cx + 2 * S, cy + 7 * S], fill=CLOUD)
d.ellipse([cx, cy - 1 * S, cx + 9 * S, cy + 7 * S], fill=CLOUD)
d.ellipse([cx - 1 * S, cy + 1 * S, cx + 6 * S, cy + 8 * S], fill=CLOUD)

# WiFi icon, small
wx, wy = 152 * S, 22 * S
for r in (8 * S, 5 * S, 2 * S):
    d.arc([wx - r, wy - r, wx + r, wy + r], 225, 315, fill=GREEN, width=2 * S)
d.ellipse([wx - S, wy - S, wx + S, wy + S], fill=GREEN)

# divider
rect((4, 30, 156, 30), LINE)

# left: schedule, wider
text(4, 33, "今日日程", font_title, ACCENT)
rect((3, 41, 101, 52), (224, 233, 250), 3)
text(5, 43, "14:00 计算机网络", font_schedule, ACCENT)
text(5, 54, "16:00 数据结构实验", font_schedule, DARK)
text(5, 65, "19:30 社团例会", font_schedule, DARK)

# right: title/artist stacked, small
text(105, 33, "晴天", font_title, ACCENT)
text(105, 44, "周杰伦", font_small, MUTED)

# progress bar row: bar is the separator; time is on the SAME row, far right
text(156, 72, "00:20 / 04:32", font_small, MUTED, anchor="ra")
rect((4, 75, 108, 78), (214, 210, 202), 1)
rect((4, 75, 28, 78), ACCENT, 1)

# lyrics: current line + next two lines
text(4, 84, "随记忆一直晃到现在", font_lyrics, ACCENT)
text(4, 97, "Re So So Si Do Si Do", font_lyrics, DARK)
text(4, 110, "La So Si Si Si La Si La So", font_lyrics, DARK)

# screen border
d.rounded_rectangle([0, 0, W - 1, H - 1], radius=6 * S, outline=(180, 170, 156), width=2 * S)

img.save(r"D:\DSH-Work\desk_radio\design\landscape_160x128_mockup_v4.png")
print("saved", img.size)
