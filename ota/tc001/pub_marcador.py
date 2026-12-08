# Publicidad durante el partido: llega en m.pub del JSON del partido (servidor propio):
#   [{"id", "texto", "icono", "color": [r,g,b], "cada_s", "cuando": "parado"|"siempre",
#     "urgente"}, ...]
# "parado": solo con el juego parado (tiempo muerto, descanso, entre cuartos, antes de empezar).
# Sale el que lleva mas tiempo sin salir; "urgente" una sola vez.
# Icono: el mismo GIF del modo reloj (/ICONS/<n>.gif, se baja del servidor por http si falta)
# animado con gif8; si no se puede, el 8x8 fijo de /iconos/<n>.json (ic_<n>.rgb).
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


def _icono_gif(n):
    """(fotogramas RGB, ms) del GIF animado o None."""
    try:
        import mensajes_remotos
        if not mensajes_remotos.bajar_icono(n):
            return None
        import gif8
        import gc
        gc.collect()
        fr, ms = gif8.fotogramas("/ICONS/%d.gif" % n)
        return (fr, ms) if fr else None
    except Exception as e:
        print("[PUB] gif", n, e)
        return None


def _icono(n, fbm):
    if not n or n in _sin_icono:
        return None
    g = _icono_gif(n)
    if g:
        return g
    f = "ic_%d.rgb" % n
    try:
        with open(f, "rb") as h:
            d = h.read()
        if len(d) == 192:
            return d, 0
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
            return b, 0
    except Exception as e:
        print("[PUB] icono", n, e)
    _sin_icono.add(n)
    return None


def mostrar(a, disp, fbm):
    _visto[a.get("id")] = time.time()
    print("[PUB]", a.get("id"), a.get("texto"))
    ic = _icono(a.get("icono"), fbm)
    disp.scroll_pub(a.get("texto", ""), a.get("color", [255, 255, 255]), ic[0] if ic else None,
                    ms_icono=ic[1] if ic else 0)
