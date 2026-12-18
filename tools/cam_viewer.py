"""ESP32-S3 UVC face tracker viewer.

Reads the binary telemetry stream on the serial port at 921600 baud:
  [AA 55][type][len_lo][len_hi][payload]
  type 1 = JPEG frame (640x480)
  type 2 = status text: F,score,cx,cy,w,h,target,angle,rot  or  N,target,angle

Keys 0-4 send a manual target (0/25/50/75/100 %) to the firmware.
"""

import argparse
import io
import threading
import time
import tkinter as tk

import serial
from PIL import Image, ImageDraw, ImageFile, ImageTk

ImageFile.LOAD_TRUNCATED_IMAGES = True

ap = argparse.ArgumentParser()
ap.add_argument("port", nargs="?", default="COM13")
ap.add_argument("--test", action="store_true", help="sweep the servo target 100->0->50")
ap.add_argument("--save", default=r"D:\DSH-Work\esp\viewer_latest.png")
args = ap.parse_args()

ser = serial.Serial(args.port, 921600, timeout=0)
buf = bytearray()

root = tk.Tk()
root.title("ESP32-S3 Face Tracker")
canvas = tk.Canvas(root, width=640, height=700, bg="black", highlightthickness=0)
canvas.pack()
label = tk.Label(root, text="waiting...", fg="black", font=("Consolas", 11))
label.pack(fill="x")

state = {"face": None, "rot": 0, "target": None, "angle": None}
photo = {"img": None}
last_save = {"t": 0.0}
last_printed = {"t": 0.0}


def handle_status(payload):
    try:
        s = payload.decode("ascii").strip()
    except Exception:
        return
    parts = s.split(",")
    if parts[0] == "F" and len(parts) >= 10:
        state["face"] = {
            "score": float(parts[2]), "cx": float(parts[3]), "cy": float(parts[4]),
            "w": float(parts[5]), "h": float(parts[6]),
            "target": int(parts[7]), "angle": float(parts[8]), "rot": int(parts[9]),
        }
        state["rot"] = int(parts[9])
        state["target"] = int(parts[7])
        state["angle"] = float(parts[8])
    elif parts[0] == "N" and len(parts) >= 3:
        state["face"] = None
        state["target"] = int(parts[1])
        state["angle"] = float(parts[2])
    now = time.time()
    if now - last_printed["t"] > 0.4:
        last_printed["t"] = now
        print(f"STATUS {s}", flush=True)


def handle_frame(payload):
    try:
        img = Image.open(io.BytesIO(payload)).convert("RGB")
    except Exception as e:
        print("bad jpeg", e, flush=True)
        return

    rot = state["rot"]
    if rot == 1:
        img = img.transpose(Image.ROTATE_270)      # 90 deg CW
    elif rot == 2:
        img = img.transpose(Image.ROTATE_180)
    elif rot == 3:
        img = img.transpose(Image.ROTATE_90)       # 90 deg CCW

    d = ImageDraw.Draw(img)
    face = state["face"]
    if face:
        w, h = img.size
        x1 = (face["cx"] - face["w"] / 2) * w
        y1 = (face["cy"] - face["h"] / 2) * h
        x2 = (face["cx"] + face["w"] / 2) * w
        y2 = (face["cy"] + face["h"] / 2) * h
        d.rectangle([x1, y1, x2, y2], outline=(0, 255, 0), width=3)

    if state["target"] is not None:
        d.rectangle([0, 0, 260, 34], fill=(0, 0, 0))
        d.text((8, 8), f"target {state['target']}%  servo {state['angle']:.0f} deg",
               fill=(0, 255, 0))

    # fit into the canvas
    cw, ch = 640, 640
    scale = min(cw / img.width, ch / img.height)
    disp = img.resize((int(img.width * scale), int(img.height * scale)))
    tkimg = ImageTk.PhotoImage(disp)
    photo["img"] = tkimg
    canvas.delete("all")
    canvas.create_image(cw // 2, ch // 2, image=tkimg)

    face_txt = "no face" if not face else f"face score {face['score']:.2f}"
    label.config(text=f"{img.width}x{img.height} rot={rot}  {face_txt}  "
                       f"target={state['target']}  angle={state['angle']}")

    now = time.time()
    if now - last_save["t"] > 1.0:
        last_save["t"] = now
        try:
            img.save(args.save)
        except Exception as e:
            print("save failed", e, flush=True)


def poll():
    try:
        data = ser.read(65536)
        if data:
            buf.extend(data)
        while True:
            i = buf.find(b"\xaa\x55")
            if i < 0:
                if len(buf) > 4096:
                    del buf[:-2]
                break
            if i > 0:
                del buf[:i]
            if len(buf) < 5:
                break
            typ = buf[2]
            ln = buf[3] | (buf[4] << 8)
            if ln == 0 or ln > 65000:
                del buf[:1]
                continue
            if len(buf) < 5 + ln:
                break
            payload = bytes(buf[5:5 + ln])
            del buf[:5 + ln]
            if typ == 1:
                handle_frame(payload)
            elif typ == 2:
                handle_status(payload)
    except Exception as e:
        print("serial error", e, flush=True)
    root.after(10, poll)


def keypress(event):
    if event.char in "01234":
        ser.write(event.char.encode())
        print("sent", event.char, flush=True)


root.bind("<Key>", keypress)
root.after(10, poll)

if args.test:
    def sweep():
        time.sleep(5)
        for ch in b"402":
            print("SERVO TEST send", chr(ch), flush=True)
            ser.write(bytes([ch]))
            time.sleep(3)
    threading.Thread(target=sweep, daemon=True).start()

print("viewer started on", args.port, "baud 921600", flush=True)
root.mainloop()

