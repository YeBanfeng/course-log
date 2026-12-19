from PIL import Image, ImageDraw, ImageFont

S = 4
W, H = 160 * S, 128 * S
BG = (247, 241, 232)
DARK = (38, 38, 38)
MUTED = (116, 108, 98)
ACCENT = (47, 107, 216)
GREEN = (46, 158, 91)
LINE = (225, 217, 205)

font_path = r"C:\Windows\Fonts\simhei.ttf"
font_time = ImageFont.truetype(font_path, 14 * S)
font_date = ImageFont.truetype(font_path, 7 * S)
font_small = ImageFont.truetype(font_path, 7 * S)
font_title = ImageFont.truetype(font_path, 8 * S)
font_schedule = ImageFont.truetype(font_path, 8 * S)
font_lyrics = ImageFont.truetype(font_path, 12 * S)

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

def text(x, y, s, font, fill=DARK, anchor="la"):
    d.text((x * S, y * S), s, font=font, fill=fill, anchor=anchor)

def right(x, y, s, font, fill=DARK):
    text(x, y, s, font, fill, anchor="ra")

# header
text(4, 1, "12:58", font_time, DARK)
text(4, 16, "周六 12/19", font_date, MUTED)

# center hint: countdown to next class
d.rounded_rectangle([52 * S, 4 * S, 111 * S, 16 * S], radius=4 * S, fill=(226, 235, 250))
text(56, 5, "距下一节 62分", font_small, ACCENT)

# right: weather + link status
right(156, 2, "多云 18°C", font_title, DARK)
right(156, 13, "USB 已连接", font_small, GREEN)

# divider
d.rectangle([4 * S, 28 * S, 156 * S, 28 * S + S - 1], fill=LINE)

# left: schedule (wider)
text(4, 31, "今日日程", font_title, ACCENT)
d.rounded_rectangle([3 * S, 39 * S, 101 * S, 50 * S], radius=3 * S, fill=(224, 233, 250))
text(5, 41, "14:00 计算机网络", font_schedule, ACCENT)
text(5, 52, "16:00 数据结构实验", font_schedule, DARK)
text(5, 63, "19:30 社团例会", font_schedule, DARK)

# right: song title / artist, smaller
text(105, 31, "晴天", font_title, ACCENT)
text(105, 42, "周杰伦", font_small, MUTED)

# progress bar doubles as separator between top content and lyrics
text(156, 67, "00:20 / 04:32", font_small, MUTED, anchor="ra")
d.rounded_rectangle([4 * S, 74 * S, 126 * S, 77 * S], radius=1 * S, fill=(214, 210, 202))
d.rounded_rectangle([4 * S, 74 * S, 26 * S, 77 * S], radius=1 * S, fill=ACCENT)

# lyrics
text(4, 82, "童年的荡秋千", font_lyrics, DARK)
text(4, 94, "随记忆一直晃到现在", font_lyrics, ACCENT)
text(4, 106, "Re So So Si Do Si Do", font_lyrics, DARK)

# screen border
d.rounded_rectangle([0, 0, W - 1, H - 1], radius=6 * S, outline=(180, 170, 156), width=2 * S)

img.save(r"D:\DSH-Work\desk_radio\design\landscape_160x128_mockup_v2.png")
print("saved", img.size)
