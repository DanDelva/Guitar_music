"""Generador nativo de paquetes «GH3Live» (Guitar Hero III, Xbox 360) y de gh3_custom_cache.

Port a Python de la parte de Onyx Music Game Toolkit (mtolly, GPL v3, https://github.com/mtolly/onyx)
que escribe estos archivos: Neversoft/QB.hs, Neversoft/Pak.hs, Neversoft/CRC.hs, Neversoft/Crypt.hs,
Audio/FSB.hs, Neversoft/GH3/MidQB.hs, Neversoft/GH3/Metadata.hs, Build/GuitarHero3.hs y Xbox/STFS.hs.
No necesita Onyx instalado.

Paquete (STFS «LIVE», Title ID 415607F7) con:
    <id>.fsb.xen        audio MP3 en FSB3, bits invertidos + XOR "5atu6w4zaw"
    <id>.dat.xen        índice de pistas del FSB
    <id>_song.pak.xen   la chart (notas, Star Power, compases, secciones) en QB
    dlNNNN.pak.xen      script de DLC
    dlNNNN_text*.pak.xen  alta en la lista de canciones descargables (5 idiomas)
"""
import hashlib
import math
import struct
import subprocess
import zlib
from pathlib import Path

from .errors import ExportError
from .models import DIFFICULTIES

GH3_TITLE_ID = 0x415607F7
# Retraso que añade el codificador LAME al inicio (576 + 529 muestras a 48 kHz). GH3 no lo descuenta al
# reproducir, así que se recorta del audio para que las notas caigan justo en el golpe.
MP3_DELAY_S = 1105 / 48000
RESOURCES = Path(__file__).resolve().parent.parent / "resources"


# =========================================================================== QB keys
def qbkey(s) -> int:
    """CRC32 de Neversoft (sin XOR final) del texto en minúsculas."""
    if isinstance(s, int):
        return s & 0xFFFFFFFF
    if isinstance(s, str):
        s = s.encode("latin-1", "replace")
    return (zlib.crc32(s.lower()) ^ 0xFFFFFFFF) & 0xFFFFFFFF


K = qbkey

# =========================================================================== QB
# Tipos (byte "tt" de la palabra de tipo)
T_INT, T_FLOAT, T_STR, T_STRW, T_F2, T_F3, T_SCRIPT, T_STRUCT, T_ARRAY, T_QBKEY, T_QBKEYSTR, T_STRPTR, T_QS = \
    0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0A, 0x0C, 0x0D, 0x1A, 0x1B, 0x1C
_ITEM_TYPES = {"integer": T_INT, "float": T_FLOAT, "string": T_STR, "stringw": T_STRW, "qbkey": T_QBKEY,
               "qbkeystring": T_QBKEYSTR, "qs": T_QS, "struct": T_STRUCT, "array": T_ARRAY,
               "floats2": T_F2, "floats3": T_F3}
_TYPE_NAMES = {v: k for k, v in _ITEM_TYPES.items()}
QB_HEADER_GH3 = bytes([0x1C, 0x08, 0x02, 0x04, 0x10, 0x04, 0x08, 0x0C, 0x0C, 0x08,
                       0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00])


def _pad4(b: bytes) -> bytes:
    return b + b"\x00" * (-len(b) % 4)


class _QBWriter:
    """Escribe QB en big endian, estilo de items de GH3 (idéntico a putQB de Onyx)."""

    def __init__(self):
        self.b = bytearray()

    def w32(self, v):
        self.b += struct.pack(">I", v & 0xFFFFFFFF)

    def i32(self, v):
        self.b += struct.pack(">i", int(v))

    def f32(self, v):
        self.b += struct.pack(">f", float(v))

    def tw(self, a, b, c, d):
        self.b += bytes((a, b, c, d))

    def item_tw(self, t):
        self.tw(0, 0x80 | t, 0, 0)

    def reserve(self):
        p = len(self.b)
        self.w32(0xDEADBEEF)
        return p

    def setp(self, p, v):
        self.b[p:p + 4] = struct.pack(">I", v & 0xFFFFFFFF)

    def fill(self, p):
        self.setp(p, len(self.b))

    def floats(self, fs):
        self.tw(0, 1, 0, 0)
        for f in fs:
            self.f32(f)

    def array(self, ary):
        """putQBArray: puntero al array + puntero «siguiente» (devuelto)."""
        p1 = self.reserve()
        p2 = self.reserve()
        self.fill(p1)
        self.subarray(ary)
        return p2

    def subarray(self, ary):
        kind, xs = ary[0], (ary[1] if len(ary) > 1 else [])
        if kind == "empty" or not xs:
            self.tw(0, 1, 0, 0)
            self.w32(0)
            self.w32(0)
            return
        t = _ITEM_TYPES[kind]
        self.tw(0, 1, t, 0)
        self.w32(len(xs))
        if len(xs) != 1:
            self.fill(self.reserve())

        def pointers_to(items, put_one):
            ps = [self.reserve() for _ in items]
            for p, x in zip(ps, items):
                self.fill(p)
                put_one(x)

        if kind in ("qbkey", "qbkeystring"):
            for k in xs:
                self.w32(K(k))
        elif kind in ("integer",):
            for n in xs:
                self.i32(n)
        elif kind == "qs":
            for n in xs:
                self.w32(n)
        elif kind == "float":
            for f in xs:
                self.f32(f)
        elif kind == "struct":
            pointers_to(xs, self.struct)
        elif kind == "array":
            pointers_to(xs, self.subarray)
        elif kind == "floats2" or kind == "floats3":
            pointers_to(xs, self.floats)
        elif kind == "string":
            pointers_to(xs, lambda s: self.b.extend(s + b"\x00"))
            self.b += b"\x00" * (-len(self.b) % 4)
        elif kind == "stringw":
            pointers_to(xs, lambda s: self.b.extend((s + "\x00").encode("utf-16-be")))
            self.b += b"\x00" * (-len(self.b) % 4)
        else:
            raise ValueError(kind)

    def struct(self, items):
        self.tw(0, 0, 1, 0)
        prev = self.reserve()
        for it in items:
            kind, key, val = it
            self.fill(prev)
            t = _ITEM_TYPES[kind]
            self.item_tw(t)
            self.w32(K(key))
            if kind in ("qbkey", "qbkeystring"):
                self.w32(K(val))
                prev = self.reserve()
            elif kind == "qs":
                self.w32(val)
                prev = self.reserve()
            elif kind == "integer":
                self.i32(val)
                prev = self.reserve()
            elif kind == "float":
                self.f32(val)
                prev = self.reserve()
            elif kind in ("string", "stringw"):
                start = self.reserve()
                prev = self.reserve()
                self.fill(start)
                data = val + b"\x00" if kind == "string" else (val + "\x00").encode("utf-16-be")
                self.b += _pad4(data)
            elif kind in ("floats2", "floats3"):
                start = self.reserve()
                prev = self.reserve()
                self.fill(start)
                self.floats(val)
            elif kind == "array":
                prev = self.array(val)
            elif kind == "struct":
                p1 = self.reserve()
                prev = self.reserve()
                self.fill(p1)
                self.struct(val)
            else:
                raise ValueError(kind)
        self.setp(prev, 0)

    def section(self, sec):
        kind, key, fid = sec[0], sec[1], sec[2]
        t = {"integer": T_INT, "array": T_ARRAY, "struct": T_STRUCT, "qbkey": T_QBKEY, "stringw": T_STRW,
             "script": T_SCRIPT, "qbkeystring": T_QBKEYSTR, "qs": T_QS, "float": T_FLOAT}[kind]
        self.tw(0, 0x20, t, 0)
        self.w32(K(key))
        self.w32(K(fid))
        if kind == "integer":
            self.i32(sec[3])
            self.w32(0)
        elif kind == "float":
            self.f32(sec[3])
            self.w32(0)
        elif kind in ("qbkey", "qbkeystring"):
            self.w32(K(sec[3]))
            self.w32(0)
        elif kind == "qs":
            self.w32(sec[3])
            self.w32(0)
        elif kind == "array":
            p = self.array(sec[3])
            self.setp(p, 0)
        elif kind == "struct":
            p = self.reserve()
            self.w32(0)
            self.fill(p)
            self.struct(sec[3])
        elif kind == "stringw":
            p = self.reserve()
            self.w32(0)
            self.fill(p)
            self.b += _pad4((sec[3] + "\x00").encode("utf-16-be"))
        elif kind == "script":
            checksum, dsize, data = sec[3]
            p = self.reserve()
            self.w32(0)
            self.fill(p)
            self.w32(checksum)
            self.w32(dsize)
            self.w32(len(data))
            self.b += _pad4(data)


