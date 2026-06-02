"""
FIFA World Ranking Scraper
==========================
Usa el endpoint real de la API de FIFA descubierto via análisis de red:
  https://api.fifa.com/api/v3/fifarankings/rankings/rankingsbyschedule
                            ?rankingScheduleId=<id>&language=en

Filtra los equipos que participaron en los Mundiales 2018, 2022 y 2026.
Guarda los datos en un CSV con el formato extendido requerido.

Uso:
    pip install requests
    python fifa_ranking_scraper.py
    python fifa_ranking_scraper.py -o output.csv
    python fifa_ranking_scraper.py --start 2022 --end 2026
"""

import csv
import json
import re
import sys
import time
from collections import defaultdict
from datetime import datetime

import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

RANKING_PAGE_URL = "https://www.fifa.com/fifa-world-ranking/men"
FIFA_API_URL = (
    "https://api.fifa.com/api/v3/fifarankings/rankings/rankingsbyschedule"
)

YEAR_START  = 2018
YEAR_END    = 2026
OUTPUT_FILE = "fifa_world_cup_rankings.csv"
REQUEST_DELAY = 0.6   # segundos entre requests

# ---------------------------------------------------------------------------
# Equipos clasificados a cada Mundial
# ---------------------------------------------------------------------------

WC_2018 = {
    "Russia","Saudi Arabia","Egypt","Uruguay","Portugal","Spain","Morocco",
    "Iran","France","Australia","Peru","Denmark","Argentina","Iceland",
    "Croatia","Nigeria","Brazil","Switzerland","Costa Rica","Serbia",
    "Germany","Mexico","Sweden","Korea Republic","Belgium","Panama",
    "Tunisia","England","Poland","Senegal","Colombia","Japan",
}
WC_2022 = {
    "Qatar","Ecuador","Senegal","Netherlands","England","Iran","United States",
    "Wales","Argentina","Saudi Arabia","Mexico","Poland","France","Australia",
    "Denmark","Tunisia","Spain","Costa Rica","Germany","Japan","Belgium",
    "Canada","Morocco","Croatia","Brazil","Serbia","Switzerland","Cameroon",
    "Portugal","Ghana","Uruguay","Korea Republic",
}
WC_2026 = {
    "Argentina","Brazil","Colombia","Uruguay","Ecuador","Venezuela","Paraguay",
    "Chile","United States","Mexico","Canada","Honduras","Panama",
    "El Salvador","Costa Rica","Jamaica","Guatemala","Trinidad and Tobago",
    "France","Spain","Portugal","England","Germany","Netherlands","Belgium",
    "Italy","Switzerland","Croatia","Denmark","Austria","Turkey","Serbia",
    "Czech Republic","Greece","Scotland","Hungary","Slovakia","Ukraine",
    "Morocco","Senegal","Egypt","South Africa","Ivory Coast","DR Congo",
    "Tunisia","Nigeria","Mali","Cameroon","Japan","Korea Republic",
    "Australia","Iran","Saudi Arabia","Uzbekistan","Qatar","New Zealand",
}

ALL_WC_TEAMS = WC_2018 | WC_2022 | WC_2026

# Mapa FIFA code → nombre canónico
FIFA_CODE_TO_CANONICAL = {
    "USA": "United States", "KOR": "Korea Republic",
    "IRN": "Iran",          "CIV": "Ivory Coast",
    "COD": "DR Congo",      "CZE": "Czech Republic",
    "TRI": "Trinidad and Tobago", "KSA": "Saudi Arabia",
    "NZL": "New Zealand",   "TUR": "Turkey",
    "WAL": "Wales",         "SCO": "Scotland",
    "ENG": "England",       "NIR": "Northern Ireland",
}

# Acrónimos para el CSV
ACRONYM_MAP = {
    "United States": "USA",   "Korea Republic": "KOR",
    "Iran": "IRN",            "Ivory Coast": "CIV",
    "DR Congo": "COD",        "Czech Republic": "CZE",
    "Trinidad and Tobago": "TRI", "Saudi Arabia": "KSA",
    "New Zealand": "NZL",     "Turkey": "TUR",
    "Wales": "WAL",           "Scotland": "SCO",
}

