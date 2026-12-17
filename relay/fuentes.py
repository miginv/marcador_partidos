"""Fuentes de datos que se convierten solas en mensajes del modo reloj (/mensajes.json).

  estacion  -> lluvia de la estacion de Wunderground (IRIBAT2, Ribatejada; la de auto_rain.py)
  tiempo    -> tiempo actual de OpenWeatherMap (Ribatejada; la de weather_awtrix.py, con su appid)
  prevision -> prevision de hoy (hasta las 20:00) y de manana (temperaturas y mm de lluvia) de
               Open-Meteo, y aviso si va a llover en las proximas horas

Se configuran en relay/fuentes.json (no va al repo: lleva el appid; ver fuentes.ejemplo.json).
Lo que no se ponga se queda con el valor de DEFECTO. "para": a quien le llega, por nombre,
alias, host o grupo de pantallas.json ("todas" = todas). Un hilo refresca cada fuente cada
"cada_min" y los mensajes salen de lo ultimo que se ha leido; si una fuente falla se deja de
mandar su mensaje cuando sus datos tienen mas de 3 veces "cada_min"."""
import copy
import datetime
import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

DIR = os.path.dirname(os.path.abspath(__file__))
FICH = os.path.join(DIR, "fuentes.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
DIAS = ["LUN", "MAR", "MIE", "JUE", "VIE", "SAB", "DOM"]

DEFECTO = {
    "estacion": {"activa": True, "para": ["todas"], "pws": "IRIBAT2", "cada_min": 10,
                 "repetir_min": 10, "color": [0, 120, 255], "min_tasa": 0.2, "min_total": 0.2,
                 "urgente_tasa": 2.0},
    "tiempo": {"activa": True, "para": ["todas"], "ciudad": "Ribatejada,es", "appid": "",
               "cada_min": 30, "repetir_min": 10, "color": [0, 120, 255]},
    "prevision": {"activa": True, "para": ["todas"], "lat": 40.667, "lon": -3.383,
                  "cada_min": 60, "repetir_min": 10, "color": [0, 200, 120],
                  "aviso_horas": 3, "aviso_prob": 60, "aviso_repetir_min": 10},
    # --- kit extra (por defecto solo al pabellon; se afina en fuentes.json) ---
    "noticias": {"activa": True, "para": ["pabellon"], "feed": "https://www.eldiario.es/rss/",
                 "cada_min": 30, "repetir_min": 30, "color": [255, 140, 0], "icono": 90001},
    "cripto": {"activa": True, "para": ["pabellon"], "monedas": "bitcoin,ethereum", "fiat": "eur",
               "cada_min": 10, "repetir_min": 15, "color": [240, 170, 30], "icono": 90002},
    "bolsa": {"activa": True, "para": ["pabellon"], "valores": "^IBEX,SAN.MC",
              "cada_min": 15, "repetir_min": 15, "color": [70, 200, 90], "icono": 90003},
    "agenda": {"activa": True, "para": ["pabellon"],
               "cada_min": 20, "repetir_min": 20, "color": [120, 120, 255], "icono": 90004},
}
ICONO = {"temp": 2422, "cielo": 26013, "lluvia": 160, "total": 1167, "viento": 3363}
_datos = {}        # fuente -> (time.time(), datos)
_errores = {}
_hilo = [None]
_lock = threading.Lock()


def config():
    try:
        d = json.load(open(FICH))
    except FileNotFoundError:
        d = {}
    except Exception as e:
        print("fuentes.json no valido: %s" % e, flush=True)
        d = {}
    c = copy.deepcopy(DEFECTO)
    for f, v in d.items():
        if f in c and isinstance(v, dict):
            c[f].update(v)
    return c


def _limpia(t):
    """Minusculas (ocupan menos) sin tildes (la fuente de las pantallas no las tiene); el
    grado se queda."""
    t = "".join(ch for ch in unicodedata.normalize("NFD", str(t)) if unicodedata.category(ch) != "Mn")
    return t.lower().replace("°", "º")


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------- lectura de cada fuente ----------

def _leer_estacion(c):
    t = _get("https://www.wunderground.com/dashboard/pws/%s" % c["pws"])
    m = re.search(r"<rain-widget-view[^>]*>", t)
    if not m:
        raise ValueError("sin widget de lluvia")
    a = dict(re.findall(r'data-([\w-]+)="([^"]*)"', m.group(0)))
    f = 25.4 if a.get("unit", "m") == "e" else 1.0      # "e" = pulgadas
    return {"tasa": round(float(a.get("precip-rate") or 0) * f, 1),
            "total": round(float(a.get("precip-total") or 0) * f, 1)}


def _leer_tiempo(c):
    if not c.get("appid"):
        raise ValueError("falta appid en fuentes.json")
    q = urllib.parse.urlencode({"q": c["ciudad"], "appid": c["appid"], "units": "metric", "lang": "es"})
    d = json.loads(_get("https://api.openweathermap.org/data/2.5/weather?" + q))
    return {"desc": d["weather"][0]["description"], "temp": round(d["main"]["temp"]),
            "hum": round(d["main"]["humidity"]), "viento": round(d["wind"]["speed"] * 3.6)}


def _leer_prevision(c):
    q = urllib.parse.urlencode({
        "latitude": c["lat"], "longitude": c["lon"], "timezone": "Europe/Madrid", "forecast_days": 2,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code",
        "hourly": "precipitation_probability,precipitation"})
    return json.loads(_get("https://api.open-meteo.com/v1/forecast?" + q))


# ---------- kit extra: noticias, cripto, bolsa, agenda ----------
# Cada lectura devuelve una lista de "piezas" {"id", "texto", "color" (opcional)}; generar()
# las envuelve con el icono/repetir/para de la fuente. El color por pieza manda (cripto/bolsa).
VERDE = [0, 200, 0]
ROJO = [230, 40, 40]
SIMBOLOS = {"bitcoin": "BTC", "ethereum": "ETH", "binancecoin": "BNB", "cardano": "ADA",
            "solana": "SOL", "ripple": "XRP", "dogecoin": "DOGE", "litecoin": "LTC",
            "polkadot": "DOT", "tron": "TRX", "chainlink": "LINK", "monero": "XMR"}


def _fmt_precio(x):
    if x is None:
        return "?"
    if x >= 1000:
        return str(int(round(x)))
    if x >= 1:
        return "%.2f" % x
    return "%.4f" % x


def _fmt_cambio(p):
    return "" if p is None else " %+.1f%%" % p


def _leer_noticias(c):
    raiz = ET.fromstring(_get(c.get("feed") or DEFECTO["noticias"]["feed"], 10))
    tits = []
    for item in raiz.iter("item"):
        t = item.findtext("title")
        if t:
            tits.append(" ".join(t.split()))
        if len(tits) >= 6:
            break
    if not tits:
        raise ValueError("sin titulares")
    return [{"id": "noticias", "texto": tits[int(time.time() // 1800) % len(tits)][:80]}]


def _leer_cripto(c):
    ids = [m.strip().lower() for m in str(c.get("monedas") or "bitcoin,ethereum").replace(" ", ",").split(",") if m.strip()][:6]
    fiat = str(c.get("fiat") or "eur").lower()
    url = ("https://api.coingecko.com/api/v3/simple/price?ids=%s&vs_currencies=%s&include_24hr_change=true"
           % (urllib.parse.quote(",".join(ids)), fiat))
    d = json.loads(_get(url))
    out = []
    for cid in ids:
        x = d.get(cid)
        if not x:
            continue
        cambio = x.get(fiat + "_24h_change")
        sym = SIMBOLOS.get(cid, cid.upper()[:5])
        out.append({"id": "cripto-" + cid, "texto": "%s %s%s" % (sym, _fmt_precio(x.get(fiat)), _fmt_cambio(cambio)),
                    "color": VERDE if (cambio or 0) >= 0 else ROJO})
    if not out:
        raise ValueError("sin precios")
    return out


def _leer_bolsa(c):
    tickers = [t.strip() for t in str(c.get("valores") or "^IBEX,SAN.MC").replace(" ", ",").split(",") if t.strip()][:6]
    out = []
    for tk in tickers:
        try:
            d = json.loads(_get("https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=1d"
                                % urllib.parse.quote(tk)))
            m = d["chart"]["result"][0]["meta"]
        except Exception:
            continue
        precio = m.get("regularMarketPrice")
        prev = m.get("chartPreviousClose") or m.get("previousClose")
        if precio is None:
            continue
        pct = ((precio - prev) / prev * 100) if prev else None
        nombre = tk.replace("^", "").split(".")[0].upper()[:6]
        out.append({"id": "bolsa-" + tk, "texto": "%s %s%s" % (nombre, _fmt_precio(precio), _fmt_cambio(pct)),
                    "color": VERDE if (pct or 0) >= 0 else ROJO})
    if not out:
        raise ValueError("sin cotizaciones")
    return out


def _dia_ts(ts):
    try:
        f = datetime.datetime.fromtimestamp(ts).date()
    except Exception:
        return ""
    dd = (f - datetime.date.today()).days
    if dd <= 0:
        return "HOY"
    if dd == 1:
        return "MANANA"
    return DIAS[f.weekday()]


def _rival(p):
    loc, vis = (p.get("local") or ""), (p.get("visit") or "")
    otro = vis if "SERRACINES" in loc.upper() else loc
    return otro.replace(".", "").strip()[:20] or "RIVAL"


def _leer_agenda(c):
    """Proximo(s) partido(s) de Serracines, de partidos.json (lo que publica el recolector)."""
    try:
        d = json.load(open(os.path.join(DIR, "datos", "partidos.json")))
    except Exception:
        raise ValueError("sin partidos.json")
    ahora = time.time()
    fut = sorted((p for p in d.get("partidos", []) if (p.get("ts") or 0) >= ahora - 3600),
                 key=lambda p: p.get("ts") or 0)
    out = []
    for p in fut[:2]:
        out.append({"id": "agenda-" + str(p.get("notif")),
                    "texto": "PROX %s %s VS %s" % (_dia_ts(p.get("ts")), p.get("hora", ""), _rival(p))})
    if not out:
        raise ValueError("sin proximos partidos")
    return out


LEER = {"estacion": _leer_estacion, "tiempo": _leer_tiempo, "prevision": _leer_prevision,
        "noticias": _leer_noticias, "cripto": _leer_cripto, "bolsa": _leer_bolsa, "agenda": _leer_agenda}


def refrescar(forzar=False):
    c = config()
    for f, leer in LEER.items():
        if not c[f].get("activa"):
            continue
        t = _datos.get(f, (0, None))[0]
        if not forzar and time.time() - t < c[f]["cada_min"] * 60:
            continue
        try:
            d = leer(c[f])
            with _lock:
                _datos[f] = (time.time(), d)
                _errores.pop(f, None)
        except Exception as e:
            if str(e) != _errores.get(f):
                print("fuente %s: %s" % (f, e), flush=True)
            _errores[f] = str(e)


def _bucle():
    while True:
        try:
            refrescar()
        except Exception as e:
            print("fuentes:", e, flush=True)
        time.sleep(60)


def iniciar():
    if _hilo[0] is None:
        _hilo[0] = threading.Thread(target=_bucle, daemon=True)
        _hilo[0].start()


# ---------- de datos a mensajes ----------

CIELO = [(0, "DESPEJADO"), (3, "NUBES"), (48, "NIEBLA"), (57, "LLOVIZNA"), (67, "LLUVIA"),
         (77, "NIEVE"), (82, "CHUBASCOS"), (99, "TORMENTA")]


def _cielo(code):
    for hasta, txt in CIELO:
        if (code or 0) <= hasta:
            return txt
    return ""


def _msg(fid, texto, icono, c, repetir=None, urgente=False):
    m = {"id": "auto-" + fid, "texto": _limpia(texto), "icono": icono, "color": c["color"],
         "repetir_min": repetir or c["repetir_min"]}
    if urgente:
        m["urgente"] = True
    return m


def generar(ahora=None):
    """[(para, mensaje)] con lo ultimo leido de cada fuente."""
    c = config()
    ahora = ahora or datetime.datetime.now()
    r = []
    with _lock:
        datos = dict(_datos)

    def vigente(f):
        t, d = datos.get(f, (0, None))
        return d if d is not None and c[f].get("activa") and time.time() - t < 3 * c[f]["cada_min"] * 60 else None

    llueve = False
    e = vigente("estacion")
    if e:
        ce = c["estacion"]
        if e["tasa"] >= ce["min_tasa"]:
            llueve = True
            r.append((ce["para"], _msg("estacion", "LLUEVE %s L/M2 H, HOY %s L/M2" % (e["tasa"], e["total"]),
                                       ICONO["lluvia"], ce, urgente=e["tasa"] >= ce["urgente_tasa"])))
        elif e["total"] >= ce["min_total"]:
            r.append((ce["para"], _msg("estacion", "HOY HA LLOVIDO %s L/M2" % e["total"],
                                       ICONO["total"], ce)))
    t = vigente("tiempo")
    if t:
        ct = c["tiempo"]
        r.append((ct["para"], _msg("tiempo", "%sº %s %s%% %sKM/H" % (t["temp"], t["desc"], t["hum"], t["viento"]),
                                   ICONO["temp"], ct)))
    p = vigente("prevision")
    if p:
        cp = c["prevision"]
        try:
            dd = p["daily"]
            if ahora.hour < 20:                       # la de hoy, hasta las 20:00
                prob = dd["precipitation_probability_max"][0] or 0
                txt = "HOY %s/%sº %s" % (round(dd["temperature_2m_min"][0]), round(dd["temperature_2m_max"][0]),
                                         _cielo(dd["weather_code"][0]))
                if prob >= 20:
                    txt += " LLUVIA %s%%" % prob
                r.append((cp["para"], _msg("prevision", txt, ICONO["lluvia"] if prob >= 40 else ICONO["cielo"], cp)))
            # la de manana, siempre: temperaturas y, si llueve, los mm previstos
            mm = round(dd.get("precipitation_sum", [0, 0])[1] or 0, 1)
            txt = "%s %s/%sº" % (DIAS[(ahora.weekday() + 1) % 7], round(dd["temperature_2m_min"][1]),
                                  round(dd["temperature_2m_max"][1]))
            if mm >= 0.1:
                txt += " LLUVIA %sMM" % mm
            r.append((cp["para"], _msg("prevision-manana", txt, ICONO["lluvia"] if mm >= 0.1 else ICONO["temp"], cp)))
            if not llueve:
                h = p["hourly"]
                ya = ahora.strftime("%Y-%m-%dT%H:00")
                for k, hora in enumerate(h["time"]):
                    if hora <= ya:
                        continue
                    if hora > (ahora + datetime.timedelta(hours=cp["aviso_horas"])).strftime("%Y-%m-%dT%H:00"):
                        break
                    if (h["precipitation_probability"][k] or 0) >= cp["aviso_prob"] or (h["precipitation"][k] or 0) >= 0.5:
                        r.append((cp["para"], _msg("aviso-lluvia", "LLUVIA HACIA LAS %sH" % int(hora[11:13]),
                                                   ICONO["lluvia"], cp, repetir=cp["aviso_repetir_min"])))
                        break
        except (KeyError, IndexError, TypeError) as ex:
            print("prevision:", ex, flush=True)
    # kit extra: cada fuente devuelve una lista de piezas ya formateadas
    for f in ("noticias", "cripto", "bolsa", "agenda"):
        piezas = vigente(f)
        if not piezas:
            continue
        cf = c[f]
        for p in piezas:
            m = {"id": "auto-" + p["id"], "texto": _limpia(p["texto"]), "icono": cf.get("icono"),
                 "color": p.get("color") or cf["color"], "repetir_min": cf["repetir_min"]}
            r.append((cf["para"], m))
    return r


def estado():
    """Para revisar desde la consola: lo ultimo leido y los errores."""
    return {"datos": {f: {"hace_min": round((time.time() - t) / 60, 1), "datos": d if f != "prevision" else "ok"}
                      for f, (t, d) in _datos.items()}, "errores": dict(_errores)}
