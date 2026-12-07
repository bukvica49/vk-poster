# -*- coding: utf-8 -*-
"""Вычисление зимнего солнцестояния и подстановка дат в шаблоны постов."""
import datetime

MSK = 3  # московский часовой пояс, UTC+3

def solstice_utc(year):
    try:
        import ephem
        d = ephem.next_solstice(f"{year}/11/1")
        return datetime.datetime.strptime(
            str(d), "%Y/%m/%d %H:%M:%S"
        ).replace(tzinfo=datetime.timezone.utc)
    except Exception:
        # формула Ж. Меeуса (Astronomical Algorithms, табл. 27.A)
        Y = (year - 2000) / 1000
        jde = (2451900.05952 + 365242.74049*Y - 0.06223*Y**2
               - 0.00823*Y**3 + 0.00032*Y**4)
        jd_utc = jde - 69.0 / 86400.0
        base = datetime.datetime(2000, 1, 1, 12, 0, 0)
        return base + datetime.timedelta(days=jd_utc - 2451545.0)

def kolyada_dates(year):
    sol_msk = solstice_utc(year) + datetime.timedelta(hours=MSK)
    return {
        "{SOL_DATE}":  f"{sol_msk.day} декабря",
        "{TIME_MSK}":  sol_msk.strftime("%H:%M"),
        "{NEXT_DATE}": f"{(sol_msk + datetime.timedelta(days=1)).day} декабря",
    }

def render_text(text, when=None):
    """Подставляет {SOL_DATE}/{TIME_MSK}/{NEXT_DATE} для года публикации."""
    if when is None:
        when = datetime.datetime.now()
    for marker, value in kolyada_dates(when.year).items():
        text = text.replace(marker, value)
    return text
