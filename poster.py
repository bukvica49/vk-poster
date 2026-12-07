#!/usr/bin/env python3
# ~/vk-poster/poster.py — автопостер с картинками
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
import requests
import slavic_calendar
from slavic_calendar import post_slavic_date, krugолет  # единый движок
from md_to_vk import md_to_vk
from solstice_dates import render_text    # Круголет Числобога

BASE      = Path(__file__).resolve().parent
_cfg_name = next((a for a in sys.argv[1:]
                  if a.endswith(".json") and a not in ("holidays.json",)), "config.main.json")
_cfg_path = BASE / _cfg_name
_DRY_RUN  = "--dry-run" in sys.argv


def _load_config(path: Path, required: bool):
    if not path.exists():
        if not required:
            print(f"[dry-run] нет {path.name} — config не нужен для dry-run",
                  file=sys.stderr)
            return None
        print(f"\nОШИБКА: нет {path.name} — нужен для реального постинга в VK.\n"
              f"\n"
              f"Откуда взять:\n"
              f"  1) с прошлой машины / из хранилища секретов,\n"
              f"  2) GitHub → Settings → Secrets and variables → Actions → VK_CONFIG\n"
              f"     (workflow раскладывает его в файл перед запуском),\n"
              f"  3) вручную: см. {BASE / 'config.example.json'}.\n"
              f"\n"
              f"Для проверки без постинга: --dry-run (config не нужен).",
              file=sys.stderr)
        sys.exit(2)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"ОШИБКА: {path.name} — невалидный JSON ({e})", file=sys.stderr)
        sys.exit(2)


_cfg      = _load_config(_cfg_path, required=not _DRY_RUN)
CONFIG    = _cfg if _cfg is not None else {"group_id": "dry-run", "token": ""}
STATE_FILE = BASE / f"state-{CONFIG['group_id']}.json"
HOLIDAYS   = BASE / "holidays.json"
API        = "https://api.vk.com/method/"
from vk_guard import guard

@guard
def vk(method, **kw):
    url = method if method.startswith("http") else API + method
    r = requests.post(url, **kw)
    return r


# ─── праздники из holidays.json ─────────────────────────────────

from datetime import timedelta


def _load_holidays_dicts():
    """Сырые dict'ы из content/holidays/*.json (fallback: holidays.json)."""
    hd = BASE / "content" / "holidays"
    if hd.is_dir():
        items = []
        for f in sorted(hd.glob("*.json")):
            try:
                items.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                continue
        if items:
            return items
    data = json.loads(HOLIDAYS.read_text(encoding="utf-8"))
    return data["holidays"]


