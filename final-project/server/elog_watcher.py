"""Read true NetEase playback position from cloudmusic.elog.

NetEase Cloud Music 3.x does not expose a useful SMTC timeline on Windows.
Its own log file records playback state and seek events; this watcher decodes
the byte-substitution encoding and maintains a position anchor.

The module has no external dependencies.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime

DECODE_TABLE = bytearray(256)
for _b in range(256):
    _high = _b >> 4
    _low = _b & 0x0F
    _hex = (_high ^ ((_low + 8) % 16)) % 16
    DECODE_TABLE[_b] = (_hex * 16 + (_b >> 6) * 4 + ((~_high) & 3)) & 0xFF

ENCODE_TABLE = bytearray(256)
for _b in range(256):
    ENCODE_TABLE[DECODE_TABLE[_b]] = _b
ENCODED_NEWLINE = ENCODE_TABLE[0x0A]

_TS_RE = re.compile(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")
_TRACK_RE = re.compile(r'"id"\s*:\s*"(\d+)"')
_DUR_RE = re.compile(r'"duration"\s*:\s*(\d+)')
_SONG_ID_RE = re.compile(r'"songId"\s*:\s*"(\d+)"')
_STATE_RE = re.compile(r'"native播放state"\s*,\s*(\d+)')
_SEEK_RE = re.compile(r'"setPlayingPosition"\s*,\s*(-?\d+(?:\.\d+)?)')

_MARK_TRACK = ("playOneTrackInPlayingList", "checkPlayPrivilege")
_MARK_STARTED = "native播放资源load完成，开始播放"
_MARK_STATE = "native播放state"
_MARK_SEEK = "setPlayingPosition"
_MARK_END = "onPlayEnd handle reason"
_MARK_EXIT = "exitApp"


class CloudMusicElog(threading.Thread):
    def __init__(self, path: str | None = None, poll: float = 0.4):
        super().__init__(daemon=True, name="CloudMusicElog")
        base = os.environ.get("LOCALAPPDATA", "")
        self.path = path or os.path.join(base, "NetEase", "CloudMusic", "cloudmusic.elog")
        self.poll = poll
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._offset = 0
        self._carry = b""
        self._state = {
            "available": False,
            "playing": False,
            "track_id": "",
            "duration_ms": 0,
            "anchor_ms": 0.0,
            "anchor_ts": 0.0,
            "last_event_ts": 0.0,
            "last_event": "",
            "reason": "not-started",
        }

    def stop(self):
        self._stop.set()

    def _event_time(self, line):
        m = _TS_RE.search(line)
        if not m:
            return time.time()
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            return time.time()

    def _apply_line(self, line):
        if not line or line[0] != "[":
            return
        now = self._event_time(line)
        with self.lock:
            st = self._state
            if any(m in line for m in _MARK_TRACK):
                mi = _TRACK_RE.search(line)
                md = _DUR_RE.search(line)
                if mi:
                    st["track_id"] = mi.group(1)
                if md:
                    st["duration_ms"] = int(md.group(1))
                st["last_event"] = "track"
            if _MARK_STARTED in line:
                ms = _SONG_ID_RE.search(line)
                if ms:
                    st["track_id"] = ms.group(1)
                st["anchor_ms"] = 0.0
                st["anchor_ts"] = now
                st["playing"] = True
                st["last_event"] = "started"
            if _MARK_STATE in line:
                mm = _STATE_RE.search(line)
                if mm:
                    elapsed = max(0.0, now - st["anchor_ts"]) if st["playing"] else 0.0
                    st["anchor_ms"] = float(st["anchor_ms"]) + elapsed * 1000.0
                    st["anchor_ts"] = now
                    st["playing"] = (int(mm.group(1)) == 1)
                    st["last_event"] = "state:%s" % mm.group(1)
            if _MARK_SEEK in line:
                mm = _SEEK_RE.search(line)
                if mm:
                    sec = float(mm.group(1))
                    if sec >= 0:
                        st["anchor_ms"] = sec * 1000.0
                        st["anchor_ts"] = now
                        st["last_event"] = "seek"
            if _MARK_END in line:
                st["anchor_ms"] = float(st["duration_ms"] or st["anchor_ms"])
                st["anchor_ts"] = now
                st["playing"] = False
                st["last_event"] = "end"
            if _MARK_EXIT in line:
                st["playing"] = False
                st["last_event"] = "exit"
            st["last_event_ts"] = now

    def _parse_text(self, text):
        for line in text.splitlines():
            if not line or line[0] != "[":
                continue
            if not any(m in line for m in ("playOneTrack", "checkPlayPrivilege", "native播放", "setPlayingPosition", "onPlayEnd", "exitApp")):
                continue
            self._apply_line(line)

    def _load_all(self):
        try:
            with open(self.path, "rb") as f:
                data = f.read()
        except OSError:
            with self.lock:
                self._state.update({
                    "available": False,
                    "reason": "missing",
                    "last_event": "missing",
                })
            return
        # Only process complete lines up to the last encoded newline.
        last = data.rfind(bytes([ENCODED_NEWLINE]))
        if last < 0:
            self._offset = 0
            self._carry = data
            with self.lock:
                self._state.update({"available": False, "reason": "no-complete-line"})
            return
        complete = data[:last + 1]
        self._carry = data[last + 1:]
        self._offset = last + 1
        text = complete.translate(DECODE_TABLE).decode("utf-8", "replace")
        self._parse_text(text)
        with self.lock:
            self._state["available"] = bool(self._state["track_id"])
            self._state["reason"] = "ok" if self._state["track_id"] else "no-track-yet"

    def _poll(self):
        try:
            st = os.stat(self.path)
        except OSError:
            with self.lock:
                self._state["available"] = False
                self._state["reason"] = "missing"
            return
        if st.st_size < self._offset:
            # Log rotated/truncated: start over.
            self._offset = 0
            self._carry = b""
            self._load_all()
            return
        if st.st_size == self._offset:
            return
        try:
            with open(self.path, "rb") as f:
                f.seek(self._offset)
                data = f.read(st.st_size - self._offset)
        except OSError:
            return
        self._offset = st.st_size
        pending = self._carry + data
        last = pending.rfind(bytes([ENCODED_NEWLINE]))
        if last < 0:
            self._carry = pending
            return
        complete = pending[:last + 1]
        self._carry = pending[last + 1:]
        text = complete.translate(DECODE_TABLE).decode("utf-8", "replace")
        self._parse_text(text)
        with self.lock:
            self._state["available"] = bool(self._state["track_id"])
            self._state["reason"] = "ok" if self._state["track_id"] else "no-track-yet"

    def run(self):
        self._load_all()
        while not self._stop.is_set():
            self._poll()
            self._stop.wait(self.poll)

    def position_seconds(self):
        with self.lock:
            st = dict(self._state)
        if not st["available"] or not st["track_id"]:
            return None
        pos = float(st["anchor_ms"])
        if st["playing"]:
            pos += max(0.0, time.time() - st["anchor_ts"]) * 1000.0
        dur = float(st["duration_ms"])
        if dur > 0:
            pos = max(0.0, min(dur, pos))
        else:
            pos = max(0.0, pos)
        return pos / 1000.0

    def get_state(self):
        with self.lock:
            st = dict(self._state)
        st["position_sec"] = self.position_seconds()
        return st
