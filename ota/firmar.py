#!/usr/bin/env python3
"""Prepara ota/<canal>/version.json para publicar una version (solo canal 32x8 por ahora).
  python3 ota/firmar.py 32x8 1.0.19
"todos": los ficheros del canal; "sha": sha256[:16] de cada uno (la placa no instala si no
coincide); "files": solo modo_fbm.py, para que las placas con la OTA antigua (que no puede con
los ficheros grandes) instalen primero la OTA nueva y esta baje luego el resto."""
import hashlib
import json
import os
import sys

canal, version = sys.argv[1], sys.argv[2]
d = os.path.join(os.path.dirname(os.path.abspath(__file__)), canal)
p = os.path.join(d, "version.json")
v = json.load(open(p))
todos = v.get("todos") or v["files"]
v = {"version": version, "files": ["modo_fbm.py"], "todos": todos,
     "sha": {f: hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()[:16] for f in todos}}
with open(p, "w") as f:
    json.dump(v, f, indent=2)
    f.write("\n")
print(json.dumps(v, indent=2))
