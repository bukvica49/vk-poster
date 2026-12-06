
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_slavic.py — табличный режим (v2).

Источник истины — сами карточки (пары "григорианская дата -> славянская дата").
Скрипт:
  1) собирает эти пары из всех карточек;
  2) восстанавливает модель года (у каких дат начинаются Сороковники),
     проверяя данные на согласованность: славянский день растёт на 1
     с каждым григорианским днём;
  3) опечатки в карточках находит и пересчитывает по модели;
  4) правило безопасности: если данные плохо сходятся в единую модель года,
     НИЧЕГО не записывает и печатает только отчёт.
Формулы "месяц минус смещение" больше нет — только таблица, построенная
по вашим же данным.
"""
import json, re
from pathlib import Path
from collections import Counter, defaultdict

CONTENT_DIR = Path(__file__).resolve().parent / "content" / "holidays"

DAYS = {1:31,2:28,3:31,4:30,5:31,6:30,7:31,8:31,9:30,10:31,11:30,12:31}
CUM = {}
_acc = 0
for _m in range(1, 13):
    CUM[_m] = _acc
    _acc += DAYS[_m]
YEAR = 365

def parse_date(value):
    """'03-13' или '2027-03-13' -> день в году 0..364. None при неудаче."""
    m = re.match(r"^(?:\d{4}-)?(\d{2})-(\d{2})$", str(value).strip())
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    if not (1 <= mo <= 12 and 1 <= d <= DAYS[mo]):
        return None
    return CUM[mo] + d

def doy_to_md(doy):
    doy %= YEAR
    for mo in range(12, 0, -1):
        if doy >= CUM[mo]:
            return mo, doy - CUM[mo] + 1
    return 12, 31

def norm_month(name):
    return str(name).strip().lower().replace("ъ", "")

def main():
    files = sorted(CONTENT_DIR.glob("*.json"))
    if not files:
        print(f"Не найдено JSON в {CONTENT_DIR}"); return

    votes = defaultdict(Counter)   # doy -> {(mkey, day): n}
    spell = defaultdict(Counter)   # mkey -> {написание: n}
    no_date = 0
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[!] {f.name}: не читается ({e})"); continue
        key = parse_date(data.get("date", ""))
        sl = data.get("slavic") or {}
        if key is None or not sl.get("month") or sl.get("day") is None:
            no_date += 1
            continue
        try:
            day = int(sl["day"])
        except (TypeError, ValueError):
            no_date += 1; continue
        mkey = norm_month(sl["month"])
        votes[key][(mkey, day)] += 1
        spell[mkey][str(sl["month"]).strip()] += 1

    total_pairs = sum(sum(c.values()) for c in votes.values())
    print(f"Пары дата->slavic собраны: {total_pairs}; карточек без date/slavic пропущено: {no_date}")
    if not votes:
        print("[!] Учиться не на чем — выхожу без изменений"); return

    canon = {mk: c.most_common(1)[0][0] for mk, c in spell.items()}

    # --- 1. Из каждой пары выводим, когда начинается Сороковник ---
    starts = defaultdict(Counter)  # mkey -> {start_doy: n}
    for doy, c in votes.items():
        for (mk, day), n in c.items():
            starts[mk][(doy - (day - 1)) % YEAR] += n

    best_start, suspicious = {}, []
    for mk, c in starts.items():
        top, n_top = c.most_common(1)[0]
        total = sum(c.values())
        best_start[mk] = top
        if n_top < total * 0.6:
            suspicious.append(mk)
            print(f"[!] Месяц '{canon.get(mk, mk)}': разнобой в дате начала {dict(c.most_common(3))}")

    # --- 2. Порядок месяцев и длины ---
    order = sorted(best_start.items(), key=lambda kv: kv[1])
    if len(order) < 3:
        print(f"[!] Согласованных месяцев всего {len(order)} — модель не строю, записи отключены")
        return
    if len(order) != 9:
        print(f"[i] Месяцев в модели: {len(order)} (ожидалось 9)")

    lengths = {}
    for i, (mk, st) in enumerate(order):
        nxt = order[(i + 1) % len(order)][1]
        lengths[mk] = (nxt - st) % YEAR

    bad_len = [mk for mk, ln in lengths.items() if not 25 <= ln <= 50]
    if bad_len:
        print("[!] Подозрительные длины месяцев: "
              + ", ".join(f"{canon.get(mk, mk)}={lengths[mk]}" for mk in bad_len)
              + " — запись отключена")
        return

    # --- 3. Полная карта года ---
    bounds = []
    for i, (mk, st) in enumerate(order):
        bounds.append((st, st + lengths[mk], mk))

    def model(doy):
        d = doy % YEAR
        for st, en, mk in bounds:
            s, e = st % YEAR, en % YEAR
            if s < e:
                if s <= d < e:
                    return mk, d - s + 1
            else:  # интервал через границу года
                if d >= s or d < e:
                    return mk, ((d - s) % YEAR) + 1
        return None

    # --- 4. Проверка модели на данных ---
    ok = bad = 0
    for doy, c in votes.items():
        pred = model(doy)
        for (mk, day), n in c.items():
            if pred == (mk, day):
                ok += n
            else:
                bad += n
    agree = ok / max(ok + bad, 1)
    print(f"Согласованность модели: {ok} за / {bad} против ({agree:.0%})")

    if agree < 0.90:
        print("[!] Данные плохо сходятся в единую модель — НИЧЕГО НЕ ЗАПИСАНО. Проверьте карточки, отмеченные ниже.")
        for doy, c in votes.items():
            pred = model(doy)
            if pred is None:
                continue
            for (mk, day), n in c.items():
                if (mk, day) != pred:
                    print(f"    {doy_to_md(doy)}: в карточке '{canon.get(mk, mk)} {day}', модель говорит '{canon.get(pred[0], pred[0])} {pred[1]}'")
        return

    # --- 5. Применяем ---
    changed = 0
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        key = parse_date(data.get("date", ""))
        if key is None:
            continue
        pred = model(key)
        if pred is None:
            continue
        mk, day = pred
        name = canon.get(mk, mk)
        new_sl = {"month": name, "day": day}
        sl = data.get("slavic")
        if sl != new_sl:
            old = f"{sl.get('month','—')} {sl.get('day','—')}" if isinstance(sl, dict) else "—"
            print(f"{f.name}: {old} => {name} {day}")
            data["slavic"] = new_sl
            f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed += 1
    print(f"Готово. Обновлено карточек: {changed}")

if __name__ == "__main__":
    main()