def _set_photo_flag(text, failed):
    """Пометить пост photo_failed=true (вышел без картинки)."""
    hd = BASE / "content" / "holidays"
    if not hd.is_dir():
        return
    for f in sorted(hd.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("text") != text:
            continue
        if failed:
            d["photo_failed"] = True
        else:
            d.pop("photo_failed", None)
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
        return

def _holiday_date(h, year):
    """Дата праздника в году (см. slavic_calendar.holiday_date)."""
    return slavic_calendar.holiday_date(h, year)


def _build_info_safe(d, chertog=False):
    try:
        from slavic_auto import build_info
        return build_info(d, chertog=chertog)
    except Exception:
        return []


def _fuse_title(text, d):
    """Заголовок поста: имя дня и буквица — всегда из движка, описание — из json.

    Трогаем только карточки дней недели: в тексте есть «, буквица — »,
    а слово до « - » совпадает с одним из SLAVIC_DAYS. Остальное не трогаем.
    """
    try:
        eng_name, eng_buk = slavic_calendar.weekday_and_bukvica(d)
    except Exception:
        return text
    s = (text or "").strip()
    if not s:
        return f"{eng_name}, буквица — {eng_buk}"
    if ", буквица — " not in s:
        return s  # не карточка дня недели — не трогаем
    head_part, _old_buk = s.rsplit(", буквица — ", 1)
    for sep in (" - ", " – ", " — "):
        if sep in head_part:
            cand, desc = head_part.split(sep, 1)
            if cand.strip() in slavic_calendar.SLAVIC_DAYS:
                if cand.strip() != eng_name:
                    print(f"  ⚠ день в json «{cand.strip()}» ≠ движок «{eng_name}» "
                          f"→ заголовок от движка", file=sys.stderr)
                return f"{eng_name} - {desc}, буквица — {eng_buk}"
            break
    return s


def _resolve_image(h):
    img = h.get("image")
    return (BASE / img.lstrip("/")) if img else None


def _resolve_manual_info(h):
    manual = h.get("info") or []
    if isinstance(manual, str):
        manual = [manual]
    return [s.strip() for s in manual]


def load_holidays():
    """Backward-compat: (m, d, text, img, info) для текущего/следующего года."""
    today = slavic_calendar.today_krat()
    out = []
    for h in _load_holidays_dicts():
        d_this = _holiday_date(h, today.year)
        if d_this is None or d_this < today:
            d_this = _holiday_date(h, today.year + 1)
        if d_this is None:
            continue
        out.append((d_this.month, d_this.day, h["text"],
                    _resolve_image(h),
                    _build_info_safe(post_slavic_date(d_this, h.get("post_time") or "19:00")) + _resolve_manual_info(h)))
    return out


def summer_from_smzh(d: date) -> int:
    if (d.month, d.day) < (9, 20):
        return d.year + 5508
    return d.year + 5509


def holidays_for_year(year: int):
    """Все праздники указанного года, отсортированные по дате."""
    rows = []
    for h in _load_holidays_dicts():
        d = _holiday_date(h, year)
        if d is None or d.year != year:
            continue
        rows.append((d, h["text"],
                     _resolve_image(h),
                     _build_info_safe(post_slavic_date(d, h.get("post_time") or "19:00")) + _resolve_manual_info(h)))
    return sorted(rows)


def holidays_today(today=None):
    today = today or slavic_calendar.slavic_now()
    return [(t, i, info) for d, t, i, info in holidays_for_year(today.year) if d == today]


# ─── VK API ─────────────────────────────────────────────────────
def upload_photo(token, group_id, filepath):
    """Загружает фото в альбом группы → возвращает 'photo-XXX_YYY' или None."""
    if not filepath or not filepath.exists():
        return None

    # 1. адрес загрузки
    r = vk("photos.getWallUploadServer", data={
        "access_token": token, "group_id": group_id, "v": "5.199",
    }, timeout=30).json()
    if "error" in r:
        e = r["error"]
        raise RuntimeError(f"getWallUploadServer {e.get('error_code')}: {e.get('error_msg')}")
    upload_url = r["response"]["upload_url"]

    # 2. залить файл (retry — VK иногда отдаёт photo:'' на флакинг)
    import mimetypes
    fname = filepath.name
    mime  = mimetypes.guess_type(str(filepath))[0] or "image/jpeg"
    size  = filepath.stat().st_size

    up = None
    for attempt in (1, 2, 3):
        with open(filepath, "rb") as f:
            up = vk(upload_url,
                               files={"photo": (fname, f, mime)},
                               timeout=120).json()
        if up.get("photo"):
            print(f"  → uploaded ({size}B, {mime}) попытка {attempt}")
            break
        print(f"  ⚠ upload попытка {attempt} пустой ({size}B, '{fname}'): {up}", file=sys.stderr)
        if attempt < 3:
            r2 = vk("photos.getWallUploadServer", data={
                "access_token": token, "group_id": group_id, "v": "5.199",
            }, timeout=30).json()
            if "error" not in r2:
                upload_url = r2["response"]["upload_url"]
    if not up.get("photo"):
        raise RuntimeError(f"upload: пустой ответ после 3 попыток {up}")

    # 3. сохранить на стене
    r = vk("photos.saveWallPhoto", data={
        "access_token": token, "group_id": group_id,
        "server": up["server"], "photo": up["photo"], "hash": up["hash"],
        "v": "5.199",
    }, timeout=30).json()
    if "error" in r:
        e = r["error"]
        raise RuntimeError(f"saveWallPhoto {e.get('error_code')}: {e.get('error_msg')}")
    ph = r["response"][0]
    return f"photo{ph['owner_id']}_{ph['id']}"


def _wall_post_retry(data, max_attempts=3):
    """wall.post с retry: сетевые ошибки + временные VK-ошибки (1, 6, 10)."""
    import time as _t
    RETRY_VK_CODES = {1, 6, 10}  # 1=unknown, 6=too many req/s, 10=internal
    last_err = None
    for attempt in range(1, max_attempts + 1):
        try:
            r = vk("wall.post", data=data, timeout=30).json()
        except (requests.Timeout, requests.ConnectionError) as e:
            last_err = f"network: {e}"
            print(f"  ⚠ wall.post attempt {attempt}/{max_attempts}: {last_err}", file=sys.stderr)
            if attempt < max_attempts:
                _t.sleep(2 * attempt)
            continue
        except ValueError as e:
            last_err = f"bad json: {e}"
            print(f"  ⚠ wall.post attempt {attempt}/{max_attempts}: {last_err}", file=sys.stderr)
            if attempt < max_attempts:
                _t.sleep(2 * attempt)
            continue
        if "error" in r:
            e = r["error"]
            code = e.get("error_code")
            msg = e.get("error_msg")
            if code not in RETRY_VK_CODES:
                raise RuntimeError(f"VK error {code}: {msg}")
            last_err = f"VK {code}: {msg}"
            print(f"  ⚠ wall.post attempt {attempt}/{max_attempts}: {last_err} (retryable)", file=sys.stderr)
            if attempt < max_attempts:
                _t.sleep(2 * attempt)
            continue
        if attempt > 1:
            print(f"  ✓ wall.post succeeded on attempt {attempt}/{max_attempts}")
        return r
    raise RuntimeError(f"wall.post: все {max_attempts} попытки провалились, последняя: {last_err}")


def _wall_already_posted(token, group_id, first_line):
    """Барьер 2: пост с таким заголовком уже на стене? (анти-дубль через VK API).
    Спасает даже когда state потерялся (гонка тиков, падение CI, правки кода)."""
    try:
        r = vk("wall.get", data={
            "access_token": token, "owner_id": -abs(int(group_id)),
            "count": 20, "v": "5.199",
        }, timeout=15).json()
        items = r.get("response", {}).get("items", [])
        head = first_line.strip()[:60]
        return any(it.get("text", "").strip().startswith(head) for it in items)
    except Exception as e:
        # проверка не удалась — НЕ блокируем постинг (state-дедуп остаётся страховкой)
        print(f"  ⚠ wall.get не удался ({e}) — анти-дубль пропущен", file=sys.stderr)
        return False


def post(token, group_id, message, attachments=None):
    data = {
        "access_token": token, "owner_id": -abs(int(group_id)),
        "from_group": 1, "message": message, "v": "5.199",
    }
    if attachments:
        data["attachments"] = attachments
    r = _wall_post_retry(data)
    pid = r["response"]["post_id"]
    if attachments:
        # wall.post синхронный: вернул post_id + мы отправили attachments → пост С фото создан.
        # wall.getById индексирует асинхронно (5+ мин лаг, подтверждено на 2671/2672/2673).
        # НЕ фейлим за это. Короткий retry (для мгновенного индекса) — только для лога.
        import time
        indexed = False
        for delay in (0, 3, 7):
            if delay: time.sleep(delay)
            try:
                r1 = vk("wall.getById",
                    data={"posts": f"-{group_id}_{pid}", "access_token": token, "v": "5.199"},
                    timeout=20).json()
                resp = r1.get("response")
                items = resp.get("items", []) if isinstance(resp, dict) else []
                if items and any(a.get("type") == "photo" for a in items[0].get("attachments", [])):
                    print(f"  ✅ verify: photo indexed after {delay}s")
                    indexed = True
                    break
            except Exception:
                pass
        if not indexed:
            print(f"  ⚠ verify: {pid} ещё не проиндексирован (VK index lag >10s, это норма) — "
                  f"wall.post ✓ post с фото создан", file=sys.stderr)
    return pid



def _daily_weekday(d):
    """Славянский день недели (0..8) огненного дня d."""
    from slavic_calendar import krugолет
    return krugолет(d)[3]

def daily_items(today_d):
    """Посты с daily:true — матч по славянскому дню недели."""
    out = []
    wi = None
    for f in sorted(BASE.glob("content/holidays/*.json")):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not h.get("daily"):
            continue
        # post_slavic_date отдаёт дату, на которую слviанский день ЗАКАНЧИВАЕТСЯ
        # (18:00, конвенция build_info). krugолет нумерует по дате НАЧАЛА дня —
        # поэтому для подбора карточки отнимаем сутки.
        _wday = post_slavic_date(today_d, h.get("post_time") or "19:00") - timedelta(days=1)
        if int(h.get("weekday", -1)) != krugолет(_wday)[3]:
            continue
        text = h.get("text") or ""
        img = h.get("image")
        img_path = (BASE / img.lstrip("/")) if img else None
        out.append((text, img_path, h.get("info") or []))
    return out


# ─── state ──────────────────────────────────────────────────────
def load_state():
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) \
           if STATE_FILE.exists() else {"posted": []}


