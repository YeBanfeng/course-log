"""Parse timetable text into the weekly schedule.json format.

Supported examples:
    周一 08:00-09:40 高等数学 A101
    星期一 第1-2节 大学英语 B203
    周二, 10:00, 11:40, 数据结构, 实验楼301
    周三\t1-2节\t大学英语\tB203
    | 周四 | 08:00-09:40 | 电路分析 | B105 |
    周一:
    08:00-09:40 高等数学 A101

The parser is deliberately tolerant: the UI shows the parsed JSON before saving,
so a lecture can always be corrected by hand.
"""

from __future__ import annotations

import json
import re
import unicodedata

PERIODS = {
    1: ("08:00", "08:45"), 2: ("08:55", "09:40"),
    3: ("10:00", "10:45"), 4: ("10:55", "11:40"),
    5: ("14:00", "14:45"), 6: ("14:55", "15:40"),
    7: ("16:00", "16:45"), 8: ("16:55", "17:40"),
    9: ("19:00", "19:45"), 10: ("19:55", "20:40"),
}

CN_DAY = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7,
          "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7}
EN_DAY = {
    "mon": 1, "monday": 1, "tue": 2, "tues": 2, "tuesday": 2,
    "wed": 3, "wednesday": 3, "thu": 4, "thur": 4, "thurs": 4, "thursday": 4,
    "fri": 5, "friday": 5, "sat": 6, "saturday": 6, "sun": 7, "sunday": 7,
}

DAY_RE = re.compile(
    r"(?:星期|礼拜|周)\s*([一二三四五六日天1-7])"
    r"|\b(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b",
    re.IGNORECASE,
)
TIME_RANGE_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*:\s*(\d{2})\s*(?:-|–|—|~|～|至|到)\s*(\d{1,2})\s*:\s*(\d{2})(?!\d)"
)
TIME_ONE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*:\s*(\d{2})(?!\d)")
PERIOD_RANGE_RE = re.compile(
    r"第?\s*(\d{1,2})\s*(?:-|–|—|~|～|至|到|、|,|，)\s*(\d{1,2})\s*节"
)
PERIOD_ONE_RE = re.compile(r"第?\s*(\d{1,2})\s*节")
PERIOD_ONLY_RE = re.compile(
    r"^\s*第?\s*\d{1,2}\s*(?:[-–—~～至到、,，]\s*\d{1,2})?\s*节\s*$"
)
ROOM_KEYWORD_RE = re.compile(r"(楼|馆|场|室|校区|线上|腾讯会议|报告厅|操场|教室)")
ROOM_PATTERNS = [
    re.compile(r"^[A-Za-z]{1,3}\d{1,6}[A-Za-z]?$"),
    re.compile(r"^[A-Za-z]?\d{1,4}-\d{1,4}$"),
    re.compile(r"^\d{2,6}$"),
    re.compile(r"^[\u4e00-\u9fff]{1,4}\d{2,6}$"),
]


def _fmt(h, m):
    return "%02d:%02d" % (int(h), int(m))


