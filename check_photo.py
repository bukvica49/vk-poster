#!/usr/bin/env python3
# проверка одной карточки: python3 check_photo.py den-vozrozhdeniya-tarha
import json, re, sys, urllib.parse, pathlib, urllib.request
name = sys.argv[1] if len(sys.argv) > 1 else ''
for f in pathlib.Path('content/holidays').glob('*.json'):
    if name not in f.stem: continue
    d = json.loads(f.read_text(encoding='utf-8'))
    v = str(d.get('vk_photo') or '').strip()
    if not v: print('vk_photo не вписан'); break
    m = re.search(r'photo(-?\d+)_(\d+)', v)
    if not m: print('ID не похож на photo-..._:'); print(v); break
    owner, pid = m.group(1), m.group(2)
    if owner != '-200796423':
        print(f'ЧУЖОЙ владелец: photo{owner}_{pid} — фото не из группы, заменяй на photo-200796423_...'); break
    q = urllib.parse.urlencode({'owner_id':'-200796423','photos':f'-200796423_{pid}',
        'access_token':json.load(open('config.main.json'))['user_token'],'v':'5.199'})
    r = json.loads(urllib.request.urlopen('https://api.vk.com/method/photos.getById', q.encode(), timeout=15).read())
    if 'error' in r: print('VK говорит: фото не найдено (не залито или удалено)'); break
    url = (r['response'][0].get('sizes') or [{}])[-1].get('url')
    print('фото живое, URL есть — картинка должна показываться:', (url or '')[:60])
