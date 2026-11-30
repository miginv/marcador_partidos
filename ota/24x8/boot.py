# Marcador 24x8: elige modo al arrancar. modo.txt (modo_fbm) dice si toca el marcador
# (partido cerca) o los mensajes (reloj + API tipo Awtrix). La WiFi la pone wifi_portal:
# redes guardadas y, si no hay ninguna, la red abierta "scoreboard" para darlas de alta.
import os as _os
# Vuelta atras de la OTA (ver modo_fbm): si la version recien instalada no confirma que
# funciona en 3 arranques, se restauran los .bak y no se vuelve a instalar.
if "ota_prueba.txt" in _os.listdir():
    try:
        with open("ota_prueba.txt") as _f:
            _p = _f.read().split()
        _n = int(_p[1]) + 1
        if _n > 3:
            with open("ota_version.txt") as _f:
                _mala = _f.read().strip()
            for _b in _os.listdir():
                if _b.endswith(".bak"):
                    try:
                        _os.remove(_b[:-4])
                    except OSError:
                        pass
                    _os.rename(_b, _b[:-4])
            for _f, _t in (("ota_version.txt", _p[0]), ("ota_completa.txt", _p[0]), ("ota_mala.txt", _mala)):
                with open(_f, "w") as _h:
                    _h.write(_t)
            _os.remove("ota_prueba.txt")
            print("[OTA] la", _mala, "no arranca: vuelta a la", _p[0])
        else:
            with open("ota_prueba.txt", "w") as _f:
                _f.write("%s %d" % (_p[0], _n))
    except Exception as _e:
        print("[OTA] prueba:", _e)
del _os
try:
    import network
    import ubinascii
    import modo_fbm
    import wifi_portal

    _mac = ubinascii.hexlify(network.WLAN(network.STA_IF).config("mac")).decode()
    wifi_portal.asegurar("marcador-" + _mac[-4:], "my_display")
    del _mac
    if modo_fbm.leer_modo() == "mensajes":
        try:
            modo_fbm.actualizar()    # OTA nada mas conectar, con casi toda la RAM libre
        except Exception as _e:
            print("[OTA] error:", _e)
        import mensajes_fbm      # no vuelve: reloj + mensajes
    else:
        import marcador24        # no vuelve: bucle del marcador
except Exception as _e:
    # un fallo al cargar no debe dejar la pantalla parada: se reinicia (y cuenta para la
    # vuelta atras de la OTA). Ctrl-C por USB no es Exception: deja el REPL.
    import sys, time, machine
    sys.print_exception(_e)
    time.sleep(10)
    machine.reset()