def _add_minutes(h, m, add):
    total = int(h) * 60 + int(m) + add
    return (total // 60) % 24, total % 60


def _find_days(text):
    out = []
    for m in DAY_RE.finditer(text):
        if m.group(1):
            day = CN_DAY.get(m.group(1))
        else:
            day = EN_DAY.get(m.group(2).lower())
        if day:
            out.append((day, m.start(), m.end()))
    return out


def _remove_spans(text, spans):
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + " " + text[end:]
    return text


def _extract_time(text):
    """Return (start, end, remainder), preferring explicit clock times."""
    m = TIME_RANGE_RE.search(text)
    if m:
        h1, m1, h2, m2 = (int(x) for x in m.groups())
        if 0 <= h1 <= 23 and 0 <= h2 <= 23 and 0 <= m1 <= 59 and 0 <= m2 <= 59:
            return _fmt(h1, m1), _fmt(h2, m2), text[:m.start()] + " " + text[m.end():]

    times = list(TIME_ONE_RE.finditer(text))
    if len(times) >= 2:
        a, b = times[0], times[1]
        h1, m1 = int(a.group(1)), int(a.group(2))
        h2, m2 = int(b.group(1)), int(b.group(2))
        if 0 <= h1 <= 23 and 0 <= h2 <= 23 and 0 <= m1 <= 59 and 0 <= m2 <= 59:
            return (
                _fmt(h1, m1),
                _fmt(h2, m2),
                _remove_spans(text, [(a.start(), a.end()), (b.start(), b.end())]),
            )
    if len(times) == 1:
        a = times[0]
        h1, m1 = int(a.group(1)), int(a.group(2))
        if 0 <= h1 <= 23 and 0 <= m1 <= 59:
            h2, m2 = _add_minutes(h1, m1, 45)
            return _fmt(h1, m1), _fmt(h2, m2), text[:a.start()] + " " + text[a.end():]

    m = PERIOD_RANGE_RE.search(text)
    if m:
        p1, p2 = int(m.group(1)), int(m.group(2))
        if p1 in PERIODS and p2 in PERIODS:
            return PERIODS[p1][0], PERIODS[p2][1], text[:m.start()] + " " + text[m.end():]
    m = PERIOD_ONE_RE.search(text)
    if m:
        p = int(m.group(1))
        if p in PERIODS:
            return PERIODS[p][0], PERIODS[p][1], text[:m.start()] + " " + text[m.end():]
    return None, None, text


def _looks_like_room(token):
    t = token.strip()
    if not t:
        return False
    if ROOM_KEYWORD_RE.search(t):
        return True
    return any(p.match(t) for p in ROOM_PATTERNS)


def _split_course_room(text):
    text = re.sub(r"\s+", " ", (text or "").replace("@", " ")).strip(" \t|,;")
    text = re.sub(r"^\d+[.、)]\s*", "", text)
    text = PERIOD_ONLY_RE.sub("", text).strip()
    if not text:
        return "", ""
    tokens = text.split(" ")
    if len(tokens) >= 2 and _looks_like_room(tokens[-1]):
        room = tokens[-1]
        name_tokens = tokens[:-1]
        # "实验楼 305" / "A 101" -> keep the building prefix with the room.
        if len(name_tokens) >= 1:
            prev = name_tokens[-1]
            if (ROOM_KEYWORD_RE.search(prev) or re.fullmatch(r"[A-Za-z]{1,2}", prev)) and room:
                room = (prev + " " + room).strip()
                name_tokens = name_tokens[:-1]
        return " ".join(name_tokens).strip(), room.strip()
    return text, ""


def _split_fields(text):
    text = text.replace("|", "\t").strip()
    if "\t" in text or "," in text or ";" in text:
        fields = re.split(r"[\t,;]", text)
    elif re.search(r"\s{2,}", text):
        fields = re.split(r"\s{2,}", text)
    else:
        fields = [text]
    return [f.strip() for f in fields if f and f.strip()]


def _split_fields_keep_empty(text):
    text = text.replace("|", "\t").strip()
    if "\t" in text or "," in text or ";" in text:
        fields = re.split(r"[\t,;]", text)
    elif re.search(r"\s{2,}", text):
        fields = re.split(r"\s{2,}", text)
    else:
        fields = [text]
    return [f.strip() for f in fields]


def _clean_header_text(line):
    return re.sub(r"^[\s|:：-]+|[\s|:：-]+$", "", line)


def _parse_grid(lines):
    """Parse a copied timetable grid whose columns are weekdays."""
    for hi, line in enumerate(lines):
        days = _find_days(line)
        if len({d for d, _, _ in days}) < 2:
            continue
        fields = _split_fields_keep_empty(line)
        columns = []
        used_days = set()
        for idx, f in enumerate(fields):
            ds = _find_days(f)
            for day, _, _ in ds:
                if day not in used_days:
                    columns.append((idx, day))
                    used_days.add(day)
                    break
        if len(columns) < 2:
            continue
        schedule = {str(i): [] for i in range(1, 8)}
        found = 0
        for row in lines[hi + 1:]:
            if not row.strip():
                continue
            # Skip Markdown separator rows.
            if re.fullmatch(r"[\s|:：-]+", row):
                continue
            rfields = _split_fields_keep_empty(row)
            if len(rfields) < max(i for i, _ in columns) + 1:
                continue
            start, end, _ = _extract_time(rfields[0])
            if not start:
                start, end, _ = _extract_time(row)
            if not start:
                continue
            for idx, day in columns:
                if idx >= len(rfields):
                    continue
                cell = rfields[idx].strip()
                if not cell or _find_days(cell):
                    continue
                name, room = _split_course_room(cell)
                if not name:
                    continue
                schedule[str(day)].append({
                    "start": start, "end": end,
                    "name": name, "room": room,
                })
                found += 1
        if found:
            return schedule
    return None


def _parse_lines(lines):
    schedule = {str(i): [] for i in range(1, 8)}
    warnings = []
    current_day = None
    count = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"[\s|:：-]+", line):
            continue
        # Skip obvious header labels.
        if re.search(r"(星期|时间|课程|教室|节次)", line) and not _find_days(line):
            continue
        days = _find_days(line)
        day = None
        if days:
            # Multiple days in a non-grid line: give up on this line.
            if len({d for d, _, _ in days}) > 1:
                continue
            day = days[0][0]
            line = _remove_spans(line, [(days[0][1], days[0][2])])
            current_day = day
        if day is None:
            day = current_day
        line = _clean_header_text(line)
        if not line:
            continue
        start, end, rest = _extract_time(line)
        if not start:
            if days:
                # A day heading with no course/time is fine.
                current_day = day
            continue
        if day is None:
            warnings.append(raw.strip()[:80])
            continue
        rest = _clean_header_text(rest)
        fields = _split_fields(rest)
        while fields and PERIOD_ONLY_RE.match(fields[0]):
            fields.pop(0)
        if len(fields) >= 2:
            name = fields[0]
            room = fields[1]
        elif fields:
            name, room = _split_course_room(fields[0])
        else:
            continue
        if not name:
            continue
        schedule[str(day)].append({
            "start": start, "end": end,
            "name": name.strip(), "room": room.strip(),
        })
        count += 1
    return schedule, warnings