# ---------------------------------------------------------------------------
# HTTP session
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.fifa.com/",
    "Origin":  "https://www.fifa.com",
})

# ---------------------------------------------------------------------------
# Lógica de Fechas e Identificadores
# ---------------------------------------------------------------------------

def get_all_date_ids() -> list[dict]:
    print("🔍  Obteniendo fechas disponibles de FIFA…")
    resp = SESSION.get(RANKING_PAGE_URL, timeout=20)
    resp.raise_for_status()

    match = re.search(
        r'<script[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        resp.text, re.S
    )
    if not match:
        raise RuntimeError("No se encontró __NEXT_DATA__ en la página")

    page_data = json.loads(match.group(1))

    try:
        dates_raw = (
            page_data["props"]["pageProps"]["pageData"]["ranking"]["dates"]
        )
    except KeyError:
        dates_raw = _find_key(page_data, "dates")
        if not dates_raw:
            raise RuntimeError("No se encontró la lista de fechas")

    flat = []
    for item in dates_raw:
        if isinstance(item, dict) and "year" in item and "dates" in item:
            for d in item["dates"]:
                d["_year"] = int(item["year"])
                flat.append(d)
        else:
            flat.append(item)

    print(f"   Encontrados {len(flat)} snapshots en total.")
    return flat


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for item in obj:
            r = _find_key(item, key)
            if r is not None:
                return r
    return None

def _parse_date(raw: str) -> datetime | None:
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%d", "%d %b %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt)
        except ValueError:
            continue
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def semester(dt: datetime) -> str:
    return "H1" if dt.month <= 6 else "H2"


def filter_and_sample(dates: list[dict]) -> list[dict]:
    buckets: dict[tuple, list] = defaultdict(list)
    for d in dates:
        year = d.get("_year")
        raw  = d.get("matchWindowEndDate") or d.get("iso", "")
        dt   = _parse_date(str(raw)) if raw else None
        if dt is None and year:
            dt = datetime(int(year), 7, 1)
        if dt is None:
            continue
        if not (YEAR_START <= dt.year <= YEAR_END):
            continue
        d["_dt"] = dt
        buckets[(dt.year, semester(dt))].append(d)

    selected = []
    for (year, sem), group in sorted(buckets.items()):
        target = 4 if sem == "H1" else 10
        best = min(group, key=lambda d: abs(d["_dt"].month - target))
        selected.append(best)

    print(f"   Seleccionados {len(selected)} snapshots ({YEAR_START}–{YEAR_END}).")
    return selected

# ---------------------------------------------------------------------------
# Llamadas API y parseo
# ---------------------------------------------------------------------------

