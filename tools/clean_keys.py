#!/usr/bin/env python3
"""Чистка ключей state после ручного удаления поста из отложки ВК.

Сухой прогон (только показать):
  python3 tools/clean_keys.py 2026-12-01

Боевой (спросит подтверждение, потом commit + push):
  python3 tools/clean_keys.py 2026-12-01 --do --text "Нєдѣлꙗ"

В CI (без вопроса, из GitHub Actions):
  python3 tools/clean_keys.py 2026-12-01 --do --yes
"""
import sys, json, glob, subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

def main():
    args = sys.argv[1:]
    yes = "--yes" in args
    args = [a for a in args if a != "--yes"]
    do = "--do" in args
    args = [a for a in args if a != "--do"]
    text_filter = ""
    if "--text" in args:
        i = args.index("--text")
        text_filter = args[i + 1]
        del args[i:i + 2]
    date = args[0] if args else None
    if not date:
        sys.exit("Укажи дату: python3 tools/clean_keys.py 2026-12-01 [--do] [--text ...]")

    for f in sorted(glob.glob(str(REPO / "state-*.json"))):
        st = json.load(open(f, encoding="utf-8"))
        sch = st.get("scheduled", {})
        pos = st.get("posted", [])

        hit_sch = [k for k in sch if k.startswith(date + "|")
                   and (not text_filter or text_filter in k)]
        hit_pos = [k for k in pos if k.startswith(date + "|")
                   and (not text_filter or text_filter in k)]

        print(f"\nФайл: {Path(f).name}")
        print(f"  scheduled: {len(hit_sch)}")
        for k in hit_sch: print(f"    - {k}")
        print(f"  posted:    {len(hit_pos)}")
        for k in hit_pos: print(f"    - {k}")

        if not hit_sch and not hit_pos:
            print("  (ничего не найдено — чистить нечего)")
            continue
        if not do:
            print("  → это сухой прогон. Для чистки добавь --do")
            continue

        if not yes:
            ans = input(f"\nВычистить {len(hit_sch) + len(hit_pos)} ключ. из {Path(f).name}? [y/N] ")
            if ans.strip().lower() != "y":
                print("Отменено.")
                continue

        for k in hit_sch: sch.pop(k, None)
        st["posted"] = sorted(k for k in pos if k not in set(hit_pos))
        json.dump(st, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("  state обновлён.")

        subprocess.run(["git", "add", f], cwd=REPO, check=True)
        r = subprocess.run(["git", "commit", "-m",
                            f"state: чистка ключей {date} (после ручного удаления поста)"],
                           cwd=REPO, capture_output=True, text=True)
        if r.returncode == 0:
            subprocess.run(["git", "push"], cwd=REPO, check=True)
            print("  → закоммичено и запушено. Прогон дёрнется сам и долит день.")
        else:
            print("  (коммитить нечего — уже чисто)")

if __name__ == "__main__":
    main()
