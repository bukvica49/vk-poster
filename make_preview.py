# Генерирует _site/index.html — превью следующих постов.
import time
import json, os, shutil, subprocess
from datetime import date, timedelta
from pathlib import Path
from slavic_auto import build_info
import slavic_calendar
from md_render import md_to_html, vk_to_html

HERE = Path(__file__).parent
HOLIDAYS = HERE / 'holidays.json'

HOLIDAYS_DIR = HERE / 'content' / 'holidays'

def load_holidays():
    """Праздники из content/holidays/*.json (fallback: holidays.json)."""
    if HOLIDAYS_DIR.is_dir():
        items = []
        for f in HOLIDAYS_DIR.glob('*.json'):
            try:
                _d = json.loads(f.read_text(encoding='utf-8'))
                _d['_filename'] = f.stem
                items.append(_d)
            except Exception as e:
                print(f'warn: {f.name}: {e}')
        if items:
            items.sort(key=lambda x: (x.get('date', 'ZZ'), x.get('text', '')))
            return items
    if HOLIDAYS.exists():
        return json.loads(HOLIDAYS.read_text(encoding='utf-8'))['holidays']
    return []

IMAGES = HERE / 'images'

def _load_vk_maps():
    import re as _re
    vp_map, purls = {}, {}
    try:
        purls = (json.loads((HERE / "photo_urls.json").read_text(encoding="utf-8")).get("urls") or {})
    except Exception:
        pass
    try:
        for _jf in (HERE / "content" / "holidays").glob("*.json"):
            _d = json.loads(_jf.read_text(encoding="utf-8"))
            _m = _re.search(r"photo-?\d+_\d+", str(_d.get("vk_photo") or ""))
            if _m and _d.get("slug"):
                vp_map[_d["slug"]] = _m.group(0)
    except Exception:
        pass
    return vp_map, purls
VP_MAP, PURLS = _load_vk_maps()
OUT = HERE / '_site'

def repo_full_name():
    env = os.environ.get('GITHUB_REPOSITORY')
    if env: return env
    try:
        url = subprocess.check_output(['git', 'config', '--get', 'remote.origin.url'],
            cwd=str(HERE), stderr=subprocess.DEVNULL).decode().strip()
        url = url.removesuffix('.git').rstrip('/')
        if url.startswith('git@'): return url.split(':', 1)[1]
        return '/'.join(url.split('/')[-2:])
    except Exception:
        return 'CHANGEME/CHANGEME'

def next_occurrence(m, d, today):
    cand = date(today.year, m, d)
    return cand if cand >= today else date(today.year + 1, m, d)

