"""Mensajes, publicidad y estado de las pantallas para servidor.py (ficheros en relay/,
ninguno va al repo; se releen solos al cambiar).

mensajes.json -> modo reloj (fuera de partido):
  {"grupos": {"amigos": ["femenino", "casa-24x8"]},          (opcional, ademas de pantallas.json)
   "todas": [ {mensaje}, ... ], "<grupo>": [...], "<nombre, alias o host>": [...]}
  Los nombres, alias, hosts y grupos de cada pantalla estan en pantallas.json. Ademas se
  anaden los mensajes que generan las fuentes de datos (fuentes.py: lluvia, tiempo, prevision).
  mensaje: {"id": "bar1", "texto": "Bar X: 2x1", "icono": 1234, "color": "#FFAA00",
            "repetir_min": 10, "urgente": false,
            "desde": "2026-12-01 18:00", "hasta": "2026-12-01 23:00",   (opcionales)
            "dias": "LMXJV", "horas": "18:00-23:00"}                    (opcionales)
  El servidor solo manda los que tocan ahora (hora de Madrid); la placa los repite cada
  repetir_min. "urgente" sale aunque la pantalla este en no molestar.

pub.json -> publicidad durante el partido, se mete en /m/<notif>.json como m.pub:
  {"todos": [ {anuncio}, ... ],
   "equipo": {"SERRACINES": [ ... ]},        (partidos con ese texto en local o visitante)
   "campo": {"C.E.I.P. SERRACINES, PABELLON": [ ... ]},
   "partido": {"389758": [ ... ]}}
  anuncio: {"id": "a1", "texto": "Patrocina: Ferreteria Lopez", "icono": 1234,
            "color": "#00FF00", "cada_s": 120, "cuando": "parado" | "siempre",
            "urgente": false, "desde"/"hasta"/"dias"/"horas" como arriba}
  "parado": solo en tiempo muerto, descanso, entre cuartos o antes de empezar.
  "urgente": una sola vez, en la siguiente ocasion. Con el mismo id, manda el mas concreto.

Colores: "#RRGGBB" o [r, g, b]; a la placa siempre le llega [r, g, b]."""
import datetime
import hashlib
import json
import os
import re
import threading
import time

DIR = os.path.dirname(os.path.abspath(__file__))
try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("Europe/Madrid")
except Exception:
    _TZ = None
_cache = {}
_lock = threading.Lock()
_lock_iconos = threading.Lock()
ESTADO_FICH = os.path.join(DIR, "estado_pantallas.json")
_estado = {}
_estado_guardado = [0]
ICONO_OK = re.compile(r"^/iconos/([0-9]{1,7})\.(json|gif)$")
LAMETRIC = "https://developer.lametric.com/content/apps/icon_thumbs/%s.%s"
_sin_icono = {}       # n -> time.time() del ultimo intento fallido en LaMetric
DIAS = "LMXJVSD"


def _leer(nombre, defecto):
    """JSON de relay/ releido si cambia en disco; con error se queda el anterior."""
    f = os.path.join(DIR, nombre)
    try:
        mt = os.path.getmtime(f)
    except OSError:
        return defecto
    c = _cache.get(nombre)
    if not c or c[0] != mt:
        try:
            c = (mt, json.load(open(f)))
        except Exception as e:
            print("%s no valido: %s" % (nombre, e), flush=True)
            return c[1] if c else defecto
        _cache[nombre] = c
    return c[1]


def ahora():
    return datetime.datetime.now(_TZ) if _TZ else datetime.datetime.now()


def toca(x, t=None):
    """True si el mensaje/anuncio vale ahora (desde, hasta, dias, horas)."""
    t = t or ahora()
    txt = t.strftime("%Y-%m-%d %H:%M")
    if x.get("desde") and txt < x["desde"]:
        return False
    if x.get("hasta") and txt >= x["hasta"]:
        return False
    if x.get("dias") and DIAS[t.weekday()] not in x["dias"].upper():
        return False
    if x.get("horas"):
        try:
            a, b = x["horas"].split("-")
            hm = t.strftime("%H:%M")
            if not (a <= hm < b if a <= b else hm >= a or hm < b):
                return False
        except ValueError:
            pass
    return True