def save_state(s):
    STATE_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")


# ─── основной цикл ──────────────────────────────────────────────
def _post_sort_key(item):
    """Приоритет: «День …» → «Чертог …» → прочие (по алфавиту)."""
    t = (item[0] or '')
    if t.startswith('День ') or t.startswith('День\u00a0'):
        return (0, t)
    if 'Чертог' in t:
        return (1, t)
    return (2, t)


def main(dry_run=False, test=False, force=False, republish=False, override_date=None):
    if test:
        today_iso, today_d = None, None
        items = [("🧪 Тест: автопостер на славянском календаре настроен и постит.", None, [])]
    elif override_date:
        today_d    = date.fromisoformat(override_date)
        today_iso  = today_d.isoformat()
        items      = holidays_today(today_d) + daily_items(today_d)
        print(f"[override] date={today_iso}, найдено: {len(items)}")
    else:
        today_d    = slavic_calendar.slavic_now()
        today_iso  = today_d.isoformat()
        items      = holidays_today(today_d) + daily_items(today_d)

    if not items:
        print(f"{today_iso}: праздников нет, выходим")
        return

    state = load_state()
    items = sorted(items, key=_post_sort_key)

    from time import sleep as _sleep

    _slot_pos = {}
    _failures = []

    for text, image_path, info in items:
        key = f"{today_iso}|{text}" if today_iso else None
        if key and key in state["posted"] and not republish:
            print(f"уже постили: {key}")
            continue

        _img_name = image_path.name if image_path else None
        h = None
        for hd in _load_holidays_dicts():
            if hd.get('text') != text:
                continue
            hd_img_rel = (hd.get('image') or '').strip()
            hd_img_name = hd_img_rel.rsplit('/', 1)[-1] if hd_img_rel else None
            if _img_name and hd_img_name == _img_name:
                h = hd
                break
            if not _img_name and not hd_img_name:
                h = hd
                break
        if h is None:
            print(f"  ⚠  h не найден для «{text[:40]}» — post_time/чертог дефолтные")

        # ── пересчёт info с учётом chertog ──
        info_auto, info_manual = list(info or []), []
        if h:
            try:
                from slavic_auto import build_info as _build_info
                _flag = bool(h.get('chertog'))
                _auto = _build_info(post_slavic_date(today_d, h.get("post_time") or "19:00"), chertog=_flag)
                _manual = _resolve_manual_info(h)
                info = _auto + _manual
                info_auto, info_manual = _auto, _manual
            except Exception:
                pass

        # ── post_time + slot ──
        post_hh, post_mm = 18, 0
        if h:
            _pt = (h.get("post_time") or "").strip().replace("-", ":")
            if _pt and ":" in _pt:
                try:
                    _h, _m = _pt.split(":", 1)
                    post_hh, post_mm = int(_h), int(_m)
                except Exception:
                    pass

        _slot_key = f"{post_hh:02d}:{post_mm:02d}"
        _pos = _slot_pos.get(_slot_key, 0)
        _slot_pos[_slot_key] = _pos + 1

        _now = datetime.now()
        _target_dt = None
        if today_d:
            if _now.hour >= 18:
                _start = datetime.combine(_now.date(), time(18, 0))
            else:
                _start = datetime.combine(_now.date(), time(18, 0))  # FIX: слот всегда от СЕГОДНЯШНИХ 18:00
            _offset_min = (post_hh * 60 + post_mm) - (18 * 60)
            if _offset_min < 0:
                _offset_min += 24 * 60
            _target_dt = _start + timedelta(minutes=_offset_min)

        _slot_dt = _target_dt + timedelta(minutes=_pos * 30) if _target_dt else None

        if (not dry_run) and (not force) and (not override_date) and _slot_dt:
            POST_WINDOW_HOURS = 6
            if _now < _slot_dt:
                wait_s = (_slot_dt - _now).total_seconds()
                if wait_s > POST_WINDOW_HOURS * 3600:
                    print(f"  ⏳ рано (сейчас {_now:%H:%M}, слот {_slot_dt:%H:%M}, {wait_s/3600:.1f}ч) → следующий год")
                    _slot_pos[_slot_key] = _pos
                    continue
                if wait_s > 0:
                    print(f"  ⏱ ждём {wait_s:.0f}s до слота {_slot_dt:%H:%M} («{text[:40]}»)")
                    _sleep(wait_s)
                    _now = datetime.now()
            if _now > _slot_dt + timedelta(hours=POST_WINDOW_HOURS):
                print(f"  ⏭ окно {POST_WINDOW_HOURS}ч истекло (слот {_slot_dt:%H:%M}) → следующий год")
                _slot_pos[_slot_key] = _pos
                continue

        # ── шапка ──
        _tm = h.get('text_md') if h else None
        _tm_vk = md_to_vk(_tm) if _tm else ""
        head = []
        if today_d:
            _block, _range_to = (None, None)
            if h:
                try:
                    from slavic_auto import chertog_block_for
                    _block, _range_to = chertog_block_for(h, today_d)
                except Exception:
                    _block, _range_to = None, None
            _hl = slavic_calendar.header_full(
                today_d, add_smzh=CONFIG.get("add_krug"),
                range_to=_range_to, chertog_block=_block,
            )
            head.append(_hl)
        parts = []
        if text and text.strip():
            parts.append(_fuse_title(text, today_d))
        parts.extend(head)
        if info_auto:
            parts.append("\n".join(info_auto))
        if _tm_vk:
            parts.append(_tm_vk)
        if info_manual:
            parts.append("\n".join(info_manual))
        message = "\n\n".join(parts)

        if "{SOL_DATE}" in message:
            try:
                message = render_text(message, today_d)
            except Exception as _e:
                print(f"  ⚠ подстановка дат солнцестояния не удалась: {_e}", file=sys.stderr)

        if dry_run:
            if image_path:
                status = "✓" if image_path.exists() else "✗ НЕТ ФАЙЛА"
                mark = f"[фото: {image_path.name} {status}]"
            else:
                mark = ""
            _mark_line = f"\n{mark}" if mark else ""
            print(f"[DRY]\n{message}{_mark_line}\n{'-' * 40}")
            continue

        try:
            attach = None
            # ── Шаг 1: vk_photo из JSON поста — готовый ID или ссылка из альбома ──
            try:
                import re as _re
                _vp = str((h.get("vk_photo") if h else "") or "").strip()
                if _vp:
                    _m = _re.search(r"photo-?\d+_\d+", _vp)
                    if _m:
                        attach = _m.group(0)
                        print(f"  ♻ фото из поля vk_photo: {attach}")
                    else:
                        print(f"  ⚠ vk_photo не распознан: {_vp[:60]}", file=sys.stderr)
            except Exception as _vp_err:
                print(f"  ⚠ vk_photo: {_vp_err}", file=sys.stderr)
            # ── Шаг 2: реюз из photo_map — фото уже в группе → юзер-токен не трогаем ──
            if image_path and not attach:
                try:
                    import json as _json, os as _os
                    _pm_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "photo_map.json")
                    if _os.path.exists(_pm_path):
                        _pm = _json.loads(open(_pm_path, encoding="utf-8").read()).get("map", {})
                        for _k, _v in _pm.items():
                            if _k.startswith("_"):
                                continue
                            if _k in message:
                                attach = _v
                                print(f"  ♻ реюз фото из photo_map: {attach}")
                                break
                except Exception as _pm_err:
                    print(f"  ⚠ photo_map fallback: {_pm_err}", file=sys.stderr)
            if image_path and not attach:
                if not image_path.exists():
                    print(f"  ⚠  файл не найден: {image_path.name} → пост без фото", file=sys.stderr)
                else:
                    try:
                        upload_token = CONFIG.get("user_token") or CONFIG["token"]
                        if "ВСТАВЬ" in str(upload_token) or "ОПЦИОНАЛЬНО" in str(upload_token):
                            print("\nОШИБКА: в config.main.json плейсхолдер вместо user_token/token — загрузка картинки отменена.\n"
                                  "Пост с картинкой не уйдёт. Пути:\n"
                                  "  1) вписать реальный user_token (для загрузки фото в сообщество),\n"
                                  "  2) убрать поле image у поста (текст уйдёт груп-токеном).",
                                  file=sys.stderr)
                            sys.exit(2)
                        cd_until = (load_state().get("photo_cooldown_until") or "")
                        _in_cd = False
                        if cd_until:
                            try:
                                _in_cd = datetime.now() < datetime.fromisoformat(cd_until)
                            except ValueError:
                                _in_cd = False
                        if _in_cd:
                            print(f"  ⏳ юзер-токен на флад-карантине до {cd_until} → пост без фото", file=sys.stderr)
                            attach = None
                        else:
                            attach = upload_photo(upload_token, CONFIG["group_id"], image_path)
                        if not attach:
                            print(f"  ⚠  upload_photo вернул None для {image_path.name} → пост без фото", file=sys.stderr)
                    except Exception as e:
                        print(f"  ⚠  фото не загрузилось ({e}) → пост без фото", file=sys.stderr)
                        msg = str(e)
                        if any(c in msg for c in (" 9:", " 6:")) and ("getWallUploadServer" in msg or "saveWallPhoto" in msg):
                            try:
                                st = load_state()
                                st["photo_cooldown_until"] = (datetime.now() + timedelta(hours=6)).isoformat(timespec="seconds")
                                save_state(st)
                                print(f"  🧊 флад-карантин юзер-токена до {st['photo_cooldown_until']}", file=sys.stderr)
                            except Exception as _se:
                                print(f"  ⚠ карантин не записан: {_se}", file=sys.stderr)
                        attach = None

            if "ВСТАВЬ" in str(CONFIG.get("token", "")):
                print("\nОШИБКА: в config.main.json плейсхолдер вместо токена — пост в VK отменён.\n"
                      "Похоже, файл скопирован из config.example.json, но не заполнен.\n"
                      "\n"
                      "Подставь реальный токен:\n"
                      "  1) с прошлой машины / из хранилища секретов,\n"
                      "  2) GitHub → Settings → Secrets and variables → Actions → VK_CONFIG,\n"
                      "  3) VK API: https://dev.vk.com/method/groups.getToken.\n"
                      "\n"
                      "Для проверки без постинга: poster.py --dry-run (плейсхолдер не мешает).",
                      file=sys.stderr)
                sys.exit(2)
            # ── Fallback: реюз фото из photo_map.json (user-token не нужен) ──
            if image_path and not attach:
                try:
                    import json as _json, os as _os
                    _pm_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "photo_map.json")
                    if _os.path.exists(_pm_path):
                        _pm = _json.loads(open(_pm_path, encoding="utf-8").read()).get("map", {})
                        for _k, _v in _pm.items():
                            if _k.startswith("_"):
                                continue
                            if _k in message:
                                attach = _v
                                print(f"  ♻ реюз фото из photo_map: {attach}")
                                break
                except Exception as _pm_err:
                    print(f"  ⚠ photo_map fallback: {_pm_err}", file=sys.stderr)
            # Если фото ожидалось, но upload провалился (3 retry) —
            # сигналим CI через PHOTO_MISSING, post уйдёт без фото
            if image_path and not attach:
                print("PHOTO_MISSING=1", file=sys.stderr)
            # ── Патч 21-dedupe: гонка страховочных cron-тиков ──
            if key and not dry_run and not test:
                try:
                    _st2 = load_state()
                    if key in _st2.get("posted", []) and not republish:
                        print(f"  ✂ другой тик уже posted: {key} — выходим")
                        continue
                except Exception:
                    pass
            # Барьер 2: анти-дубль — пост с этим заголовком уже на стене?
            _head = message.split("\n")[0].strip()
            if _wall_already_posted(CONFIG["token"], CONFIG["group_id"], _head):
                print(f'SKIP (уже на стене): «{_head[:60]}»')
                if key:
                    state["posted"].append(key)
                    save_state(state)
                continue
            pid = post(CONFIG["token"], CONFIG["group_id"], message, attach)
            print(f"OK post_id={pid}: «{text[:60]}» attach={attach or 'none'}")
            # флаг для сайта: кнопка только у постов, вышедших БЕЗ картинки
            if image_path and not attach:
                _set_photo_flag(text, True)
            elif attach:
                _set_photo_flag(text, False)
            if key:
                state["posted"].append(key)
                save_state(state)
        except Exception as e:
            print(f"FAIL: «{text[:60]}» — {e}", file=sys.stderr)
            _failures.append((text, str(e)))
            continue

    if _failures:
        print(f"\n{len(_failures)} пост(ов) упало:", file=sys.stderr)
        for t, e in _failures:
            print(f"  ✗ {t[:60]} — {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    import argparse
    _ap = argparse.ArgumentParser()
    _ap.add_argument("config", nargs="?", default=None, help="Путь к config (по умолчанию config.main.json)")
    _ap.add_argument("--dry-run", action="store_true")
    _ap.add_argument("--test", action="store_true")
    _ap.add_argument("--force", action="store_true",
                     help="публиковать сейчас, игнорируя post_time (state соблюдается)")
    _ap.add_argument("--republish", action="store_true",
                     help="разрешить повторную публикацию (игнорирует state)")
    _ap.add_argument("--date", dest="override_date", default=None,
                     metavar="YYYY-MM-DD", help="эмулировать славянский день")
    _args = _ap.parse_args()
    main(dry_run=_args.dry_run, test=_args.test, force=_args.force,
         republish=_args.republish, override_date=_args.override_date)
