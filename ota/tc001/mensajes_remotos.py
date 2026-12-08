# Mensajes del servidor propio para el modo reloj: GET <relay>/mensajes.json?k=<clave>
#   {"v": "<huella>", "mensajes": [{"id", "texto", "icono", "color": [r,g,b],
#                                   "repetir_min", "urgente"}, ...]}
# El servidor ya manda solo los que tocan ahora; aqui se repite cada uno cada repetir_min
# metiendolo en la cola de la Awtrix (el icono es el numero de LaMetric, como en /api/notify).
# Se guardan en mensajes_remotos.json para seguir mostrandolos sin internet.
# Version TC001: el servidor y la clave salen de ajustes_tc001 ("relay": {"url", "clave"}).
import json
import time
import gc

FICH = "mensajes_remotos.json"
_ultimo = {}          # id -> time.time() de la ultima vez que se encolo
# iconos de auto_power: no se borran nunca al hacer sitio
AUTO_POWER = ("858", "2012", "61396", "34394", "1545", "55027", "2422", "32930", "55274", "8644")
DIAG = {}             # diagnostico que se manda al servidor con cada peticion (&d=...)


def _relay():
    """(url, clave) del servidor propio o None."""
    try:
        import ajustes_tc001
        r = ajustes_tc001.AJUSTES.get("relay", {})
        if r.get("url") and r.get("clave"):
            return r["url"].rstrip("/"), r["clave"]
    except Exception as e:
        print("[MENSAJES] relay:", e)
    return None


def _diag():
    try:
        DIAG["mem"] = gc.mem_free()
        return "&d=" + ",".join("%s:%s" % (k, str(v).replace(" ", "_")[:40]) for k, v in DIAG.items())
    except Exception:
        return ""


def leer():
    try:
        with open(FICH) as f:
            return json.load(f)
    except Exception:
        return {}


def bajar():
    """Baja los mensajes; True si han cambiado."""
    r = _relay()
    if not r:
        return False
    gc.collect()
    try:
        import requests
        resp = requests.get(r[0] + "/mensajes.json?k=" + r[1] + "&m=mensajes" + _diag())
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


# ---------- Iconos del modo reloj ----------
# La Awtrix los bajaba de LaMetric por https con el servidor web en marcha y casi siempre se
# quedaba sin RAM para TLS (iconos que no salen). Ahora se piden al servidor propio por http
# (GET <relay>/iconos/<n>.gif, el mismo GIF de LaMetric) y se guardan en trozos en /ICONS.
_sin_icono = {}       # icono -> time.time() del ultimo fallo (no se reintenta en 1 h)


def bajar_a_fichero(url, destino, cabeceras=None):
    """GET guardado en trozos de 1 KB (sin tener el fichero entero en RAM). Bytes escritos."""
    import requests
    gc.collect()
    r = requests.get(url, headers=cabeceras or {})
    try:
        if r.status_code != 200:
            raise OSError("HTTP %d" % r.status_code)
        n = 0
        with open(destino, "wb") as f:
            while True:
                b = r.raw.read(1024)
                if not b:
                    break
                f.write(b)
                n += len(b)
        return n
    finally:
        r.close()
        gc.collect()


def bajar_icono(icon_id):
    """Sustituye a my_network.download_icon: True si /ICONS/<n>.gif queda disponible."""
    import os
    fich = "/ICONS/%s.gif" % icon_id
    try:
        if os.stat(fich)[6] > 0:
            return True
    except OSError:
        pass
    t = _sin_icono.get(icon_id)
    if t is not None and time.time() - t < 3600:
        return False
    try:                       # sitio en la flash: fuera los iconos mas antiguos
        import gif8
        gif8.limpiar([m.get("icono") for m in leer().get("mensajes", [])] + [icon_id] + list(AUTO_POWER))
    except Exception as e:
        print("[ICONO] limpieza:", e)
    r = _relay()
    if not r:
        return False
    try:
        try:
            os.mkdir("/ICONS")
        except OSError:
            pass
        n = bajar_a_fichero(r[0] + "/iconos/%s.gif?k=%s" % (icon_id, r[1]), fich + ".tmp")
        with open(fich + ".tmp", "rb") as f:
            ok = n > 10 and f.read(3) == b"GIF"
        if ok:
            os.rename(fich + ".tmp", fich)
            print("[ICONO]", icon_id, n, "bytes")
            _sin_icono.pop(icon_id, None)
            return True
        print("[ICONO]", icon_id, "no es GIF")
    except Exception as e:
        print("[ICONO]", icon_id, "fallo:", e)
    try:
        os.remove(fich + ".tmp")
    except OSError:
        pass
    _sin_icono[icon_id] = time.time()
    return False