def put_qb(sections) -> bytes:
    w = _QBWriter()
    w.w32(0)
    psize = w.reserve()
    w.b += QB_HEADER_GH3
    for s in sections:
        w.section(s)
    w.setp(psize, len(w.b))
    return bytes(w.b)


class _QBReader:
    def __init__(self, data):
        self.d = data
        self.maxpos = 0

    def u32(self, p):
        self.maxpos = max(self.maxpos, p + 4)
        return struct.unpack_from(">I", self.d, p)[0]

    def i32(self, p):
        self.maxpos = max(self.maxpos, p + 4)
        return struct.unpack_from(">i", self.d, p)[0]

    def f32(self, p):
        self.maxpos = max(self.maxpos, p + 4)
        return struct.unpack_from(">f", self.d, p)[0]

    def cstr(self, p):
        e = self.d.index(b"\x00", p)
        self.maxpos = max(self.maxpos, (e + 1 + 3) & ~3)
        return bytes(self.d[p:e])

    def wstr(self, p):
        e = p
        while self.d[e:e + 2] != b"\x00\x00":
            e += 2
        self.maxpos = max(self.maxpos, (e + 2 + 3) & ~3)
        return self.d[p:e].decode("utf-16-be")

    def floats(self, p, n):
        return tuple(self.f32(p + 4 + 4 * i) for i in range(n))

    def item_type(self, p):
        a, b, c, d = self.d[p:p + 4]
        self.maxpos = max(self.maxpos, p + 4)
        if b & 0x80:
            return b & 0x7F                    # estilo GH3
        if b == 1:
            return c                           # estilo GHWT (GH3 también lo lee)
        raise ValueError(f"palabra de tipo QB desconocida en {p:#x}")

    def struct(self, p):
        if bytes(self.d[p:p + 4]) != b"\x00\x00\x01\x00":
            raise ValueError(f"cabecera de struct inválida en {p:#x}")
        items = []
        ptr = self.u32(p + 4)
        guard = 0
        while ptr:
            guard += 1
            if guard > 100000:
                raise ValueError("struct QB en bucle")
            t = self.item_type(ptr)
            key = self.u32(ptr + 4)
            v = ptr + 8
            kind = _TYPE_NAMES.get(t)
            if kind is None:
                raise ValueError(f"tipo de item QB {t:#x} no soportado")
            if kind in ("qbkey", "qbkeystring", "qs"):
                items.append((kind, key, self.u32(v)))
                ptr = self.u32(v + 4)
            elif kind == "integer":
                items.append((kind, key, self.i32(v)))
                ptr = self.u32(v + 4)
            elif kind == "float":
                items.append((kind, key, self.f32(v)))
                ptr = self.u32(v + 4)
            elif kind == "string":
                items.append((kind, key, self.cstr(self.u32(v))))
                ptr = self.u32(v + 4)
            elif kind == "stringw":
                items.append((kind, key, self.wstr(self.u32(v))))
                ptr = self.u32(v + 4)
            elif kind in ("floats2", "floats3"):
                items.append((kind, key, self.floats(self.u32(v), 2 if kind == "floats2" else 3)))
                ptr = self.u32(v + 4)
            elif kind == "array":
                items.append((kind, key, self.subarray(self.u32(v))))
                ptr = self.u32(v + 4)
            elif kind == "struct":
                items.append((kind, key, self.struct(self.u32(v))))
                ptr = self.u32(v + 4)
        return items

    def subarray(self, p):
        t = self.d[p + 2]
        self.maxpos = max(self.maxpos, p + 4)
        n = self.u32(p + 4)
        if t == 0 or n == 0:
            self.u32(p + 8)
            return ("empty",)
        kind = _TYPE_NAMES[t]
        q = self.u32(p + 8) if n != 1 else p + 8
        if kind in ("qbkey", "qbkeystring", "qs"):
            return (kind, [self.u32(q + 4 * i) for i in range(n)])
        if kind == "integer":
            return (kind, [self.i32(q + 4 * i) for i in range(n)])
        if kind == "float":
            return (kind, [self.f32(q + 4 * i) for i in range(n)])
        ptrs = [self.u32(q + 4 * i) for i in range(n)]
        if kind == "struct":
            return (kind, [self.struct(x) for x in ptrs])
        if kind == "array":
            return (kind, [self.subarray(x) for x in ptrs])
        if kind in ("floats2", "floats3"):
            return (kind, [self.floats(x, 2 if kind == "floats2" else 3) for x in ptrs])
        if kind == "string":
            return (kind, [self.cstr(x) for x in ptrs])
        if kind == "stringw":
            return (kind, [self.wstr(x) for x in ptrs])
        raise ValueError(kind)


