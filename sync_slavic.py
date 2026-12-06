
import json, re
from pathlib import Path
from collections import Counter

CONTENT_DIR = Path(__file__).resolve().parent / "content" / "holidays"

VARIANTS = {
    1: ["рамхать", "рамхат", "рамхатъ"],
    2: ["айлѣтъ", "айлетъ", "айлет"],
    3: ["бейлѣтъ", "бейлетъ", "бейлет", "беилѣтъ"],
    4: ["гэйлѣтъ", "гейлетъ", "гейлет", "геилѣтъ"],
    5: ["дайлѣтъ", "дайлетъ", "дайлет", "даилѣтъ"],
    6: ["элѣтъ", "элетъ", "элет", "ейлетъ"],
    7: ["вэйлѣтъ", "вейлетъ", "вейлет", "веилѣтъ"],
    8: ["хейлѣтъ", "хейлетъ", "хейлет", "хеилѣтъ"],
    9: ["тайлѣтъ", "тайлетъ", "тайлет", "таилѣтъ"],
}
NAME_TO_INDEX = {n: i for i, ns in VARIANTS.items() for n in ns}
INDEX_TO_NAME = {1: "Рамхать", 2: "Айлѣтъ", 3: "Бейлѣтъ", 4: "Гэйлѣтъ", 5: "Дайлѣтъ",
                 6: "Элѣтъ", 7: "Вэйлѣтъ", 8: "Хейлѣтъ", 9: "Тайлѣтъ"}
DEFAULT_OFFSET = 7
DAYS_IN_MONTH = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
                 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}

def parse_date(value):
    value = str(value).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", value)
    if m:
        return int(m.group(2)), int(m.group(3))
    m = re.match(r"^(\d{2})-(\d{2})$", value)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None

def month_index(name):
    if not isinstance(name, str):
        return None
    return NAME_TO_INDEX.get(name.strip().lower())

def compute_slavic(gmonth, gday, offset):
    last = DAYS_IN_MONTH[gmonth]
    if gday + 1 > last:
        s_idx = (((gmonth - 1 - offset) % 9) + 1)
        s_idx = (s_idx % 9) + 1
        return s_idx, 1
    s_idx = ((gmonth - 1 - offset) % 9) + 1
    return s_idx, gday + 1

def main():
    files = sorted(CONTENT_DIR.glob("*.json"))
    if not files:
        print("Не найдено JSON в", CONTENT_DIR); return
    offsets = Counter()
    learned_names = {}
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[!] {f.name}: не читается ({e})"); continue
        parsed = parse_date(data.get("date", ""))
        sl = data.get("slavic") or {}
        idx = month_index(sl.get("month", ""))
        if parsed and idx and sl.get("day") == parsed[1] + 1:
            # пара без перехода месяца: slavic.day = григорианский день + 1
            offsets[(parsed[0] - idx) % 9] += 1
            learned_names.setdefault(idx, str(sl["month"]).strip())
    if offsets:
        offset, votes = offsets.most_common(1)[0]
        print(f"Смещение Сороковников: {offset} (по {votes} записям)")
        if len(offsets) > 1:
            print(f"[!] Расходящиеся записи: {dict(offsets)}")
    else:
        offset = DEFAULT_OFFSET
        print(f"[!] Смещение не вычислено, использую {offset}")
    changed = 0
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        parsed = parse_date(data.get("date", ""))
        if not parsed:
            print(f"[?] {f.name}: поле 'date' не распознано"); continue
        gmonth, gday = parsed
        s_idx, s_day = compute_slavic(gmonth, gday, offset)
        sl = data.setdefault("slavic", {})
        name = learned_names.get(s_idx, INDEX_TO_NAME[s_idx])
        new_sl = {"month": name, "day": s_day}
        if sl != new_sl:
            print(f"{f.name}: {gmonth:02d}-{gday:02d} -> {sl.get('month','—')} {sl.get('day','—')} => {name} {s_day}")
            sl.clear(); sl.update(new_sl)
            f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed += 1
    print("Готово. Обновлено карточек:", changed)

if __name__ == "__main__":
    main()
