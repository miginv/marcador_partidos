# Publicidad durante el partido: llega en m.pub del JSON del partido (servidor propio):
#   [{"id", "texto", "icono", "color": [r,g,b], "cada_s", "cuando": "parado"|"siempre",
#     "urgente"}, ...]
# "parado": solo con el juego parado (tiempo muerto, descanso, entre cuartos, antes de empezar).
# Sale el que lleva mas tiempo sin salir; "urgente" una sola vez. Iconos del servidor
# (/iconos/<n>.json) guardados en ic_<n>.rgb.
import time

_visto = {}           # id -> time.time() de la ultima vez
_sin_icono = set()


def elegir(pub, congelado):
    ahora = time.time()
    mejor = None
    for a in pub:
        i = a.get("id")
        t = _visto.get(i)
        siempre = a.get("cuando") == "siempre"
        if a.get("urgente"):
            if t is None and (congelado or siempre):
                return a
            continue
        if not (congelado or siempre):
            continue
        if t is not None and ahora - t < a.get("cada_s", 120):
            continue
        if mejor is None or (t or 0) < (_visto.get(mejor.get("id")) or 0):
            mejor = a
    return mejor


def _icono(n, fbm):
    if not n or n in _sin_icono:
        return None
    f = "ic_%d.rgb" % n
    try:
        with open(f, "rb") as h:
            d = h.read()
        if len(d) == 192:
            return d
    except Exception:
        pass
    try:
        d = fbm._get("/iconos/%d.json" % n)
        p = d.get("p") if d else None
        if p and len(p) == 384:
            import ubinascii
            b = ubinascii.unhexlify(p)
            with open(f, "wb") as h:
                h.write(b)
            return b
    except Exception as e:
        print("[PUB] icono", n, e)
    _sin_icono.add(n)
    return None


def mostrar(a, disp, fbm):
    _visto[a.get("id")] = time.time()
    print("[PUB]", a.get("id"), a.get("texto"))
    disp.scroll_pub(a.get("texto", ""), a.get("color", [255, 255, 255]), _icono(a.get("icono"), fbm))