def parse_qb(data: bytes):
    """Lee un .qb big endian (GH3/GHWT). Devuelve la lista de secciones en el formato de put_qb."""
    r = _QBReader(data)
    size = struct.unpack_from(">I", data, 4)[0]
    pos = 28
    out = []
    end = min(size, len(data))
    while pos + 12 <= end:
        a, b, t, d = data[pos:pos + 4]
        if b not in (0x20, 0x04):
            raise ValueError(f"sección QB inválida en {pos:#x}")
        key, fid = r.u32(pos + 4), r.u32(pos + 8)
        v = pos + 12
        r.maxpos = v
        if t == T_INT:
            out.append(("integer", key, fid, r.i32(v)))
            r.u32(v + 4)
        elif t == T_FLOAT:
            out.append(("float", key, fid, r.f32(v)))
            r.u32(v + 4)
        elif t in (T_QBKEY, T_QBKEYSTR):
            out.append(("qbkey" if t == T_QBKEY else "qbkeystring", key, fid, r.u32(v)))
            r.u32(v + 4)
        elif t == T_QS:
            out.append(("qs", key, fid, r.u32(v)))
            r.u32(v + 4)
        elif t == T_ARRAY:
            out.append(("array", key, fid, r.subarray(r.u32(v))))
            r.u32(v + 4)
        elif t == T_STRUCT:
            out.append(("struct", key, fid, r.struct(r.u32(v))))
        elif t == T_STRW:
            out.append(("stringw", key, fid, r.wstr(r.u32(v))))
        elif t == T_SCRIPT:
            p = r.u32(v)
            checksum, dsize, csize = r.u32(p), r.u32(p + 4), r.u32(p + 8)
            body = bytes(data[p + 12:p + 12 + csize])
            r.maxpos = max(r.maxpos, p + 12 + ((csize + 3) & ~3))
            out.append(("script", key, fid, (checksum, dsize, body)))
        else:
            raise ValueError(f"tipo de sección QB {t:#x} no soportado")
        pos = (r.maxpos + 3) & ~3
    return out


# =========================================================================== PAK
def build_pak(nodes) -> bytes:
    """nodes: [(file_type, filename_key, filename_crc, data)] -> .pak (buildPak de Onyx)."""
    data_start = 0x1000

    def pad_len(n):
        return 0x10 + ((n + 15) // 16) * 16

    header = bytearray()
    pos = data_start
    for i, (ftype, fkey, fcrc, data) in enumerate(nodes):
        header += struct.pack(">IIIIIIII", K(ftype), (pos - 32 * i) & 0xFFFFFFFF, len(data), 0, K(fkey), K(fcrc),
                              0, 0)
        pos = pad_len(pos + len(data))
    if len(header) > data_start:
        raise ExportError("Demasiados archivos en el PAK.")
    out = bytearray(header) + b"\x00" * (data_start - len(header))
    for _, _, _, data in nodes:
        out += data + b"\x00" * (pad_len(len(data)) - len(data))
    out += b"\xAB" * 0xCF0
    return bytes(out)


def last_node():
    return (".last", "chunk.last", "chunk", b"\xAB" * 4)


def split_pak(pak: bytes):
    """Devuelve [(file_type, filename_key, filename_crc, data)] (sin el nodo .last)."""
    out = []
    i = 0
    last = K(".last")
    while True:
        p = 32 * i
        if p + 32 > len(pak):
            break
        ftype, off, size, _pk, fkey, fcrc, _u, _fl = struct.unpack_from(">IIIIIIII", pak, p)
        if ftype == last or ftype == 0:
            break
        start = off + p
        out.append((ftype, fkey, fcrc, bytes(pak[start:start + size])))
        i += 1
    return out


# =========================================================================== cifrado
_REV = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))
_GH3_CIPHER = b"5atu6w4zaw"