def _normalize_schedule(data):
    schedule = {str(i): [] for i in range(1, 8)}
    if not isinstance(data, dict):
        return None, "课程表必须是 JSON 对象"
    for i in range(1, 8):
        items = data.get(str(i), data.get(i, [])) or []
        if not isinstance(items, list):
            return None, "星期%d 的课程必须是数组" % i
        cleaned = []
        for item in items:
            if not isinstance(item, dict):
                return None, "课程条目必须是对象"
            start = str(item.get("start", "")).strip()
            end = str(item.get("end", "")).strip()
            name = str(item.get("name", "")).strip()
            room = str(item.get("room", "")).strip()
            if not start or not name:
                continue
            if PERIOD_ONLY_RE.match(name):
                n2, r2 = _split_course_room(room)
                name, room = n2, r2
            if not name:
                continue
            cleaned.append({"start": start, "end": end, "name": name, "room": room})
        cleaned.sort(key=lambda x: (x["start"], x["name"]))
        schedule[str(i)] = cleaned
    return schedule, ""


def normalize_schedule(data):
    return _normalize_schedule(data)


def parse_timetable_text(text):
    raw = unicodedata.normalize("NFKC", text or "")
    raw = raw.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    stripped = raw.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict) and "schedule" in parsed:
                parsed = parsed["schedule"]
            schedule, err = _normalize_schedule(parsed)
            if schedule is not None:
                count = sum(len(v) for v in schedule.values())
                return {"schedule": schedule, "count": count, "warnings": []}
        except Exception:
            pass
    lines = [line for line in raw.splitlines() if line.strip()]
    schedule = _parse_grid(lines)
    warnings = []
    if schedule is None:
        schedule, warnings = _parse_lines(lines)
    count = sum(len(v) for v in schedule.values())
    if count == 0:
        warnings.append("没有识别到课程；请优先使用“周一 08:00-09:40 高等数学 A101”这类格式")
    return {"schedule": schedule, "count": count, "warnings": warnings[:30]}
