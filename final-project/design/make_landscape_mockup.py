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
font_time = ImageFont.truetype(font_path, 16 * S)
font_date = ImageFont.truetype(font_path, 8 * S)
font_small = ImageFont.truetype(font_path, 8 * S)
font_title = ImageFont.truetype(font_path, 9 * S)
font_schedule = ImageFont.truetype(font_path, 8 * S)
font_lyrics = ImageFont.truetype(font_path, 12 * S)
font_footer = ImageFont.truetype(font_path, 8 * S)

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

def text(x, y, s, font, fill=DARK, anchor="la"):
    d.text((x * S, y * S), s, font=font, fill=fill, anchor=anchor)

def right(x, y, s, font, fill=DARK):
    text(x, y, s, font, fill, anchor="ra")

# header
text(4, -1, "12:58", font_time, DARK)
text(4, 18, "周六 12/19", font_date, MUTED)
right(157, 1, "多云 18°C", font_title, DARK)
right(157, 14, "USB 已连接", font_small, GREEN)

# top divider
d.rectangle([3 * S, 30 * S, 157 * S, 30 * S + S - 1], fill=LINE)

# left: schedule
text(4, 32, "今日日程", font_title, ACCENT)
text(4, 44, "14:00 计算机网络", font_schedule, DARK)
text(4, 55, "16:00 数据结构实验", font_schedule, DARK)
text(4, 66, "19:30 社团例会", font_schedule, DARK)

# subtle column divider
d.rectangle([80 * S, 34 * S, 80 * S + S - 1, 74 * S], fill=LINE)

# right: song + progress
text(84, 32, "晴天 · 周杰伦", font_title, ACCENT)
text(84, 44, "00:20 / 04:32", font_small, MUTED)
d.rounded_rectangle([84 * S, 56 * S, 154 * S, 59 * S], radius=1 * S, fill=(214, 210, 202))
d.rounded_rectangle([84 * S, 56 * S, 106 * S, 59 * S], radius=1 * S, fill=ACCENT)

# lyrics
d.rectangle([3 * S, 76 * S, 157 * S, 76 * S + S - 1], fill=LINE)
text(4, 78, "童年的荡秋千", font_lyrics, DARK)
text(4, 90, "随记忆一直晃到现在", font_lyrics, ACCENT)
text(4, 102, "Re So So Si Do Si Do", font_lyrics, DARK)

# footer
text(4, 116, "歌词同步 · 自动刷新", font_footer, MUTED)

# screen border
d.rounded_rectangle([0, 0, W - 1, H - 1], radius=6 * S, outline=(180, 170, 156), width=2 * S)

img.save(r"D:\DSH-Work\desk_radio\design\landscape_160x128_mockup.png")
print("saved", img.size)
