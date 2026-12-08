# Iconos GIF de 8x8 (los de LaMetric que usa el modo reloj, en /ICONS/<n>.gif) para la
# publicidad del marcador: se decodifican todos los fotogramas a RGB (192 bytes cada uno,
# fila a fila; transparente = negro) para animarlos mientras pasa el texto.
# limpiar(): si queda poco sitio en la flash borra los iconos mas antiguos (fecha de
# modificacion = cuando se bajaron), menos los protegidos y los de los mensajes vigentes.
import os

MAX_FOTOGRAMAS = 32
PROTEGIDOS = set()        # p. ej. los iconos de auto_power en la TC001
LIBRE_MIN = 64 * 1024     # bytes libres por debajo de los cuales se limpia
LIBRE_OBJ = 128 * 1024    # hasta dejar esto libre


def _lzw(min_code, data):
    clear = 1 << min_code
    end = clear + 1
    size = min_code + 1
    table = [[i] for i in range(clear + 2)]
    out = []
    buf = nbits = pos = 0
    prev = None
    n = len(data)
    while True:
        while nbits < size:
            if pos >= n:
                return out
            buf |= data[pos] << nbits
            pos += 1
            nbits += 8
        code = buf & ((1 << size) - 1)
        buf >>= size
        nbits -= size
        if code == end:
            return out
        if code == clear:
            table = [[i] for i in range(clear + 2)]
            size = min_code + 1
            prev = None
            continue
        if code < len(table):
            val = table[code]
            if prev is not None:
                table.append(table[prev] + [val[0]])
        elif prev is not None:
            val = table[prev] + [table[prev][0]]
            table.append(val)
        else:
            return out
        out.extend(val)
        prev = code
        if len(table) == (1 << size) and size < 12:
            size += 1
        if len(out) >= 64:
            return out


def fotogramas(fich):
    """(bytes RGB con todos los fotogramas, ms por fotograma) o (None, 0)."""
    try:
        with open(fich, "rb") as f:
            d = f.read()
    except OSError:
        return None, 0
    if d[:3] != b"GIF" or len(d) < 14:
        return None, 0
    w, h = d[6] | d[7] << 8, d[8] | d[9] << 8
    if w != 8 or h != 8:
        return None, 0
    p = 13
    gct = b""
    if d[10] & 0x80:
        n = 3 * (2 << (d[10] & 7))
        gct = d[p:p + n]
        p += n
    trans = -1
    disp = 0
    ms = 0
    lienzo = bytearray(192)
    res = bytearray()
    nf = 0
    try:
        while p < len(d) and nf < MAX_FOTOGRAMAS:
            b = d[p]
            if b == 0x3B:
                break
            if b == 0x21:
                if d[p + 1] == 0xF9 and d[p + 2] >= 4:
                    trans = d[p + 6] if d[p + 3] & 1 else -1
                    disp = (d[p + 3] >> 2) & 7
                    if not ms:
                        ms = (d[p + 4] | d[p + 5] << 8) * 10
                p += 2
                while d[p]:
                    p += d[p] + 1
                p += 1
                continue
            if b != 0x2C:
                break
            x0, y0 = d[p + 1] | d[p + 2] << 8, d[p + 3] | d[p + 4] << 8
            fw, fh = d[p + 5] | d[p + 6] << 8, d[p + 7] | d[p + 8] << 8
            pk = d[p + 9]
            p += 10
            pal = gct
            if pk & 0x80:
                n = 3 * (2 << (pk & 7))
                pal = d[p:p + n]
                p += n
            mc = d[p]
            p += 1
            datos = bytearray()
            while d[p]:
                datos += d[p + 1:p + 1 + d[p]]
                p += d[p] + 1
            p += 1
            idx = _lzw(mc, datos)
            datos = None
            for k in range(min(len(idx), fw * fh)):
                x, y = x0 + k % fw, y0 + k // fw
                v = idx[k]
                if x < 8 and y < 8 and v != trans and 3 * v + 2 < len(pal):
                    o = 3 * (y * 8 + x)
                    lienzo[o] = pal[3 * v]
                    lienzo[o + 1] = pal[3 * v + 1]
                    lienzo[o + 2] = pal[3 * v + 2]
            idx = None
            res += lienzo
            nf += 1
            if disp == 2:                         # se vuelve al fondo (negro) tras el fotograma
                for y in range(y0, min(8, y0 + fh)):
                    for x in range(x0, min(8, x0 + fw)):
                        o = 3 * (y * 8 + x)
                        lienzo[o] = lienzo[o + 1] = lienzo[o + 2] = 0
            trans = -1
            disp = 0
    except IndexError:
        pass
    if not nf:
        return None, 0
    return bytes(res), (ms if 20 <= ms <= 1000 else 100)


def limpiar(vigentes=()):
    """Borra los iconos mas antiguos de /ICONS si queda poco sitio. Devuelve cuantos borra."""
    try:
        st = os.statvfs("/")
        libre = st[0] * st[3]
    except Exception:
        return 0
    if libre >= LIBRE_MIN:
        return 0
    guardar = set(str(i) for i in PROTEGIDOS) | set(str(i) for i in vigentes)
    lista = []
    try:
        for f in os.listdir("/ICONS"):
            n = f.split(".")[0]
            if n in guardar:
                continue
            try:
                s = os.stat("/ICONS/" + f)
                lista.append((s[8], f, s[6]))      # fecha de modificacion, nombre, tamano
            except OSError:
                pass
    except OSError:
        return 0
    lista.sort()                                  # sin fecha (0) van primero
    borrados = 0
    for _, f, tam in lista:
        if libre >= LIBRE_OBJ:
            break
        try:
            os.remove("/ICONS/" + f)
            libre += tam
            borrados += 1
        except OSError:
            pass
    print("[ICONOS] limpieza:", borrados, "borrados, libres", libre)
    return borrados