def build():
    try:
        _cfg = json.loads((HERE / 'config.main.json').read_text(encoding='utf-8'))
    except Exception:
        _cfg = {}
    add_krug = _cfg.get('add_krug', True)
    OUT.mkdir(exist_ok=True)
    img_out = OUT / 'images'
    if img_out.exists(): shutil.rmtree(img_out)
    img_out.mkdir(parents=True, exist_ok=True)
    # favicon
    fav = HERE / 'favicon.svg'
    if fav.is_file(): shutil.copy2(fav, OUT / 'favicon.svg')
    _app = HERE / 'web' / 'app.js'
    if _app.is_file():
        shutil.copy2(_app, OUT / 'app.js')
        APP_V = time.strftime('%Y%m%d%H%M')
        print('✅ _site/app.js скопирован')
    # Собрать _site/config.js из config/editor/*.json
    _cfg_dir = HERE / 'config' / 'editor'
    if _cfg_dir.is_dir():
        import json as _json
        _cfg = {}
        for _n in ('emoji', 'symbols', 'yat', 'slav_b', 'format'):
            _f = _cfg_dir / (_n + '.json')
            if _f.is_file():
                try:
                    _cfg[_n] = _json.loads(_f.read_text('utf-8'))
                except Exception as _e:
                    print('⚠ config/editor/' + _n + '.json: ' + str(_e))
        (OUT / 'config.js').write_text(
            'window.VP_CONFIG = ' + _json.dumps(_cfg, ensure_ascii=False) + ';\n',
            'utf-8',
        )
        print(f'✅ _site/config.js сгенерирован ({len(_cfg)} секций: ' + ', '.join(_cfg.keys()) + ')')
    if IMAGES.exists():
        for p in IMAGES.glob('*'):
            if p.is_file(): shutil.copy2(p, img_out / p.name)

    data = {'holidays': load_holidays()}
    # fix P1: KRAT, не UTC (GH Actions работает в UTC, а слав. дни живут в KRAT)
    import slavic_calendar
    today_civil = slavic_calendar.today_krat()
    state_path = HERE / 'state-200796423.json'
    posted = set()
    if state_path.is_file():
        try: posted = set(json.loads(state_path.read_text(encoding='utf-8'))['posted'])
        except Exception: pass
    repo = repo_full_name()
    edit_url = f'https://github.com/{repo}/edit/main/holidays.json'
    upload_url = f'https://github.com/{repo}/upload/main/images'

    rows = []
    for h in data['holidays']:
        # Perpetual: постоянный день по slavic, fallback на frozen MM-DD
        occ = slavic_calendar.holiday_date(h, today_civil.year)
        if occ is None or occ < today_civil:
            occ_next = slavic_calendar.holiday_date(h, today_civil.year + 1)
            if occ_next is not None:
                occ = occ_next
        if occ is None:
            if h.get('daily'):
                continue  # daily-посты (дни недели) — не карточки сайта
            m, dd = map(int, h['date'].split('-'))
            occ = next_occurrence(m, dd, today_civil)
        # fix: если выпуск уже опубликован — переключаемся на след. год
        if f"{occ.isoformat()}|{h['text']}" in posted:
            nxt = slavic_calendar.holiday_date(h, occ.year + 1)
            if nxt is None:
                try:
                    nxt = date(occ.year + 1, occ.month, occ.day)
                except ValueError:  # 29 фев
                    nxt = date(occ.year + 1, occ.month, occ.day - 1)
            occ = nxt
        _is_ch = bool(h.get('chertog'))
        _block, _range_to = (None, None)
        if _is_ch:
            try:
                from slavic_auto import chertog_block_for
                _block, _range_to = chertog_block_for(h, occ)
            except Exception:
                _block, _range_to = None, None
        try:
            from slavic_calendar import post_slavic_date
            _auto = build_info(post_slavic_date(occ, h.get('post_time') or '19:00'), chertog=_is_ch)
        except Exception:
            _auto = []
        _manual = h.get('info') or []
        if isinstance(_manual, str):
            _manual = [_manual]
        info = _auto + [s.strip() for s in _manual if s.strip()]
        img_name = None
        if h.get('image'):
            p = HERE / h['image'].lstrip('/')
            if p.is_file(): img_name = p.name
        fire_civil = occ  # fire в тот же день 18:00
        _pt = h.get('post_time') or '18:00'
        if _is_ch and _pt < '18:00':
            fire_civil = occ + timedelta(days=1)  # слот до 18:00: отправка на след. утро (Змей 04:30)
        key = f"{occ.isoformat()}|{h['text']}"
        rows.append({'occ': occ, 'fire_civil': fire_civil,
                     'delta': (fire_civil - today_civil).days,
                     'text': h['text'], 'info': info, 'info_md': h.get('info_md'), 'text_md': h.get('text_md'), 'img': img_name,
                     'slavic': slavic_calendar.header_full(occ, add_smzh=add_krug,
                                                          range_to=_range_to, chertog_block=_block),
                     'posted': key in posted, 'slug': h.get('slug') or '',
                     'photo_failed': bool(h.get('photo_failed')),
                     'defer_until': h.get('defer_until') or '',
                     'filename': h.get('_filename', ''),
                     'post_time': h.get('post_time') or '18:00'})
    import datetime as _dtmod
    _today_iso = _dtmod.date.today().isoformat()
    rows.sort(key=lambda r: r['occ'])
    def card_edit_url(slug):
        """Глубокая ссылка PagesCMS на запись (рабочий формат: /github/.../collection/.../entry/...)."""
        import urllib.parse as _up
        base = "https://app.pagescms.org/github/bukvica49/vk-poster/main"
        if not slug:
            return base + "/collection/holidays"
        p = _up.quote("content/holidays/" + slug + ".json", safe="/")
        return base + "/collection/holidays/entry/" + p

    def build_post_parts(r):
        """(голова, тело) поста, который poster.py отправит в VK."""
        head = []
        if r.get("slavic"):
            head.append(r["slavic"])
        if r.get("info"):
            head.append(chr(10).join(r["info"]))
        md = r.get("text_md") or ""
        try:
            from md_to_vk import md_to_vk as _md_to_vk
            body = _md_to_vk(md) if md else r["text"]
        except Exception:
            body = md if md else r["text"]
        return head, body
    # ── Дни недели: встроить 9 карточек в общий rows (очередь будущих выходов) ──
    def _add_week_rows():
        import slavic_calendar as _sc
        from datetime import datetime as _dt, time as _time
        from zoneinfo import ZoneInfo as _ZI
        _now_krat = _dt.now(_ZI("Asia/Krasnoyarsk"))
        _fire = _time(19, 0)
        _taken = set(posted)
        try:
            _taken |= set(json.loads(state_path.read_text(encoding='utf-8')).get('scheduled', {}).keys())
        except Exception:
            pass
        _start = today_civil
        if _now_krat.timetz().replace(tzinfo=None) >= _fire:
            _start = today_civil + timedelta(days=1)   # слот 19:00 сегодня уже прошёл
        for n in range(9):
            jf = HERE / f"content/holidays/den-dnya-{n}.json"
            if not jf.is_file():
                continue
            try:
                _d = json.loads(jf.read_text(encoding="utf-8"))
            except Exception as _e:
                print(f"warn: {jf.name}: {_e}")
                continue
            _wi = n
            # ближайший грядущий слот, где слав. день недели == _wi
            _day = _start
            for _ in range(60):
                if _sc.krugолет(_day)[3] == _wi % 9:   # окно 18:00 D → 18:00 D+1 = день krugолет(D)[3]
                    if any(k.startswith(_day.isoformat() + '|') and 'буквица' in k for k in _taken):
                        _day += timedelta(days=9)   # слот уже в отложке/опубликован — следующий выход через 9 дней
                        continue
                    break
                _day += timedelta(days=1)
            _key = f"{_day.isoformat()}|{_d['text']}"
            _img_out2 = OUT / "images"
            _img_out2.mkdir(parents=True, exist_ok=True)
            # image из JSON (может быть .png), fallback на старый .jpg
            _jf = HERE / f"content/holidays/den-dnya-{_wi}.json"
            try:
                _p = HERE / json.load(open(_jf, encoding="utf-8")).get("image").lstrip("/")
                img = _p.name if _p.is_file() else f"den-dnya-{_wi}.jpg"
            except Exception:
                img = f"den-dnya-{_wi}.jpg"
            _src_img = None
            for _c in (HERE / "images" / img, HERE / img, HERE / "images/Дни_недели" / img,
                       HERE / "images/Дни_недели" / ("d_p_inglyn.jpg" if _wi == 0 else img)):
                if _c.is_file():
                    _src_img = _c
                    break
            if _src_img:
                shutil.copy2(_src_img, _img_out2 / img)
            try:
                from slavic_calendar import post_slavic_date
                _auto_w = build_info(post_slavic_date(_day, _d.get('post_time') or '19:00'))
            except Exception:
                _auto_w = []
            rows.append({
                'text': _d['text'], 'text_md': _d.get('text_md') or _d.get('text') or '',
                'info': _auto_w, 'info_md': _d.get('info') or '',
                'img': img if _src_img else None,
                'slavic': _sc.header_full(_day, add_smzh=add_krug),
                'posted': _key in posted, 'slug': _d.get('slug') or f'_day{_wi}',
                'filename': _d.get('slug') or '',
                'post_time': _d.get('post_time') or '19:00',
                'occ': _day, 'fire_civil': _day, 'delta': (_day - today_civil).days,
                'week': True})
    _add_week_rows()
    rows.sort(key=lambda r: (r["occ"], r.get("post_time") or "19:00"))
    posts_map = {}
    posts_parts = {}
    for _i, _r in enumerate(rows):
        _k = _r.get("slug") or f"_idx{_i}"
        _h, _b = build_post_parts(_r)
        posts_parts[_k] = (_h, _b)
        posts_map[_k] = (chr(10).join(_h) + chr(10) * 2 + _b) if _h else _b
    posts_json = json.dumps(posts_map, ensure_ascii=False).replace("</", "<\\/")

    _warn = [x for x in rows if x.get("info_md") and not x.get("text_md")]
    if _warn:
        print(f"warn: {len(_warn)} prazdnikov s info_md no bez text_md (preview != poster)")


    cards = []
    for _idx, r in enumerate(rows):
        _key = r.get('slug') or f'_idx{_idx}'
        _t = str(r.get('post_time') or '18:00').replace('-', ':')
        when = r['fire_civil'].strftime('%d.%m.%Y') + ' ' + _t
        delta = ('сегодня' if r['delta'] == 0 else 'завтра' if r['delta'] == 1
                 else f"через {r['delta']} дн." if r['delta'] > 0 else 'прошло')
        # fix: badge всегда ⏳ (пост опубликован → карточка уже внизу на след. год)
        badge = '<span style="background:#e5e7eb;color:#666;padding:2px 8px;border-radius:4px;font-size:12px">⏳ ожидает</span>'
        _vp = (VP_MAP.get(r.get('slug') or '') or '')
        _vurl = (PURLS.get(_vp, '') if _vp else '')
        if _vurl:
            img_html = (f'<img src="{_vurl}" alt="">'
                        '<div style="font-size:11px;color:#4a8;margin-top:4px">'
                        '🔗 фото со стены</div>')
        elif _vp:
            img_html = ('<div style="border:1px dashed #c9a227;background:#fdf6e3;color:#8a6d1a;'
                        'padding:18px 10px;border-radius:8px;text-align:center;font-size:13px">'
                        '⏳ фото — после выхода поста</div>')
        elif r['img']:
            img_html = (f'<img src="images/{r["img"]}" alt="">'
                        '<div style="font-size:11px;color:#999;margin-top:4px">'
                        '✏️ vk_photo не вписан</div>')
        else:
            img_html = '<div class="no-img">нет фото</div>'
        _ph, _pb = posts_parts.get(_key, ([], ''))
        info_html = ''
        if _ph:
            info_html += '<div class="vk-head">' + vk_to_html(chr(10).join(_ph)) + '</div>'
        if _pb:
            info_html += '<div class="vk-post">' + vk_to_html(_pb) + '</div>'
        defer_btn = ('' if not r.get('photo_failed') else
            '<a class="btn-defer" href="https://github.com/bukvica49/vk-poster/issues/new?title=bump:'
            + (r.get('slug') or '') + '&body=auto+defer" target="_blank" rel="noopener" '
            + 'title="Отложить на след. год">⏭</a>')
        cards.append(f'''
    <div class="card">
      <div class="head"><div>{badge} <span class="when">{when}</span> <span class="in">{delta}</span></div>
        <div class="card-actions card-actions-inline">
          {defer_btn}
          <a class="btn-edit" href="{card_edit_url(r.get('filename', ''))}" target="_blank" rel="noopener" title="Редактировать">✏️</a>
          <button class="btn-copy" data-slug="{_key}" onclick="copyPost(this)" title="Скопировать текст для VK">📋</button>
        </div>
      </div>
      <div class="body"><div class="img">{img_html}</div>
      <div class="meta"><h2>{r['text']}</h2>{info_html}</div></div>
    </div>''')


    css_extra = '''
 .card { position: relative; }
 .head { position: static; padding-right: 84px; }
 .card-actions { position: absolute; top: 8px; right: 8px; display: inline-flex; gap: 6px; z-index: 3; margin: 0; padding: 0; }
 .card-actions a, .card-actions button { width: 32px; height: 32px; padding: 0; font-size: 16px; line-height: 1; border-radius: 7px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; transition: all .15s; border: 1px solid #d4c4a8; background: #f8f2e6; font-family: inherit; text-decoration: none; }
 .card-actions a:hover, .card-actions button:hover { transform: translateY(-1px); box-shadow: 0 2px 6px rgba(0,0,0,.15); }
 .btn-edit { color: #4a2a6a; }
 .btn-edit:hover { background: #e8dcc4; }
 .btn-copy { color: #2a3a4a; }
 .btn-copy:hover { background: #d8e4ee; }
 .btn-copy.copied { background: #4a7a4a; border-color: #4a7a4a; }
'''

    js_extra = '''
<script type="application/json" id="posts-data">__POSTS_JSON__</script>
<script>
function copyPost(btn) {
  var slug = btn.getAttribute('data-slug');
  var dataEl = document.getElementById('posts-data');
  if (!dataEl) { alert('Net dannych posta'); return; }
  var data;
  try { data = JSON.parse(dataEl.textContent); }
  catch (e) { alert('Oshibka chteniya: ' + e); return; }
  var txt = data[slug];
  if (!txt) { alert('Tekst dlya slug=' + slug + ' ne nayden'); return; }
  function ok() {
    var orig = btn.textContent;
    btn.textContent = '\u2705';
    btn.classList.add('copied');
    setTimeout(function() { btn.textContent = orig; btn.classList.remove('copied'); }, 1800);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(ok).catch(function(e) { alert('Oshibka: ' + e); });
  } else {
    var ta = document.createElement('textarea');
    ta.value = txt; ta.style.position = 'fixed'; ta.style.left = '-9999px';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); ok(); }
    catch (e) { alert('Kopirovanie ne podderzhivaetsya'); }
    document.body.removeChild(ta);
  }
}
</script>
'''
    js_extra = js_extra.replace('__POSTS_JSON__', posts_json)


    html = f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>VK Poster — превью</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
 body{{font-family:system-ui,sans-serif;max-width:1000px;margin:0 auto;padding:20px;background:#f5f5f7;color:#111}}
 .toolbar{{background:#fff;border-radius:10px;padding:14px 16px;margin-bottom:16px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}}
 .toolbar a{{background:#2563eb;color:#fff;padding:8px 12px;border-radius:6px;text-decoration:none;font-size:13px}}
 .toolbar a.secondary{{background:#6b7280;margin-left:6px}}
 .card{{background:#fff;border-radius:10px;padding:16px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}
 .head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:8px}}
 .when{{font-weight:600}} .in{{color:#888;font-size:13px;margin-left:6px}}
 .body{{display:grid;grid-template-columns:160px 1fr;gap:16px}}
 .img img{{width:160px;height:160px;object-fit:cover;border-radius:8px}}
 .no-img{{width:160px;height:160px;background:#eee;border-radius:8px;display:flex;align-items:center;justify-content:center;color:#999;font-size:12px}}
 h2{{margin:0 0 8px;font-size:16px}} ul{{margin:0;padding-left:16px;font-size:13px;line-height:1.7}}
 .slavic{{margin:6px 0 10px;font-size:13px;color:#4a5568;font-style:italic;padding:4px 10px;background:#edf2f7;border-radius:4px;display:inline-block;white-space:pre-wrap}}
 @media(max-width:600px){{.body{{grid-template-columns:1fr}}.img img,.no-img{{width:100%;height:auto;max-height:280px}}}}

.info-md {{ font-size: 0.94em; line-height: 1.55; }}
.info-md h1, .info-md h2, .info-md h3 {{ margin: 12px 0 6px; line-height: 1.25; color: #2d1a4d; }}
.info-md h1 {{ font-size: 1.4em; }}
.info-md h2 {{ font-size: 1.25em; }}
.info-md h3 {{ font-size: 1.1em; }}
.info-md p  {{ margin: 8px 0; }}
.info-md ul, .info-md ol {{ margin: 8px 0 8px 22px; padding: 0; }}
.info-md li {{ margin: 3px 0; }}
.info-md blockquote {{ border-left: 3px solid #b59; margin: 10px 0; padding: 4px 12px; color: #555; font-style: italic; }}
.info-md a {{ color: #6a3d9a; text-decoration: underline; }}
.info-md a:hover {{ color: #b06; }}
.info-md img {{ max-width: 100%; border-radius: 6px; margin: 8px 0; }}
.info-md code {{ background: #f0eef3; padding: 1px 5px; border-radius: 3px; font-size: 0.92em; color: #a30; }}
.info-md hr {{ border: none; border-top: 1px solid #ddd; margin: 12px 0; }}
 .vk-head {{ background:#f0f2f5;border-radius:8px;padding:8px 12px;margin:0 0 10px;font-size:13px;line-height:1.5;color:#333 }}
 .vk-head p {{ margin:0 }}
 .vk-post {{ font-size:14px;line-height:1.55 }}
 .vk-post p {{ margin:10px 0 }}
 .vk-post ul {{ list-style:none;margin:8px 0;padding-left:6px }}
 .vk-post li {{ margin:2px 0 }}
 .vk-post hr {{ border:none;border-top:1px solid #ccc;margin:12px 0 }}
 .vk-post .vk-tag {{ color:#2a5885 }}
{css_extra}</style></head><body><h1>📅 VK Poster</h1>
<div class="toolbar"><span>{len(rows)} праздников · {today_civil.strftime('%d.%m.%Y')}</span>
<div><a href="https://app.pagescms.org/github/bukvica49/vk-poster/main/collection/holidays" target="_blank" rel="noopener">📅 Праздники</a><a class="secondary" href="https://app.pagescms.org/github/bukvica49/vk-poster/main/file/chertogs" target="_blank" rel="noopener">🕯 Чертоги</a><a class="secondary" href="https://app.pagescms.org/github/bukvica49/vk-poster/main/file/krugolyety" target="_blank" rel="noopener">🌀 Круголеты</a><a class="secondary" href="https://app.pagescms.org/github/bukvica49/vk-poster/main/collection/holidays/new" target="_blank" rel="noopener" title="Добавить новый праздник">➕ Новый</a></div></div>
{''.join(cards)}{js_extra}<script src="config.js"></script><script src="app.js?v={APP_V}" defer></script></body></html>'''
    (OUT / 'index.html').write_text(html, encoding='utf-8')
    print(f'✅ _site/index.html — {len(rows)} постов')

if __name__ == '__main__':
    build()

# ── editor.html bootstrap (пуленепробиваемый попап) ──
try:
    from pathlib import Path as _VPP
    import shutil as _VPs
    _vpsrc = _VPP('web/editor.html')
    _vpdst = _VPP('_site/editor.html')
    if _vpsrc.exists():
        _vpdst.parent.mkdir(parents=True, exist_ok=True)
        _VPs.copy(str(_vpsrc), str(_vpdst))
        print('✅ _site/editor.html скопирован')
    else:
        print('⚠ web/editor.html отсутствует')
except Exception as _vpe:
    print('⚠ editor.html:', _vpe)