def gh3_encrypt(fsb: bytes) -> bytes:
    rev = fsb.translate(_REV)
    key = (_GH3_CIPHER * (len(rev) // len(_GH3_CIPHER) + 1))[:len(rev)]
    return (int.from_bytes(rev, "big") ^ int.from_bytes(key, "big")).to_bytes(len(rev), "big")


def gh3_decrypt(data: bytes) -> bytes:
    key = (_GH3_CIPHER * (len(data) // len(_GH3_CIPHER) + 1))[:len(data)]
    x = (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(len(data), "big")
    return x.translate(_REV)


# =========================================================================== FSB3 (MP3)
def build_fsb3_mp3(streams) -> bytes:
    """streams: [(nombre, mp3_bytes, frames, rate, channels)] -> FSB3 v3.1 (mp3sToFSB3 de Onyx)."""
    headers = bytearray()
    for name, mp3, frames, rate, ch in streams:
        nm = name.encode("ascii", "replace")[:30]
        headers += struct.pack("<H", 80) + nm + b"\x00" * (30 - len(nm))
        headers += struct.pack("<IIIIII", frames, len(mp3), 0, max(0, frames - 1), 0x240, rate)
        headers += struct.pack("<HHHH", 255, 128, 255, ch)
        headers += struct.pack(">II", 0x803F, 0x401C46)
        headers += struct.pack("<II", 0, 0)
    out = bytearray(b"FSB3")
    out += struct.pack("<IIIII", len(streams), len(headers), sum(len(s[1]) for s in streams), 0x30001, 0)
    out += headers
    for s in streams:
        out += s[1]
    return bytes(out)


def parse_fsb3(fsb: bytes):
    assert fsb[:4] == b"FSB3"
    n, hsize, dsize, ver, _ = struct.unpack_from("<IIIII", fsb, 4)
    p, songs = 24, []
    for _ in range(n):
        hs = struct.unpack_from("<H", fsb, p)[0]
        name = fsb[p + 2:p + 32].split(b"\x00")[0].decode("ascii", "replace")
        frames, size, ls, le, mode, rate = struct.unpack_from("<IIIIII", fsb, p + 32)
        ch = struct.unpack_from("<H", fsb, p + 62)[0]
        songs.append({"name": name, "frames": frames, "size": size, "mode": mode, "rate": rate, "channels": ch})
        p += hs
    q = 24 + hsize
    for s in songs:
        s["data"] = fsb[q:q + s["size"]]
        q += s["size"]
    return songs


# =========================================================================== audio (FFmpeg)
def _ffmpeg():
    from .paths import find_ffmpeg
    ff = find_ffmpeg()
    if not ff:
        raise ExportError("No se encontró FFmpeg.")
    return ff


def encode_mp3(src, shift_s=0.0, start=None, length=None, fades=None, cancel=None) -> bytes:
    """MP3 128 kbps, 48 kHz estéreo, con cabecera Info (como Onyx para GH3).

    shift_s > 0 añade silencio al inicio; < 0 recorta. start/length recortan (vista previa)."""
    cmd = [_ffmpeg(), "-v", "error", "-nostdin"]
    if shift_s < 0:
        cmd += ["-ss", f"{-shift_s:.4f}"]
    if start is not None:
        cmd += ["-ss", f"{max(0.0, start):.3f}"]
    if length is not None:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-i", str(src), "-vn", "-map_metadata", "-1", "-ac", "2", "-ar", "48000"]
    filters = []
    if shift_s > 0:
        filters.append(f"adelay={int(round(shift_s * 1000))}:all=1")
    if fades:
        fi, fo, total = fades
        filters.append(f"afade=t=in:d={fi}")
        filters.append(f"afade=t=out:st={max(0.0, total - fo):.3f}:d={fo}")
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd += ["-c:a", "libmp3lame", "-b:a", "128k", "-compression_level", "5", "-write_xing", "1",
            "-id3v2_version", "0", "-write_id3v1", "0", "-f", "mp3", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise ExportError("No se pudo codificar el audio MP3 para Xbox 360: "
                          + r.stderr.decode("utf-8", "replace")[-300:])
    if cancel is not None:
        cancel.check()
    return r.stdout


def mp3_frames(mp3: bytes) -> int:
    """Número de muestras (por canal) que decodifica el MP3, como lo cuenta FFmpeg."""
    r = subprocess.run([_ffmpeg(), "-v", "error", "-nostdin", "-f", "mp3", "-i", "-", "-f", "s16le", "-ac", "2",
                        "-ar", "48000", "-"], input=mp3, capture_output=True)
    if r.returncode != 0:
        raise ExportError("No se pudo leer el MP3 generado.")
    return len(r.stdout) // 4


# =========================================================================== chart -> QB
def _short_name(num, title, artist):
    def part(s):
        return "".join(c for c in (s or "").lower() if c.isascii() and c.isalnum())
    return ("o" + str(num) + "_" + part(title) + "_" + part(artist))[:26].rstrip("_")


def song_number(title, artist):
    return 1000000000 + zlib.crc32(f"{title}\x00{artist}".encode("utf-8")) % 1000000000


class GH3Timing:
    """Tiempo GH3 (ms) de cada tick de la chart, con el relleno inicial que exige GH3 (≥3 s antes de la 1.ª nota)."""

    def __init__(self, chart, audio_len_s):
        tm = chart.tempo
        res = tm.res
        self.tm = tm
        self.res = res
        self.iv = tm.time_at(2 * res) - tm.time_at(res)           # duración de un beat (tempo principal)
        meter = tm.time_sigs[-1][1]
        first = min((n.tick for d in DIFFICULTIES for n in chart.notes[d]), default=0)
        need = max(0.0, 3.0 - tm.time_at(first))
        k = meter * math.ceil(need / (meter * self.iv) - 1e-9) if need > 0 else 0
        self.pre_beats = k
        self.pad = k * self.iv                                    # segundos de silencio añadidos
        self.end_s = self.pad + audio_len_s

    def sec(self, tick):
        return self.tm.time_at(tick) + self.pad

    def ms(self, tick):
        return int(math.floor(self.sec(tick) * 1000))

    def fretbars_and_sigs(self, end_tick):
        tm, res = self.tm, self.res
        bars, sigs = [], []
        for j in range(self.pre_beats):
            bars.append(int(math.floor(j * self.iv * 1000)))
        if self.pre_beats:
            meter = tm.time_sigs[-1][1]
            sigs.append((0, meter, 4))
        ts = tm.time_sigs
        tick = 0
        end_sec = self.end_s
        i = 0
        done = False
        while not done:
            seg_start, num, exp = ts[i]
            seg_end = ts[i + 1][0] if i + 1 < len(ts) else None
            unit = res * 4 // (2 ** exp)
            sigs.append((self.ms(seg_start), num, 2 ** exp))
            tick = seg_start
            while seg_end is None or tick < seg_end:
                for b in range(num):
                    t = tick + b * unit
                    bars.append(self.ms(t))
                    if self.sec(t) >= end_sec:
                        done = True
                        break
                if done:
                    break
                tick += num * unit
                if seg_end is None and self.sec(tick) > end_sec + 60:
                    done = True
                    break
            i += 1
            if i >= len(ts):
                break
        # quitar duplicados de tiempo y dejar solo uno pasado el final
        clean = []
        for b in bars:
            if not clean or b > clean[-1]:
                clean.append(b)
        out = []
        for b in clean:
            out.append(b)
            if b >= int(end_sec * 1000):
                break
        if out and out[0] != 0:
            out.insert(0, 0)
        sigs2 = []
        for s in sigs:
            if not sigs2 or s[0] > sigs2[-1][0]:
                sigs2.append(s)
            else:
                sigs2[-1] = s
        return out, sigs2


def _track_notes(chart, diff, timing):
    by_tick = {}
    for n in chart.notes[diff]:
        by_tick.setdefault(n.tick, []).append(n)
    sustain_threshold = int(math.floor(timing.iv / 2 * 1000))
    trim = sustain_threshold // 2
    out = []
    for tick in sorted(by_tick):
        grp = by_tick[tick]
        pos = timing.ms(tick)
        length = max(n.length for n in grp)
        ln = timing.ms(tick + length) - pos + trim if length else 1
        bits = 0
        for n in grp:
            bits |= 1 << n.fret
        out.append((pos, ln, bits))
    return out


def _spans(chart, diff, timing):
    ticks = sorted({n.tick for n in chart.notes[diff]})
    out = []
    for t, ln in chart.star_power.get(diff, []):
        cnt = sum(1 for x in ticks if t <= x < t + ln)
        a = timing.ms(t)
        out.append((a, timing.ms(t + ln) - a, cnt))
    return out


def make_mid_qb(chart, dlc_id, timing):
    """Secciones del <id>.mid.qb (makeMidQB de Onyx)."""
    file_key = K(f"songs\\{dlc_id}.mid.qb")
    secs = []

    def section(suffix, ary):
        secs.append(("array", K(dlc_id + suffix), file_key, ary))

    def triples(rows):
        return ("array", [("integer", list(r)) for r in rows]) if rows else ("empty",)

    def ints(xs):
        return ("integer", list(xs)) if xs else ("empty",)

    end_tick = chart.end_tick()
    end_ms = int(timing.end_s * 1000)
    part_names = {"Easy": "easy", "Medium": "medium", "Hard": "hard", "Expert": "expert"}
    for prefix in ("", "rhythm_", "guitarcoop_", "rhythmcoop_"):
        for d in DIFFICULTIES:
            name = prefix + part_names[d]
            if prefix == "":
                notes = _track_notes(chart, d, timing)
                sp = _spans(chart, d, timing)
            else:
                notes, sp = [], []
                if prefix == "rhythm_":            # nota de relleno: GH3 alarga la canción hasta aquí
                    notes = [(end_ms, 1, 1)]
            section("_song_" + name, ints([v for r in notes for v in r]))
            section("_" + name + "_star", triples(sp))
            section("_" + name + "_starbattlemode", triples(sp))
    for s in ("_faceoffp1", "_faceoffp2", "_bossbattlep1", "_bossbattlep2"):
        section(s, ("empty",))
    bars, sigs = timing.fretbars_and_sigs(end_tick)
    section("_timesig", triples(sigs))
    section("_fretbars", ints(bars))
    markers = []
    for sec in sorted(chart.sections):
        label = sec[1] if len(sec) > 1 else "Section"
        text = "".join(c for c in label if ord(c) < 128) or "Section"
        markers.append([("integer", "time", timing.ms(sec[0])), ("stringw", "marker", text)])
    section("_markers", ("struct", markers) if markers else ("empty",))
    for kind in ("_scripts", "_anim", "_triggers", "_cameras", "_lightshow", "_crowd", "_drums",
                 "_performance"):
        section(kind + "_notes", ("empty",))
    for kind in ("_scripts", "_anim", "_triggers", "_cameras", "_lightshow", "_crowd", "_drums",
                 "_performance"):
        section(kind, ("empty",))
    return file_key, secs


def song_props(dlc_id, title, artist, year=""):
    return [
        ("qbkey", "checksum", K(dlc_id)),
        ("string", "name", dlc_id.encode("ascii")),
        ("stringw", "title", title),
        ("stringw", "artist", artist),
        ("stringw", "year", f", {year}" if year else ""),
        ("qbkeystring", "artist_text", "artist_text_by"),
        ("integer", "original_artist", 1),
        ("qbkey", "version", "gh3"),
        ("integer", "leaderboard", 1),
        ("integer", "gem_offset", 0),
        ("integer", "input_offset", 0),
        ("qbkey", "singer", "none"),
        ("qbkey", "keyboard", "false"),
        ("integer", "band_playback_volume", 0),
        ("integer", "guitar_playback_volume", 0),
        ("string", "countoff", b"HiHat01"),
        ("integer", "rhythm_track", 0),
    ]


TIER_TITLE = {"": "Downloaded songs", "_f": "Chansons téléchargées", "_g": "Heruntergel. Songs",
              "_i": "Canzoni scaricate", "_s": "Temas descargados"}


def text_pak(dl, songs, lang="", other_nodes=()):
    """dlNNNN_text*.pak.xen: lista de canciones descargables. songs = [(song_key, props_items)]."""
    unk1 = K(f"1o99lm\\{dl}.qb")
    unk2 = K(f"7buqvk{dl}")
    ids = [k for k, _ in songs]
    qb = put_qb([
        ("struct", "GH3_Download_Songs", unk1, [
            ("string", "prefix", b"download"),
            ("integer", "num_tiers", 1),
            ("struct", "tier1", [
                ("stringw", "title", TIER_TITLE.get(lang, TIER_TITLE[""])),
                ("array", "songs", ("qbkey", ids)),
                ("qbkey", 0, "unlockall"),
                ("qbkey", "level", "load_z_artdeco"),
            ]),
        ]),
        ("array", "download_songlist", unk1, ("qbkey", ids)),
        ("struct", "download_songlist_props", unk1, [("struct", k, items) for k, items in songs]),
    ])
    return build_pak(list(other_nodes) + [(".qb", unk1, unk2, qb), last_node()])


def mystery_pak(dl, script_qb=None):
    if script_qb is None:
        script_qb = (RESOURCES / "gh3-mystery-script.qb").read_bytes()
    unk1 = K(f"1ni76fm\\{dl}.qb")
    return build_pak([(".qb", unk1, K(dl), script_qb), last_node()])


def dat_file(dlc_id, fsb_len, n_streams):
    out = bytearray(struct.pack(">II", n_streams, fsb_len))
    for idx, slot in enumerate(["preview", "song", "guitar", "rhythm"][:n_streams]):
        out += struct.pack(">IIIII", K(f"{dlc_id}_{slot}"), idx, 0, 0, 0)
    return bytes(out)


# =========================================================================== STFS (LIVE)
DATA_START = 0xC000


def _real_block(b):
    return b + ((b // 0xAA) + 1 if b >= 0xAA else 0) + ((b // 0x70E4) + 1 if b >= 0x70E4 else 0)


def _l0_table_real(k):
    return -1 if k == 0 else _real_block(k * 0xAA) - 1


def _png(size=64):
    """Miniatura PNG propia: 5 círculos de colores de traste sobre fondo oscuro."""
    cols = [(46, 204, 113), (239, 68, 68), (250, 204, 21), (59, 130, 246), (251, 146, 60)]
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            px = (20, 17, 31)
            for i, c in enumerate(cols):
                cx = size * (0.14 + 0.18 * i)
                cy = size * (0.62 - 0.08 * (i % 2))
                if (x - cx) ** 2 + (y - cy) ** 2 <= (size * 0.075) ** 2:
                    px = c
            if size * 0.2 < y < size * 0.27 and size * 0.1 < x < size * 0.9:
                px = (255, 61, 90)
            row += bytes(px)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def _utf16_fixed(s, n):
    b = (s or "").encode("utf-16-be")[:n]
    return b + b"\x00" * (n - len(b))


def build_stfs_live(files, names, title_id=GH3_TITLE_ID, title_name="Guitar Hero 3", thumb=None) -> bytes:
    """Paquete STFS «LIVE» (makeCONGeneral de Onyx con createLIVE): files = [(nombre, bytes)] en la raíz.

    La firma RSA queda en ceros (paquete sin firmar, para consolas RGH/JTAG)."""
    thumb = thumb or _png()
    if len(thumb) > 0x4000:
        raise ExportError("Miniatura demasiado grande.")
    nfiles = len(files)
    list_blocks = (nfiles + 1) // 64 + 1
    file_blocks = [max(1, (len(d) + 0xFFF) // 0x1000) if len(d) else 0 for _, d in files]
    total = list_blocks + sum(file_blocks)
    if total >= 0x70E4:
        raise ExportError("Paquete demasiado grande (más de ~115 MB).")
    # --- bloques de datos: tabla de archivos + archivos (consecutivos) ---
    blocks = []          # (bytes 0x1000, tiene_siguiente)
    entries = bytearray()
    first = list_blocks
    for (name, data), nb in zip(files, file_blocks):
        nm = name.encode("ascii")
        if len(nm) > 0x28:
            raise ExportError(f"Nombre de archivo demasiado largo para STFS: {name}")
        entries += nm + b"\x00" * (0x28 - len(nm))
        entries += bytes([len(nm) | 0x40])                          # consecutivo
        entries += nb.to_bytes(3, "little") * 2 + (first if nb else 0).to_bytes(3, "little")
        entries += struct.pack(">hI", -1, len(data)) + struct.pack("<II", 0x20006F2D, 0x20006F2D)
        first += nb
    entries += b"\x00" * 64                                          # entrada nula final
    entries += b"\x00" * (list_blocks * 0x1000 - len(entries))
    for i in range(list_blocks):
        blocks.append((entries[i * 0x1000:(i + 1) * 0x1000], i + 1 < list_blocks))
    for (name, data), nb in zip(files, file_blocks):
        for i in range(nb):
            chunk = data[i * 0x1000:(i + 1) * 0x1000]
            blocks.append((chunk + b"\x00" * (0x1000 - len(chunk)), i + 1 < nb))
    assert len(blocks) == total
    # --- disposición real con tablas de hash ---
    n_l0 = (total + 0xA9) // 0xAA
    use_l1 = total >= 0xAA
    max_real = max(_real_block(total - 1), 0xAA if use_l1 else -1)
    body = bytearray((max_real + 2) * 0x1000)                        # desde 0xB000 (bloque real -1)

    def at(real):
        return (real + 1) * 0x1000

    for b, (data, has_next) in enumerate(blocks):
        body[at(_real_block(b)):at(_real_block(b)) + 0x1000] = data
    for k in range(n_l0):
        t = at(_l0_table_real(k))
        for j in range(0xAA):
            b = k * 0xAA + j
            if b >= total:
                break
            data, has_next = blocks[b]
            rec = hashlib.sha1(data).digest() + b"\x80" + ((b + 1) if has_next else 0xFFFFFF).to_bytes(3, "big")
            body[t + j * 0x18:t + (j + 1) * 0x18] = rec
    if use_l1:
        t1 = at(0xAA)
        for k in range(n_l0):
            l0 = bytes(body[at(_l0_table_real(k)):at(_l0_table_real(k)) + 0x1000])
            body[t1 + k * 0x18:t1 + k * 0x18 + 0x14] = hashlib.sha1(l0).digest()
        body[t1 + 0xFF0:t1 + 0xFF4] = struct.pack(">i", min(0xAA * 0xAA, total))
        top = bytes(body[t1:t1 + 0x1000])
    else:
        top = bytes(body[0:0x1000])
    content = bytes(body)
    # --- cabecera + metadatos ---
    h = bytearray(0xB000)
    h[0:4] = b"LIVE"
    md = bytearray()
    lic = [(-1, 1, 1), (-1, 1, 0)] + [(0, 0, 0)] * 14
    for lid, bits, flags in lic:
        md += struct.pack(">qii", lid, bits, flags)
    md += b"\x00" * 0x14                                             # SHA1 de cabecera (después)
    md += struct.pack(">IIiqIiiI", 0xAD0E, 0x2, 2, len(content), 0, 0, 0, title_id)
    md += bytes([0, 0, 0, 0]) + struct.pack(">I", 0) + b"\x00" * 5 + b"\x00" * 8
    desc = bytes([0x24, 0, 1]) + struct.pack("<h", list_blocks) + (0).to_bytes(3, "little")
    desc += hashlib.sha1(top).digest() + struct.pack(">ii", total, 0)
    md += desc
    md += struct.pack(">iqIi", 0, 0, 0, 0) + b"\x00" * 0x4C + b"\x00" * 0x14
    nm9 = (list(names) + [""] * 9)[:9]
    for n in nm9:
        md += _utf16_fixed(n, 0x100)
    md += b"\x00" * 0x900                                            # descripciones
    md += _utf16_fixed("", 0x80) + _utf16_fixed(title_name, 0x80)
    md += bytes([0xC0]) + struct.pack(">ii", len(thumb), len(thumb))
    md += thumb + b"\x00" * (0x4000 - len(thumb)) + thumb + b"\x00" * (0x4000 - len(thumb))
    assert 0x22C + len(md) == 0x971A, hex(0x22C + len(md))
    h[0x22C:0x22C + len(md)] = md
    h[0x32C:0x340] = hashlib.sha1(bytes(h[0x344:0xB000])).digest()
    return bytes(h) + content


class STFSReader:
    """Lector de paquetes STFS (CON/LIVE/PIRS) para extraer sus archivos y verificar hashes."""

    def __init__(self, data: bytes):
        self.d = data
        if data[:4] not in (b"LIVE", b"CON ", b"PIRS"):
            raise ExportError("No es un paquete de Xbox 360 (STFS).")
        self.header_size = struct.unpack_from(">I", data, 0x340)[0]
        self.content_type = struct.unpack_from(">I", data, 0x344)[0]
        self.title_id = struct.unpack_from(">I", data, 0x360)[0]
        self.shift = 0 if ((self.header_size + 0xFFF) & 0xF000) >> 12 == 0xB else 1
        d = 0x379
        self.ft_count = struct.unpack_from("<h", data, d + 3)[0]
        self.ft_block = int.from_bytes(data[d + 5:d + 8], "little")
        self.top_hash = data[d + 8:d + 0x1C]
        self.total = struct.unpack_from(">i", data, d + 0x1C)[0]
        self.names = [data[0x411 + i * 0x100:0x411 + (i + 1) * 0x100].decode("utf-16-be").split("\x00")[0]
                      for i in range(9)]

    def real(self, b):
        s = self.shift
        r = b
        if b >= 0xAA:
            r += ((b // 0xAA) + 1) << s
        if b >= 0x70E4:
            r += ((b // 0x70E4) + 1) << s
        return r

    def block(self, b):
        o = DATA_START + self.real(b) * 0x1000
        return self.d[o:o + 0x1000]

    def hash_record(self, b):
        s = self.shift
        t = (b // 0xAA) * (0xAB if s == 0 else 0xAC)
        if b >= 0xAA:
            t += ((b // 0x70E4) + 1) << s
        if b >= 0x70E4:
            t += 1 << s
        t -= 1 << s
        o = DATA_START + t * 0x1000 + (b % 0xAA) * 0x18
        rec = self.d[o:o + 0x18]
        if s == 1 and (rec[0x14] if len(rec) > 0x14 else 0) < 0x80:
            o += 0x1000
            rec = self.d[o:o + 0x18]
        return rec

    def _chain(self, first, count, consecutive):
        out, b = [], first
        for _ in range(count):
            out.append(b)
            if consecutive:
                b += 1
            else:
                b = int.from_bytes(self.hash_record(b)[0x15:0x18], "big")
        return out

    def files(self):
        raw = b"".join(self.block(b) for b in self._chain(self.ft_block, self.ft_count, False))
        entries = []
        for i in range(0, len(raw), 64):
            e = raw[i:i + 64]
            if not e[0]:
                break
            flags = e[0x28]
            name = e[:flags & 0x3F].decode("latin-1")
            nb = int.from_bytes(e[0x29:0x2C], "little")
            first = int.from_bytes(e[0x2F:0x32], "little")
            path = struct.unpack_from(">h", e, 0x32)[0]
            size = struct.unpack_from(">I", e, 0x34)[0]
            entries.append({"name": name, "dir": bool(flags & 0x80), "consecutive": bool(flags & 0x40),
                            "blocks": nb, "first": first, "path": path, "size": size})
        return entries

    def read(self, entry):
        data = b"".join(self.block(b) for b in self._chain(entry["first"], entry["blocks"], entry["consecutive"]))
        return data[:entry["size"]]

    def root_files(self):
        return {e["name"]: self.read(e) for e in self.files() if not e["dir"]}

    def verify(self):
        """Comprueba SHA1 de cabecera y de cada bloque de datos."""
        if hashlib.sha1(self.d[0x344:0xB000]).digest() != self.d[0x32C:0x340]:
            return False
        for b in range(self.total):
            rec = self.hash_record(b)
            if hashlib.sha1(self.block(b)).digest() != rec[:0x14]:
                return False
        return True


# =========================================================================== paquete completo
def build_gh3live(chart, info, out_path, preview_start=None, progress=None, cancel=None):
    """Crea el archivo «<Título>_gh3live» desde la chart y el audio original."""
    p = progress or (lambda f, m="": None)
    title = info.title or Path(info.path).stem
    artist = info.artist or "Desconocido"
    num = song_number(title, artist)
    dlc_id = _short_name(num, title, artist)
    dl = f"dl{num}"
    timing = GH3Timing(chart, max(1.0, info.duration - chart.offset_s))
    p(0.05, "Xbox 360: codificando audio MP3…")
    shift = timing.pad - chart.offset_s
    song_mp3 = encode_mp3(info.path, shift_s=shift - MP3_DELAY_S, cancel=cancel)
    p(0.45, "Xbox 360: vista previa…")
    ps = preview_start if preview_start is not None else max(0.0, info.duration / 2 - 15)
    ps = max(0.0, min(ps, max(0.0, info.duration - 30)))
    prev_mp3 = encode_mp3(info.path, start=ps, length=30, fades=(2, 5, 30), cancel=cancel)
    p(0.6, "Xbox 360: preparando FSB…")
    streams = [("preview.mp3", prev_mp3, mp3_frames(prev_mp3), 48000, 2),
               ("song.mp3", song_mp3, mp3_frames(song_mp3), 48000, 2)]
    fsb_xen = gh3_encrypt(build_fsb3_mp3(streams))
    dat = dat_file(dlc_id, len(fsb_xen), len(streams))
    p(0.75, "Xbox 360: chart en formato GH3…")
    file_key, secs = make_mid_qb(chart, dlc_id, timing)
    song_pak = build_pak([(".qb", file_key, K(dlc_id), put_qb(secs)), last_node()])
    props = song_props(dlc_id, title, artist, info.year)
    files = [(f"{dlc_id}.fsb.xen", fsb_xen), (f"{dlc_id}.dat.xen", dat), (f"{dl}.pak.xen", mystery_pak(dl))]
    files.append((f"{dl}_text.pak.xen", text_pak(dl, [(K(dlc_id), props)], "")))
    files.append((f"{dlc_id}_song.pak.xen", song_pak))
    for lang in ("_f", "_g", "_i", "_s"):
        files.append((f"{dl}_text{lang}.pak.xen", text_pak(dl, [(K(dlc_id), props)], lang)))
    names = [f"{title} by {artist}", "", f"„{title}“ von {artist}", f"{title} par {artist}",
             f"{title} de {artist}", f"{title} degli {artist}"]
    p(0.9, "Xbox 360: empaquetando (STFS LIVE)…")
    pkg = build_stfs_live(files, names)
    Path(out_path).write_bytes(pkg)
    p(1.0, "Paquete GH3Live listo")
    return {"dlc_id": dlc_id, "dl": dl, "files": [f for f, _ in files], "pad_s": timing.pad,
            "notes": {d: len(chart.notes[d]) for d in DIFFICULTIES}}


# =========================================================================== gh3_custom_cache
def _lang_of(name):
    n = name.lower()
    for suf, lang in (("_text_f.pak.xen", "_f"), ("_text_g.pak.xen", "_g"), ("_text_i.pak.xen", "_i"),
                      ("_text_s.pak.xen", "_s"), ("_text.pak.xen", "")):
        if n.endswith(suf) and n.startswith("dl"):
            return lang
    return None


def read_package_songs(data: bytes):
    """Extrae de un paquete GH3 sus canciones (por idioma), otros nodos de texto y la versión de script."""
    st = STFSReader(data)
    langs = {}
    script = None
    for name, content in st.root_files().items():
        lang = _lang_of(name)
        if lang is not None:
            songs, others = [], []
            for ftype, fkey, fcrc, nd in split_pak(content):
                parsed = None
                if ftype == K(".qb"):
                    try:
                        parsed = parse_qb(nd)
                    except Exception:
                        parsed = None
                props = [s for s in (parsed or []) if s[0] == "struct" and s[1] in (
                    K("download_songlist_props"), K("permanent_songlist_props"))]
                if props:
                    for sec in props:
                        songs += [(it[1], it[2]) for it in sec[3] if it[0] == "struct"]
                else:
                    others.append((ftype, fkey, fcrc, nd))
            langs.setdefault(lang, {"songs": [], "others": []})
            langs[lang]["songs"] += songs
            langs[lang]["others"] += others
        elif name.lower().startswith("dl") and name.lower().endswith(".pak.xen") and "_song" not in name.lower():
            dlname = name.lower()[:-len(".pak.xen")]
            for ftype, fkey, fcrc, nd in split_pak(content):
                if ftype == K(".qb") and fkey == K(f"1ni76fm\\{dlname}.qb"):
                    try:
                        for s in parse_qb(nd):
                            if s[0] == "integer" and s[1] == K("dlc_script_version"):
                                if script is None or s[3] > script[0]:
                                    script = (s[3], nd)
                    except Exception:
                        pass
    return langs, script, st


def _song_sort_key(items):
    t = next((v for k_, key, v in items if k_ == "stringw" and key == K("title")), "")
    a = next((v for k_, key, v in items if k_ == "stringw" and key == K("artist")), "")
    return (t.lower(), a.lower())


def build_custom_cache(packages, out_path, progress=None):
    """gh3_custom_cache: une las listas de canciones de varios paquetes GH3 en una sola base de datos."""
    p = progress or (lambda f, m="": None)
    merged = {lang: {"songs": {}, "others": {}} for lang in TIER_TITLE}
    script = None
    count = 0
    for i, path in enumerate(packages):
        p(0.8 * i / max(1, len(packages)), f"Leyendo {Path(path).name}…")
        data = Path(path).read_bytes()
        try:
            langs, sc, st = read_package_songs(data)
        except Exception as e:
            raise ExportError(f"«{Path(path).name}» no es un paquete GH3 válido: {e}")
        if st.title_id != GH3_TITLE_ID:
            raise ExportError(f"«{Path(path).name}» no es de Guitar Hero III (Title ID {st.title_id:08X}).")
        if sc and (script is None or sc[0] > script[0]):
            script = sc
        for lang, v in langs.items():
            for k, items in v["songs"]:
                merged[lang]["songs"].setdefault(k, items)
            for node in v["others"]:
                merged[lang]["others"].setdefault(node[1], node)
        count = len(merged[""]["songs"])
    if not merged[""]["songs"]:
        raise ExportError("Ninguno de los archivos contiene canciones de GH3.")
    dl = "dl2000000000"
    files = [(f"{dl}.pak.xen", mystery_pak(dl, script[1] if script else None))]
    for lang in ("", "_f", "_g", "_i", "_s"):
        src = merged[lang] if merged[lang]["songs"] else merged[""]
        songs = sorted(src["songs"].items(), key=lambda kv: _song_sort_key(kv[1]))
        files.append((f"{dl}_text{lang}.pak.xen", text_pak(dl, songs, lang, list(src["others"].values()))))
    pkg = build_stfs_live(files, ["GH3 Customs Database"] * 6)
    Path(out_path).write_bytes(pkg)
    p(1.0, "gh3_custom_cache listo")
    return count


def is_gh3_package(path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(0x364)
        return head[:4] in (b"LIVE", b"CON ") and struct.unpack_from(">I", head, 0x360)[0] == GH3_TITLE_ID
    except (OSError, struct.error):
        return False


def find_packages(folder):
    """Paquetes GH3 de una carpeta (sin incluir el propio gh3_custom_cache)."""
    out = []
    for p in sorted(Path(folder).iterdir()):
        if p.is_file() and p.name.lower() != "gh3_custom_cache" and is_gh3_package(p):
            try:
                names = STFSReader(p.read_bytes()).files()
            except Exception:
                continue
            if any(e["name"].lower().endswith("_song.pak.xen") for e in names):
                out.append(p)
    return out
