# Modo mensajes de la Awtrix: reloj + API HTTP/UDP de siempre (my_server) mientras no
# haya partido. Cada minuto mira la lista; 15 min antes de un partido reinicia en modo
# marcador. No usa check_for_updates (la OTA de la Awtrix pisaria boot.py) sino la del
# marcador (modo_fbm.actualizar, carpeta ota/32x8 de miginv/marcador_partidos).
# Con el servidor en marcha no queda RAM para TLS: lista y OTA se bajan al arrancar y,
# si la lista no se ha podido refrescar en 1 h (o cada 6 h para la OTA), se reinicia.
import time
import modo_fbm
import my_display
import my_shared
import orientacion
orientacion.aplicar(my_display.LED_MAP_4 if my_shared.MATRIX_TILES == 4 else my_display.LED_MAP_17)   # mapa de la Awtrix girado si la pantalla va girada
# La Awtrix pinta por neopixel (RMT) y, con la WiFi, a veces la trama se corta y salen colores
# corruptos o parpadeos. Se cambia por el envio SPI+DMA del marcador, como en la 24x8.
try:
    import marcador_disp
    my_display.np = marcador_disp.np
except Exception as _e:
    print("[DISPLAY] mensajes sin SPI:", _e)
import my_network
import my_server
import json

# Clave del servidor del marcador por la API de siempre: POST /api/settings
#   {"RELAY_CLAVE": "<clave>", "RELAY_URL": "http://host"}  (url opcional; clave "" = FBM directa)
#   {"RELAY_SECRETO": "<64 hex>"}  secreto para descifrar las WiFis de ajustes_remotos
# se guarda en relay.json, que es lo que lee marcador_fbm. El resto de ajustes, como siempre.
import ajustes_remotos
import mensajes_remotos
my_network.download_icon = mensajes_remotos.bajar_icono     # iconos por http del servidor propio
try:
    import os as _os
    _os.remove("missing_icons.txt")       # lo llenaba la descarga antigua y nadie lo leia
except OSError:
    pass
_settings_orig = my_server.handle_settings_request


def _relay_json():
    try:
        with open("relay.json") as f:
            return json.load(f)
    except Exception:
        return {}


_BRILLO_BASE = my_shared.BRIGHTNESS
_nm = [False]       # en franja de no molestar


def _minuto_local():
    t = time.localtime()
    off = my_network.UTC_OFFSET + (my_network.DST_OFFSET if my_network.is_summer_time(t) else 0)
    t = time.localtime(time.time() + off)
    return t[3] * 60 + t[4]


def _brillo():
    """Brillo mandado por el servidor, o el minimo de no molestar si toca."""
    nm = None
    if time.localtime()[0] >= 2024:
        nm = ajustes_remotos.no_molestar(_minuto_local())
    global _BRILLO_BASE
    if bool(nm) != bool(_nm[0]):
        print("[AJUSTES] no molestar:", "si" if nm else "no")
        if nm:
            _BRILLO_BASE = my_shared.BRIGHTNESS      # para volver al de antes al salir
    salir = _nm[0] and not nm
    _nm[0] = nm
    b = nm or ajustes_remotos.brillo()
    if b:
        my_shared.BRIGHTNESS = b
    elif salir:
        my_shared.BRIGHTNESS = _BRILLO_BASE


def _mensajes():
    for p in mensajes_remotos.tocan(bool(_nm[0])):
        if not my_server.enqueue_awtrix_payload(p):
            break


def _settings(cl, body):
    try:
        p = json.loads(body)
    except Exception:
        p = None
    if isinstance(p, dict) and ("RELAY_CLAVE" in p or "RELAY_SECRETO" in p):
        d = _relay_json()                  # se conserva lo que no venga (clave, url, secreto)
        if "RELAY_CLAVE" in p:
            d["clave"] = str(p["RELAY_CLAVE"])
        if p.get("RELAY_URL"):
            d["url"] = str(p["RELAY_URL"])
        if "RELAY_SECRETO" in p:
            d["secreto"] = str(p["RELAY_SECRETO"])
        with open("relay.json", "w") as f:
            json.dump(d, f)
        my_server.send_json_response(cl, 200, json.dumps(
            {"success": True, "relay": d.get("url", "defecto"), "clave": bool(d.get("clave")),
             "secreto": bool(d.get("secreto"))}))
        print("[RELAY] clave guardada en relay.json")
        return True
    return _settings_orig(cl, body)


my_server.handle_settings_request = _settings

REVISAR_SEG = 60
DESCARGA_SEG = 15 * 60
AJUSTES_SEG = 5 * 60       # ajustes y mensajes del servidor (cambios en caliente)
REFRESCO_SEG = 3600         # sin lista nueva en 1 h: reinicio para bajarla con RAM libre
OTA_SEG = 6 * 3600          # la OTA solo se hace al arrancar: reinicio cada 6 h
_t = {"rev": 0, "desc": 0, "aj": 0, "ok": time.time(), "ota": time.time()}
_frame_orig = my_display.display_clock_frame


def _revisar():
    modo_fbm.ota_ok()
    ahora = time.time()
    if ahora - _t["desc"] >= DESCARGA_SEG:
        _t["desc"] = ahora
        if modo_fbm.descargar():
            _t["ok"] = ahora
    if ahora - _t["aj"] >= AJUSTES_SEG:
        _t["aj"] = ahora
        ajustes_remotos.bajar()
        mensajes_remotos.bajar()
    _brillo()
    _mensajes()
    p = modo_fbm.partido_cercano()
    if p:
        print("[MODO] partido cerca:", p.get("hora"), p.get("local"), "vs", p.get("visit"))
        modo_fbm.cambiar("marcador")
    if ahora - _t["ok"] >= REFRESCO_SEG or ahora - _t["ota"] >= OTA_SEG:
        print("[MODO] reinicio para bajar lista/OTA con RAM libre")
        modo_fbm.cambiar("mensajes")


def _frame(*a, **k):
    # my_server dibuja el reloj varias veces por segundo: se aprovecha para revisar
    if time.time() - _t["rev"] >= REVISAR_SEG:
        _t["rev"] = time.time()
        try:
            _revisar()
        except Exception as e:
            print("[MODO] error revisando:", e)
    return _frame_orig(*a, **k)


my_display.display_clock_frame = _frame

if not my_network.sta.isconnected():   # boot.py ya ha conectado; nunca el hotspot "Pantalla"
    import wifi_portal                 # de la Awtrix (borra las redes): siempre "scoreboard"
    wifi_portal.asegurar(my_network.get_matrix_id())
my_network.get_ntp_time_local()
try:
    modo_fbm.actualizar()
except Exception as _e:
    print("[OTA] error:", _e)
if modo_fbm.descargar():
    print("[MODO] lista descargada")
ajustes_remotos.bajar()
mensajes_remotos.bajar()
_brillo()
_t["ota"] = _t["ok"] = _t["desc"] = _t["aj"] = time.time()   # tras el NTP: el reloj ha saltado
my_display.process_awtrix({
    "text": "{} {} {}".format(my_network.get_ssid(), my_network.get_ip(), my_network.get_hostname()),
    "color": [0, 80, 255], "icon": 32930, "repeat": 1, "textCase": 3, "scrollspeed": 50})
my_server.start_api_server_with_clock()
