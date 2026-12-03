# (copia del canal 32x8 sin la parte de iconos: la 24x8 los baja con awtrix24.download_icon)
# Mensajes del servidor propio para el modo reloj: GET <relay>/mensajes.json?k=<clave>
#   {"v": "<huella>", "mensajes": [{"id", "texto", "icono", "color": [r,g,b],
#                                   "repetir_min", "urgente"}, ...]}
# El servidor ya manda solo los que tocan ahora; aqui se repite cada uno cada repetir_min
# metiendolo en la cola de la Awtrix (el icono es el numero de LaMetric, como en /api/notify).
# Se guardan en mensajes_remotos.json para seguir mostrandolos sin internet.
import json
import time
import gc

FICH = "mensajes_remotos.json"
_ultimo = {}          # id -> time.time() de la ultima vez que se encolo


def leer():
    try:
        with open(FICH) as f:
            return json.load(f)
    except Exception:
        return {}


def bajar():
    """Baja los mensajes; True si han cambiado."""
    import ajustes_remotos
    import modo_fbm
    r = ajustes_remotos._relay()
    if not r:
        return False
    gc.collect()
    try:
        import requests
        resp = requests.get(r[0] + "/mensajes.json?k=" + r[1] + modo_fbm.estado("mensajes"))
        try:
            if resp.status_code != 200:
                return False
            d = json.loads(resp.text)
        finally:
            resp.close()
    except Exception as e:
        print("[MENSAJES] fallo:", e)
        return False
    if d.get("v") == leer().get("v"):
        return False
    with open(FICH, "w") as f:
        json.dump({"v": d.get("v"), "mensajes": d.get("mensajes", [])[:20]}, f)
    print("[MENSAJES] nuevos:", len(d.get("mensajes", [])))
    vigentes = [m.get("id") for m in d.get("mensajes", [])]
    for i in list(_ultimo):
        if i not in vigentes:
            del _ultimo[i]
    gc.collect()
    return True


def tocan(no_molestar=False, maximo=2):
    """Payloads Awtrix de los mensajes a los que les toca salir (como mucho 'maximo')."""
    ahora = time.time()
    r = []
    for m in leer().get("mensajes", []):
        if no_molestar and not m.get("urgente"):
            continue
        i = m.get("id")
        t = _ultimo.get(i)
        if t is not None and ahora - t < max(1, int(m.get("repetir_min", 10))) * 60:
            continue
        _ultimo[i] = ahora
        p = {"text": m.get("texto", ""), "color": m.get("color", [255, 255, 255]),
             "repeat": 1, "scrollspeed": 50}
        if m.get("icono"):
            p["icon"] = m["icono"]
        r.append(p)
        if len(r) >= maximo:
            break
    return r
