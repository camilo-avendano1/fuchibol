"""
Script de diagnóstico — corre esto primero para ver qué pasa en el browser.
Uso: python fifa_debug_selenium.py
"""
import json
import time
import re
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

DATE_ID = "id13974"
URL = f"https://www.fifa.com/fifa-world-ranking/men?dateId={DATE_ID}"
WAIT = 10  # segundos a esperar para que cargue el JS

def make_driver():
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1280,900")
    opts.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    # Habilitar logs de red CDP
    opts.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    # Habilitar CDP para capturar bodies
    opts.add_argument("--remote-debugging-port=9222")
    return webdriver.Chrome(options=opts)

driver = make_driver()
print(f"✅ Chrome arrancó")
print(f"📡 Cargando: {URL}")

driver.get(URL)
print(f"   Esperando {WAIT}s para que cargue el JS...")
time.sleep(WAIT)

print(f"\n📄 Título de la página: {driver.title}")
print(f"   URL actual: {driver.current_url}")
print(f"   Largo del HTML: {len(driver.page_source)} chars")

# ── 1. Analizar logs de red ──────────────────────────────────────────────────
print("\n🌐 Requests de red capturadas (filtradas a /api/ o /ranking):")
logs = driver.get_log("performance")
api_calls = []
for entry in logs:
    try:
        msg = json.loads(entry["message"])["message"]
        method = msg.get("method", "")
        if method == "Network.responseReceived":
            url = msg["params"]["response"]["url"]
            status = msg["params"]["response"]["status"]
            ctype = msg["params"]["response"].get("mimeType", "")
            if any(kw in url.lower() for kw in ["ranking", "api", "frs", "json"]):
                print(f"   [{status}] {ctype[:30]:30s}  {url}")
                api_calls.append((msg["params"]["requestId"], url, status))
    except Exception:
        continue

print(f"\n   Total requests API/ranking encontradas: {len(api_calls)}")

# ── 2. Intentar leer body de cada request ────────────────────────────────────
print("\n📦 Intentando leer bodies de responses:")
for req_id, url, status in api_calls[:10]:
    try:
        body = driver.execute_cdp_cmd("Network.getResponseBody", {"requestId": req_id})
        text = body.get("body", "")
        print(f"\n   URL: {url[:100]}")
        print(f"   Body length: {len(text)}")
        print(f"   Body start: {text[:300]}")
    except Exception as e:
        print(f"\n   URL: {url[:80]}  → Error leyendo body: {e}")

# ── 3. Buscar en el HTML renderizado ─────────────────────────────────────────
print("\n🔍 Buscando datos de ranking en el HTML renderizado:")
html = driver.page_source

# Buscar patrones de ranking
patterns = {
    "totalPoints": r'"totalPoints"\s*:\s*([\d.]+)',
    "rankingItem":  r'"rankingItem"',
    "countryCode":  r'"countryCode"\s*:\s*"([A-Z]{3})"',
    "table rows":   r'<tr[^>]*>',
}
for name, pat in patterns.items():
    matches = re.findall(pat, html)
    print(f"   '{name}' ocurrences: {len(matches)}")
    if matches and name != "table rows":
        print(f"   Sample: {matches[:5]}")

# ── 4. Buscar tablas en el DOM ────────────────────────────────────────────────
print("\n📊 Tablas en el DOM:")
tables = driver.find_elements("css selector", "table")
print(f"   Tablas encontradas: {len(tables)}")
for i, t in enumerate(tables[:3]):
    rows = t.find_elements("css selector", "tr")
    print(f"   Tabla {i+1}: {len(rows)} filas")
    if rows:
        print(f"   Primera fila: {rows[0].text[:200]}")

# ── 5. Buscar clases con "ranking" ────────────────────────────────────────────
print("\n🎯 Elementos con clases 'ranking' o 'rank':")
for sel in ["[class*='ranking']", "[class*='Ranking']", "[class*='rank-']"]:
    els = driver.find_elements("css selector", sel)
    if els:
        print(f"   '{sel}': {len(els)} elementos")
        print(f"   Primero: class={els[0].get_attribute('class')[:80]}")
        print(f"   Texto: {els[0].text[:150]}")

# ── 6. Ejecutar JS para buscar datos ─────────────────────────────────────────
print("\n⚙️  Buscando datos en variables JS globales:")
js_checks = [
    "typeof window.__NEXT_DATA__ !== 'undefined' ? Object.keys(window.__NEXT_DATA__.props?.pageProps?.pageData || {}) : 'NOT_FOUND'",
    "typeof window.__RANKING_DATA__ !== 'undefined' ? 'FOUND' : 'not found'",
    # Check React fiber for rendered data
    """(function() {
        try {
            var el = document.querySelector('[data-rank], [data-ranking], [class*=RankRow]');
            return el ? el.outerHTML.substring(0, 200) : 'no rank elements found';
        } catch(e) { return 'error: ' + e; }
    })()""",
]
for js in js_checks:
    try:
        result = driver.execute_script(f"return {js}")
        print(f"   → {result}")
    except Exception as e:
        print(f"   → Error: {e}")

driver.quit()
print("\n✅ Diagnóstico completado")