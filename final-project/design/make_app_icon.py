from PIL import Image, ImageDraw, ImageFont

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# App tile background
d.rounded_rectangle([8, 8, 248, 248], radius=48, fill=(14, 23, 38, 255), outline=(65, 110, 190, 255), width=6)
# subtle screen
d.rounded_rectangle([34, 42, 222, 186], radius=18, fill=(20, 38, 62, 255), outline=(63, 94, 132, 255), width=3)
# weather sun
d.ellipse([170, 54, 206, 90], fill=(242, 188, 66, 255))
d.ellipse([150, 76, 214, 112], fill=(176, 190, 210, 255))
# countdown pill
d.rounded_rectangle([128, 58, 184, 82], radius=10, fill=(34, 197, 94, 255))
d.text((156, 70), "16", fill=(8, 20, 38, 255), font=ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 18), anchor="mm")
# song lines
d.rounded_rectangle([54, 94, 158, 106], radius=6, fill=(210, 226, 250, 255))
d.rounded_rectangle([54, 116, 132, 126], radius=5, fill=(120, 150, 190, 255))
# lyric line / progress
d.rounded_rectangle([54, 140, 204, 153], radius=6, fill=(91, 155, 255, 255))
d.rounded_rectangle([54, 165, 204, 170], radius=2, fill=(51, 74, 99, 255))
d.rounded_rectangle([54, 165, 118, 170], radius=2, fill=(91, 155, 255, 255))
# wordmark
try:
    font = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 30)
except Exception:
    font = ImageFont.load_default()
d.text((128, 218), "云村小站", fill=(242, 244, 248, 255), font=font, anchor="mm")

# icon sizes
img.save(r"D:\DSH-Work\desk_radio\design\desk_radio.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(r"D:\DSH-Work\desk_radio\design\desk_radio_icon.png")
print("icon saved")