def color(c):
    if isinstance(c, str) and re.match(r"^#?[0-9a-fA-F]{6}$", c):
        c = c.lstrip("#")
        return [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    if isinstance(c, (list, tuple)) and len(c) == 3:
        return [max(0, min(255, int(v))) for v in c]
    return [255, 255, 255]


def _limpio(x, campos):
    r = {"id": str(x.get("id") or hashlib.sha1(x.get("texto", "").encode()).hexdigest()[:8]),
         "texto": str(x.get("texto", ""))[:200], "color": color(x.get("color"))}
    try:
        if x.get("icono"):
            r["icono"] = int(x["icono"])
    except (TypeError, ValueError):
        pass
    for c, defecto in campos:
        v = x.get(c, defecto)
        if v is not None:
            r[c] = v
    return r


def _respuesta(lista):
    v = hashlib.sha256(json.dumps(lista, sort_keys=True).encode()).hexdigest()[:12]
    return v, lista


def pantallas():
    """pantallas.json: nombre -> {alias, host, tipo, donde, grupos}."""
    return {k: v for k, v in _leer("pantallas.json", {}).items() if isinstance(v, dict)}


def es_para(nombre, para, grupos_extra=None):
    """True si 'para' (texto o lista: "todas", nombre, alias, host o grupo) incluye la pantalla."""
    if isinstance(para, str):
        para = [para]
    p = pantallas().get(nombre or "", {})
    mios = {x.lower() for x in [nombre or "", p.get("alias", ""), p.get("host", "")] + list(p.get("grupos", [])) if x}
    for g, lista in (grupos_extra or {}).items():
        if nombre in lista or (mios & {str(x).lower() for x in lista}):
            mios.add(g.lower())
    for x in para or []:
        x = str(x).lower()
        if x in ("todas", "todos", "*") or x in mios:
            return True
    return False


def mensajes_de(nombre):
    """Mensajes del modo reloj para la pantalla: los de mensajes.json cuya clave sea "todas",
    su nombre, alias, host o un grupo suyo (de pantallas.json o de "grupos" de mensajes.json),
    mas los que generan las fuentes (fuentes.py)."""
    d = _leer("mensajes.json", {})
    grupos = d.get("grupos", {}) if isinstance(d.get("grupos"), dict) else {}
    partes = []
    for clave, lista in d.items():
        if clave != "grupos" and isinstance(lista, list) and es_para(nombre, clave, grupos):
            partes += lista
    try:
        import fuentes
        fuentes.iniciar()
        for para, m in fuentes.generar():
            if es_para(nombre, para, grupos):
                partes.append(m)
    except Exception as e:
        print("fuentes:", e, flush=True)
    t = ahora()
    vistos = {}
    for x in partes:
        if isinstance(x, dict) and x.get("texto") and toca(x, t):
            m = _limpio(x, (("repetir_min", 10), ("urgente", None)))
            vistos[m["id"]] = m
    v, lista = _respuesta(list(vistos.values()))
    return json.dumps({"v": v, "mensajes": lista}, ensure_ascii=False).encode()


def pub_de(notif, lista_partidos=None):
    d = _leer("pub.json", {})
    campo = None
    equipos = ""
    if lista_partidos:
        try:
            for p in json.loads(lista_partidos).get("partidos", []):
                if str(p.get("notif")) == notif:
                    campo = p.get("campo")
                    equipos = (p.get("local", "") + "|" + p.get("visit", "")).upper()
                    break
        except Exception:
            pass
    partes = list(d.get("todos", []))
    for eq, lista in d.get("equipo", {}).items():       # "SERRACINES": en sus partidos
        if equipos and eq.upper() in equipos:
            partes += lista
    if campo:
        partes += d.get("campo", {}).get(campo, [])
    partes += d.get("partido", {}).get(notif, [])
    t = ahora()
    vistos = {}
    for x in partes:
        if isinstance(x, dict) and x.get("texto") and toca(x, t):
            a = _limpio(x, (("cada_s", 120), ("cuando", "parado"), ("urgente", None)))
            vistos[a["id"]] = a
    return list(vistos.values())


def con_pub(d, notif, lista_partidos, nombre=None):
    """El JSON del partido con m.pub (bytes); si no hay publicidad, tal cual.
    pub.json "sin_pub": [nombre, alias, host o grupo] -> esas pantallas no reciben publicidad."""
    try:
        if nombre and es_para(nombre, _leer("pub.json", {}).get("sin_pub", [])):
            return d
        pub = pub_de(notif, lista_partidos)
        if not pub:
            return d
        j = json.loads(d)
        if isinstance(j.get("m"), dict):
            j["m"]["pub"] = pub
            return json.dumps(j, ensure_ascii=False).encode()
    except Exception as e:
        print("pub:", e, flush=True)
    return d


def _lametric(n, ext):
    import urllib.request
    try:
        req = urllib.request.Request(LAMETRIC % (n, ext), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.read(65536)
    except Exception:
        return None


def _hacer_icono(n, ext):
    """Baja el icono de LaMetric la primera vez que alguien lo pide y lo deja en iconos/.
    .gif: el GIF tal cual (animado) para la Awtrix; si solo hay PNG/JPG y esta PIL, se convierte.
    .json: 8x8 {"p": "rrggbb" x 64} para la publicidad del marcador (necesita PIL)."""
    if time.time() - _sin_icono.get((n, ext), 0) < 3600:
        return None
    gif = _lametric(n, "gif")
    datos = None
    if ext == "gif" and gif and gif[:3] == b"GIF":
        datos = gif
    else:
        try:
            import io
            from PIL import Image
            im = Image.open(io.BytesIO(gif or _lametric(n, "png") or b""))
            im.seek(0)
            im = im.convert("RGBA")
            if ext == "gif":
                fondo = Image.new("RGBA", im.size, (0, 0, 0, 255))
                fondo.alpha_composite(im)
                b = io.BytesIO()
                fondo.convert("RGB").save(b, "GIF")
                datos = b.getvalue()
            else:
                im = im.resize((8, 8), Image.NEAREST)
                datos = json.dumps({"p": "".join(
                    "000000" if a < 128 else "%02x%02x%02x" % (r, g, b)
                    for r, g, b, a in (im.getpixel((x, y)) for y in range(8) for x in range(8)))}).encode()
        except Exception as e:
            print("icono %s.%s: %s" % (n, ext, e), flush=True)
    if not datos:
        _sin_icono[(n, ext)] = time.time()
        return None
    os.makedirs(os.path.join(DIR, "iconos"), exist_ok=True)
    f = os.path.join(DIR, "iconos", "%s.%s" % (n, ext))
    with open(f + ".tmp", "wb") as h:
        h.write(datos)
    os.replace(f + ".tmp", f)
    return datos


def icono(ruta):
    m = ICONO_OK.match(ruta)
    if not m:
        return None
    try:
        with open(os.path.join(DIR, ruta.strip("/")), "rb") as f:
            return f.read()
    except OSError:
        pass
    with _lock_iconos:
        return _hacer_icono(m.group(1), m.group(2))


def apuntar(k, nombre, ip, ruta, v=None, m=None):
    """Ultima vez que se ha visto cada pantalla (estado_pantallas.json, cada 30 s como mucho)."""
    if not k:
        return
    with _lock:
        e = _estado.setdefault(nombre, {})
        e.update(visto=time.strftime("%Y-%m-%d %H:%M:%S"), ip=ip, ruta=ruta)
        if v:
            e["v"] = v[:20]
        if m:
            e["m"] = m[:12]
        if time.time() - _estado_guardado[0] > 30:
            _estado_guardado[0] = time.time()
            try:
                with open(ESTADO_FICH + ".tmp", "w") as f:
                    json.dump(_estado, f, indent=1, sort_keys=True)
                os.replace(ESTADO_FICH + ".tmp", ESTADO_FICH)
            except OSError:
                pass


try:
    _estado.update(json.load(open(ESTADO_FICH)))
except Exception:
    pass