def fetch_rankings(date_id: str) -> list[dict]:
    params = {"rankingScheduleId": date_id, "language": "en"}
    resp = SESSION.get(FIFA_API_URL, params=params, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    return data.get("Results") or data.get("results") or []


def team_name_from_entry(entry: dict) -> str:
    team_names = entry.get("TeamName") or []
    for locale_pref in ("en-GB", "en", ""):
        for item in team_names:
            if not locale_pref or item.get("Locale", "").startswith(locale_pref):
                name = item.get("Description", "").strip()
                if name:
                    return name
    return entry.get("TeamName", "") if isinstance(entry.get("TeamName"), str) else ""


def is_wc_team(name: str, country_code: str) -> bool:
    if name in ALL_WC_TEAMS:
        return True
    canonical = FIFA_CODE_TO_CANONICAL.get(country_code, "")
    if canonical and canonical in ALL_WC_TEAMS:
        return True
    nl = name.lower()
    return any(nl in t.lower() or t.lower() in nl for t in ALL_WC_TEAMS)


def make_acronym(name: str, country_code: str) -> str:
    if name in ACRONYM_MAP:
        return ACRONYM_MAP[name]
    if country_code and len(country_code) == 3:
        return country_code.upper()
    return name[:3].upper()

# ---------------------------------------------------------------------------
# Script principal
# ---------------------------------------------------------------------------

def scrape(output_file: str = OUTPUT_FILE) -> None:
    print("\n🏆  FIFA World Cup Rankings Scraper")
    print("=" * 50)

    all_dates = get_all_date_ids()
    snapshots = filter_and_sample(all_dates)

    if not snapshots:
        print("❌  Sin snapshots en el rango indicado. Saliendo.")
        sys.exit(1)

    rows  = []
    total = len(snapshots)

    for i, snap in enumerate(snapshots, 1):
        dt      = snap["_dt"]
        date_id = snap.get("id") or snap.get("dateId", "")
        sem     = semester(dt)

        print(
            f"   [{i:>3}/{total}]  {dt.strftime('%d %b %Y')}  "
            f"({dt.year} {sem})  id={date_id}",
            end="  … ", flush=True
        )

        try:
            entries = fetch_rankings(date_id)
        except Exception as exc:
            print(f"SKIP ({exc})")
            time.sleep(REQUEST_DELAY)
            continue

        count = 0
        for entry in entries:
            name  = team_name_from_entry(entry)
            code  = entry.get("IdCountry", "")

            if not name or not is_wc_team(name, code):
                continue

            # Extracción de valores
            total_pts = float(entry.get("TotalPoints") or entry.get("totalPoints") or 0)
            prev_pts  = float(entry.get("PreviousPoints") or entry.get("previousPoints") or total_pts)
            rank      = int(entry.get("Rank") or entry.get("rank") or 0)
            prev_rank = int(entry.get("PreviousRank") or entry.get("previousRank") or rank)
            confed    = entry.get("IdConfederation") or entry.get("idConfederation") or ""
            
            # Formatear datos según la estructura solicitada
            rows.append({
                "_dt": dt,  # Campo temporal para ordenar, será ignorado al escribir
                "rank": rank,
                "country_full": name,
                "country_abrv": make_acronym(name, code),
                "total_points": round(total_pts, 2),
                "previous_points": round(prev_pts, 2),
                "rank_change": prev_rank - rank,
                "cur_year_avg": 0,
                "cur_year_avg_weighted": 0,
                "last_year_avg": 0,
                "last_year_avg_weighted": 0,
                "two_year_ago_avg": 0,
                "two_year_ago_weighted": 0,
                "three_year_ago_avg": 0,
                "three_year_ago_weighted": 0,
                "confederation": confed,
                #"rank_date": f"{dt.month}/{dt.day}/{dt.year}"
                "rank_date": dt.strftime("%Y-%m-%d")
            })
            count += 1

        print(f"{count} equipos WC encontrados.")
        time.sleep(REQUEST_DELAY)

    if not rows:
        print("\n❌  No se recolectaron datos.")
        sys.exit(1)

    # Ordenar por Fecha y Ranking
    rows.sort(key=lambda r: (r["_dt"], r["rank"]))

    # Definir los campos exactos del CSV de salida
    fields = [
        "rank", "country_full", "country_abrv", "total_points", 
        "previous_points", "rank_change", "cur_year_avg", 
        "cur_year_avg_weighted", "last_year_avg", "last_year_avg_weighted", 
        "two_year_ago_avg", "two_year_ago_weighted", "three_year_ago_avg", 
        "three_year_ago_weighted", "confederation", "rank_date"
    ]
    
    with open(output_file, "w", newline="", encoding="utf-8") as fh:
        # extrasaction='ignore' previene errores al exportar por la clave temporal "_dt"
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)

    print(f"\n✅  ¡Listo! {len(rows)} filas guardadas en → {output_file}")
    print(
        f"   Cobertura: {rows[0]['rank_date']} "
        f"  →  {rows[-1]['rank_date']}"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Scrape FIFA rankings para equipos del Mundial (2018-2026)."
    )
    parser.add_argument("-o", "--output", default=OUTPUT_FILE,
                        help=f"Archivo CSV de salida (default: {OUTPUT_FILE})")
    parser.add_argument("--start", type=int, default=YEAR_START,
                        help=f"Primer año (default: {YEAR_START})")
    parser.add_argument("--end",   type=int, default=YEAR_END,
                        help=f"Último año (default: {YEAR_END})")
    args = parser.parse_args()

    YEAR_START = args.start
    YEAR_END   = args.end

    scrape(args.output)