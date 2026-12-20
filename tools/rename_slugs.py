#!/usr/bin/env python3
# Кириллические карточки → латиница + правка поля slug.
# Сухой прогон: python3 tools/rename_slugs.py
# Боевой:       python3 tools/rename_slugs.py --do
import json, os, re, subprocess, sys

DO = '--do' in sys.argv
DIR = 'content/holidays'

# Многобуквенные — первыми: ё→yo, щ→sch, ц→ts, ч→ch, ш→sh, ю→yu, я→ya, ж→zh
MAP = {'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'yo','ж':'zh','з':'z',
       'и':'i','й':'y','к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r',
       'с':'s','т':'t','у':'u','ф':'f','х':'h','ц':'ts','ч':'ch','ш':'sh',
       'щ':'sch','ъ':'','ы':'y','ь':'','э':'e','ю':'yu','я':'ya',
       'ѣ':'e','і':'i','ꙗ':'ya'}

# Имена, где механика даёт мусор — задаём вручную
EXCEPT = {
    'д-нь-ра-м-ха-инта.json':            'den-ra-m-ha-inta',
    'день-великого-знания-д-нь-ведъ.json': 'den-velikogo-znaniya-den-ved',
    'любом-ръ-день-свадебъ.json':        'lyubomir-den-svadeb',
}

def translit(stem):
    s = ''.join(MAP.get(ch, ch) for ch in stem)
    return re.sub(r'-{2,}', '-', s).strip('-')

plan = []
for f in sorted(os.listdir(DIR)):
    if not f.endswith('.json') or f.startswith('den-dnya-'):
        continue
    if re.fullmatch(r'[a-z0-9-]+\.json', f):
        continue  # уже латиница
    old = f[:-5]
    plan.append((old, EXCEPT.get(f, translit(old))))

# Контроль коллизий: два разных файла не должны получить одно имя
seen = {}
for old, new in plan:
    seen.setdefault(new, []).append(old)
clash = {n: o for n, o in seen.items() if len(o) > 1}
if clash:
    print('!! КОЛЛИЗИИ — добавьте их в EXCEPT:')
    for n, olds in clash.items():
        print('   ', n, '<-', olds)
    sys.exit(1)

print(f'План: {len(plan)} файлов\n')
for old, new in plan:
    print(f'  {old}.json -> {new}.json')

if not DO:
    print('\n— сухой прогон. Боевой: python3 tools/rename_slugs.py --do')
    sys.exit(0)

for old, new in plan:
    path = os.path.join(DIR, old + '.json')
    text = open(path, encoding='utf-8').read()
    patched = re.sub(r'("slug"\s*:\s*")' + re.escape(old) + r'"',
                     r'\g<1>' + new + '"', text, count=1)
    if patched == text:
        print(f'⚠ slug не найден в {old}.json — переименовываю файл, поле не тронуто')
    else:
        open(path, 'w', encoding='utf-8').write(patched)
    subprocess.run(['git', 'mv', path, os.path.join(DIR, new + '.json')], check=True)
    r = subprocess.run(['grep', '-rl', old, '.', '--exclude-dir=.git',
                        '--exclude-dir=_site'], capture_output=True, text=True)
    if r.stdout.strip():
        print(f'⚠ старый slug "{old}" упоминается в: {r.stdout.strip()}')

print('\nГотово. Дальше: git add -A && git commit …')
