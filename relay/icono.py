#!/usr/bin/env python3
"""Iconos 8x8 para la publicidad del marcador: baja el icono de LaMetric (el mismo numero que
usa la Awtrix en modo reloj), toma el primer fotograma y lo guarda en iconos/<n>.json como
{"p": "rrggbb" x 64} (fila a fila, de arriba a la izquierda; 000000 = apagado).
Uso: python3 icono.py 1234 5678 ...   (luego copiar iconos/ a la VM)"""
import io
import json
import os
import sys
import urllib.request

from PIL import Image

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iconos")


def bajar(n):
    for u in ("https://developer.lametric.com/content/apps/icon_thumbs/%s.gif",
              "https://developer.lametric.com/content/apps/icon_thumbs/%s.png",
              "https://developer.lametric.com/content/apps/icon_thumbs/%s_icon.gif"):
        try:
            with urllib.request.urlopen(urllib.request.Request(u % n, headers={"User-Agent": "Mozilla/5.0"}), timeout=10) as r:
                return r.read()
        except Exception:
            pass
    raise SystemExit("no encuentro el icono %s" % n)


def convertir(n):
    im = Image.open(io.BytesIO(bajar(n)))
    im.seek(0)
    im = im.convert("RGBA").resize((8, 8), Image.NEAREST)
    p = ""
    for y in range(8):
        for x in range(8):
            r, g, b, a = im.getpixel((x, y))
            p += "000000" if a < 128 else "%02x%02x%02x" % (r, g, b)
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "%s.json" % n), "w") as f:
        json.dump({"p": p}, f)
    print("iconos/%s.json" % n)


for n in sys.argv[1:]:
    convertir(int(n))
