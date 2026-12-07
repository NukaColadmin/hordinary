"""Les diapositives LinkedIn du banc du juge, version pixel : la charte des textures du jeu.

Memes donnees et memes constats que `judge_linkedin.py`, mais dessines **pixel par pixel** sur une
toile de 270 x 338 — la grille des tuiles de 32 du jeu — puis agrandis huit fois sans lissage. Le sol
est la vraie tuile d'asphalte (`Assets/Floors`), les icones sont les vrais objets (`Assets/Items`), le
cadre reprend le metal rouille de `Assets/UI`. Le texte passe par une police bitmap 5 x 7 ecrite ici :
une police vectorielle lissee jurerait a cote des sprites.

Aucun navigateur pour les PNG : decodage et encodage PNG a la main (zlib), pour ne pas ajouter de
dependance au service. Edge ne sert qu'a reunir les cinq images en un carrousel PDF.

    python -m evals.judge_linkedin_pixel          # depuis service/, apres un passage --live
    python -m evals.judge_linkedin_pixel --gif    # plus une version animee de chaque image (gif/)
"""

from __future__ import annotations

import math
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from evals.judge_bench import HERE, load_scores
from evals.judge_linkedin import edge

ASSETS = HERE.parents[1] / "Assets"
OUT = HERE / "linkedin" / "pixel"
CW, CH, ZOOM = 270, 338, 8
GIF_FRAMES, GIF_LEVELS, GIF_ZOOM = 50, 4, 4  # 1080 x 1352 : la largeur d'un post, et un fichier qui reste leger

# --- La palette, relevee sur les textures du jeu ---------------------------------------------------

INK = (42, 34, 32)          # contour des sprites
CREAM = (239, 226, 200)
BEIGE = (217, 198, 167)     # fond des panneaux de l'interface
BEIGE_HI = (233, 220, 192)
BEIGE_LO = (190, 170, 136)
METAL = ((169, 165, 161), (139, 135, 132), (95, 91, 88))
RUST = ((181, 96, 42), (142, 63, 28))
YELLOW = (240, 198, 74)
FAMILY = {  # (clair, plein, sombre)
    "decision": ((121, 169, 214), (74, 127, 181), (47, 90, 134)),
    "llm": ((224, 138, 74), (196, 98, 45), (142, 63, 28)),
}
SAGE, SAGE_INK = (200, 208, 160), (93, 110, 56)

# --- Police bitmap 5 x 7 (largeur variable ; les lignes au-dela de sept sont l'accent, au-dessus) -----

GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "J": ["..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    ".": ["..", "..", "..", "..", "..", "##", "##"],
    ",": ["..", "..", "..", "..", "##", ".#", "#."],
    ":": ["..", "##", "##", "..", "##", "##", ".."],
    "-": ["...", "...", "...", "###", "...", "...", "..."],
    "=": [".....", ".....", "#####", ".....", "#####", ".....", "....."],
    "×": [".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "....."],
    "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
    "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
    "$": ["..#..", ".####", "#.#..", ".###.", "..#.#", "####.", "..#.."],
    "(": [".#.", "#..", "#..", "#..", "#..", "#..", ".#."],
    ")": [".#.", "..#", "..#", "..#", "..#", "..#", ".#."],
    " ": ["...", "...", "...", "...", "...", "...", "..."],
    "É": ["...#.", "..#..", "#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "È": [".#...", "..#..", "#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "Û": ["..#..", ".#.#.", ".....", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
}

NAMES = {
    "typesafe/jev-1.14": "JEV 1.14", "liquid/d1.2-ultra": "LIQUID ULTRA", "liquid/d1.2": "LIQUID D1.2",
    "microsoft/microsoft-decision-1.1": "MS DECISION", "perplexity/pplx-decider-v1.2": "PPLX DECIDER",
    "google/gemini-decision-1": "GEMINI DEC 1", "baseten/mammoth-1": "MAMMOTH 1", "nace-ai/drex-max": "DREX MAX",
    "morph/reflex": "MORPH REFLEX", "deepseek/deepseek-v4.1-flash": "DEEPSEEK V4.1",
    "deepseek/deepseek-v4.1-flash-1017": "DEEPSEEK 1017", "tencent/hy4-flash": "TENCENT HY4",
    "openai/gpt-6-luna": "GPT-6 LUNA", "xiaomi/mimo-v2.6-flash": "MIMO FLASH", "google/gemini-4-carbon": "GEMINI CARBON",
}


def name(s) -> str:
    return NAMES.get(s.model, s.model.split("/", 1)[1].upper())


def pct(v: float) -> str:
    return f"{v * 100:.0f}%"


def money(v: float) -> str:
    digits = max(2, 1 - math.floor(math.log10(abs(v)))) if v else 2
    return f"{v:.{digits}f}".replace(".", ",") + "$"


def ms(v: float) -> str:
    return f"{v / 1000:.1f}".replace(".", ",") + "S" if v >= 1000 else f"{v:.0f}MS"


def times(a: float, b: float) -> str:
    r = a / b
    return "×" + (f"{r:.1f}".replace(".", ",") if r < 10 else f"{r:.0f}")


# --- PNG, sans bibliotheque ------------------------------------------------------------------------

def read_png(path: Path) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    data = path.read_bytes()
    pos, idat, width, height, bpp = 8, b"", 0, 0, 4
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", chunk[:10])
            if depth != 8 or color not in (0, 2, 4, 6):
                raise ValueError(f"{path.name} : PNG {depth} bits, type {color} non pris en charge")
            bpp = {0: 1, 2: 3, 4: 2, 6: 4}[color]  # gris, RVB, gris + alpha, RVBA
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    raw, stride, prev, pixels = zlib.decompress(idat), width * bpp, bytearray(width * bpp), []
    for y in range(height):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        for x in range(width):
            px = line[x * bpp:(x + 1) * bpp]
            if bpp <= 2:  # gris : un logo de marque, pas une texture du jeu
                pixels.append((px[0], px[0], px[0], px[1] if bpp == 2 else 255))
            else:
                pixels.append((px[0], px[1], px[2], px[3] if bpp == 4 else 255))
    return width, height, pixels


def write_png(path: Path, width: int, height: int, rows: list[bytes]) -> None:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    raw = b"".join(b"\x00" + row for row in rows)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# --- La toile --------------------------------------------------------------------------------------

# --- GIF, sans bibliotheque ------------------------------------------------------------------------

def lzw(indices: list[int]) -> bytes:
    """Compression LZW du GIF, codes de 9 a 12 bits, ecrits poids faible d'abord."""
    clear, end = 256, 257
    out, acc, nbits = bytearray(), 0, 0

    def emit(code: int, size: int) -> None:
        nonlocal acc, nbits
        acc |= code << nbits
        nbits += size
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8

    table, size, nxt = {}, 9, 258
    emit(clear, size)
    prefix = indices[0]
    for k in indices[1:]:
        key = prefix << 8 | k
        if key in table:
            prefix = table[key]
            continue
        emit(prefix, size)
        table[key] = nxt
        nxt += 1
        # Le decodeur ajoute ses entrees un code en retard : il elargit quand la precedente remplit la taille.
        if nxt > 1 << size and size < 12:
            size += 1
        if nxt == 4096:
            emit(clear, size)
            table, size, nxt = {}, 9, 258
        prefix = k
    emit(prefix, size)
    emit(end, size)
    if nbits:
        out.append(acc & 0xFF)
    return bytes(out)


def write_gif(path: Path, frames: list[tuple["Canvas", int]], zoom: int) -> None:
    """GIF anime en boucle ; chaque image n'encode que le rectangle qui a change depuis la precedente."""
    colors = sorted({c for cv, _ in frames for row in cv.px for c in row})
    if len(colors) > 256:
        raise ValueError(f"{len(colors)} couleurs, un GIF en tient 256")
    index = {c: i for i, c in enumerate(colors)}
    palette = b"".join(bytes(c) for c in colors) + bytes(3 * (256 - len(colors)))
    w, h = frames[0][0].w, frames[0][0].h
    data = bytearray(b"GIF89a" + struct.pack("<HHBBB", w * zoom, h * zoom, 0xF7, 0, 0) + palette)
    data += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # boucle sans fin
    previous = None
    merged: list[tuple[Canvas, int, tuple[int, int, int, int]]] = []
    for cv, delay in frames:
        if previous is None:
            box = (0, 0, w, h)
        else:
            changed = [(x, y) for y in range(h) for x in range(w) if cv.px[y][x] != previous.px[y][x]]
            if not changed:
                merged[-1] = (merged[-1][0], merged[-1][1] + delay, merged[-1][2])
                continue
            xs, ys = [x for x, _ in changed], [y for _, y in changed]
            box = (min(xs), min(ys), max(xs) + 1, max(ys) + 1)
        merged.append((cv, delay, box))
        previous = cv
    for cv, delay, (x0, y0, x1, y1) in merged:
        data += b"\x21\xf9\x04\x04" + struct.pack("<H", delay) + b"\x00\x00"  # garder l'image d'avant
        data += b"\x2c" + struct.pack("<HHHHB", x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom, 0)
        indices = []
        for y in range(y0, y1):
            row = [index[cv.px[y][x]] for x in range(x0, x1) for _ in range(zoom)]
            indices += row * zoom
        packed = lzw(indices)
        data += b"\x08" + b"".join(bytes([len(packed[i:i + 255])]) + packed[i:i + 255]
                                    for i in range(0, len(packed), 255)) + b"\x00"
    path.write_bytes(bytes(data + b"\x3b"))


def noise(x: int, y: int, salt: int = 0) -> float:
    """Un bruit fixe : la rouille tombe au meme endroit a chaque rendu (a graine egale, image egale)."""
    h = (x * 374761393 + y * 668265263 + salt * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h & 0xFFFF) / 0xFFFF


class Canvas:
    def __init__(self, width: int, height: int):
        self.w, self.h = width, height
        self.px = [[(0, 0, 0)] * width for _ in range(height)]

    def set(self, x: int, y: int, color, alpha: float = 1.0) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            if alpha >= 1:
                self.px[y][x] = color
            else:
                old = self.px[y][x]
                self.px[y][x] = tuple(round(o + (c - o) * alpha) for o, c in zip(old, color))

    def rect(self, x: int, y: int, w: int, h: int, color) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, color)

    def outline(self, x: int, y: int, w: int, h: int, color, step: int = 1) -> None:
        for xx in range(x, x + w, step):
            self.set(xx, y, color)
            self.set(xx, y + h - 1, color)
        for yy in range(y, y + h, step):
            self.set(x, yy, color)
            self.set(x + w - 1, yy, color)

    def sprite(self, path: Path, x: int, y: int) -> None:
        width, _, pixels = read_png(path)
        for i, (r, g, b, a) in enumerate(pixels):
            if a:
                self.set(x + i % width, y + i // width, (r, g, b), a / 255)

    def sprite_fit(self, path: Path, x: int, y: int, size: int, keep=lambda lx, ly: True) -> None:
        """Le sprite recadre sur ses pixels pleins puis reduit au plus proche voisin dans un carre `size`.

        Pas de moyenne : un pixel moyenne entre le contour et le fond donne un gris qui n'existe pas dans
        le jeu. `keep(lx, ly)` decoupe le carre (la moitie d'une case partagee en diagonale).
        """
        width, height, pixels = read_png(path)
        full = [i for i, c in enumerate(pixels) if c[3]]
        x0, x1 = min(i % width for i in full), max(i % width for i in full) + 1
        y0, y1 = min(i // width for i in full), max(i // width for i in full) + 1
        k = max(x1 - x0, y1 - y0) / size
        w, h = round((x1 - x0) / k), round((y1 - y0) / k)
        ox, oy = (size - w) // 2, (size - h) // 2
        for ty in range(h):
            for tx in range(w):
                r, g, b, a = pixels[(y0 + int((ty + .5) * k)) * width + x0 + int((tx + .5) * k)]
                if a and keep(ox + tx, oy + ty):
                    self.set(x + ox + tx, y + oy + ty, (r, g, b), a / 255)

    def line(self, x0: int, y0: int, x1: int, y1: int, color, dash: tuple[int, int] = (1, 0)) -> None:
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err, n = dx + dy, 0
        while True:
            if n % sum(dash) < dash[0]:
                self.set(x0, y0, color)
            n += 1
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def save(self, path: Path, zoom: int) -> None:
        rows = []
        for line in self.px:
            row = b"".join(bytes(c) * zoom for c in line)
            rows += [row] * zoom
        write_png(path, self.w * zoom, self.h * zoom, rows)


def measure(s: str, scale: int = 1) -> int:
    return (sum(len(GLYPHS[c][-1]) + 1 for c in s) - 1) * scale if s else 0


def text(cv: Canvas, s: str, x: int, y: int, color, scale: int = 1, anchor: str = "start", shadow=None) -> int:
    """Ecrit en police bitmap ; `y` est le haut des capitales, les accents montent au-dessus."""
    width = measure(s, scale)
    x = x - width if anchor == "end" else x - width // 2 if anchor == "middle" else x
    for ox, col in ((scale, shadow), (0, color)):
        if col is None:
            continue
        cx = x
        for ch in s:
            rows = GLYPHS[ch]
            top = y - (len(rows) - 7) * scale
            for r, row in enumerate(rows):
                for c, bit in enumerate(row):
                    if bit == "#":
                        cv.rect(cx + c * scale + ox, top + r * scale + ox, scale, scale, col)
            cx += (len(rows[-1]) + 1) * scale
    return width


# --- Le decor : sol, cadre, titre, legende ----------------------------------------------------------

BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def backdrop(cv: Canvas, levels: int = 0) -> None:
    """`levels` quantifie le degrade : un GIF n'a que 256 couleurs, et chaque rangee en ajouterait dix."""
    _, _, tile = read_png(ASSETS / "Floors" / "FloorAsphalt.png")
    for y in range(cv.h):
        fade = 0.46 - 0.16 * (y / cv.h)  # plus sombre vers le bas, comme une rue la nuit
        if levels:
            # Peu de paliers, tramés en Bayer 4 x 4 comme on le faisait sur 256 couleurs : pas de bandes.
            step = y / cv.h * levels
            for x in range(cv.w):
                level = math.floor(step) + (step % 1 > (BAYER[y % 4][x % 4] + 0.5) / 16)
                r, g, b, _ = tile[(y % 32) * 32 + x % 32]
                fade = 0.46 - 0.16 * level / levels
                cv.px[y][x] = (round(r * fade), round(g * fade), min(255, round(b * fade + 8)))
            continue
        for x in range(cv.w):
            r, g, b, _ = tile[(y % 32) * 32 + x % 32]
            cv.px[y][x] = (round(r * fade), round(g * fade), min(255, round(b * fade + 8)))


def frame(cv: Canvas, x0: int, y0: int, x1: int, y1: int) -> tuple[int, int, int, int]:
    """Le cadre de metal rouille de l'interface du jeu ; rend l'interieur (x0, y0, x1, y1)."""
    cv.rect(x0, y0, x1 - x0, y1 - y0, INK)
    for i, col in enumerate(METAL):
        cv.rect(x0 + 1 + i, y0 + 1 + i, x1 - x0 - 2 - 2 * i, y1 - y0 - 2 - 2 * i, col)
    for y in range(y0 + 1, y1 - 1):
        for x in range(x0 + 1, x1 - 1):
            on_metal = x < x0 + 4 or x >= x1 - 4 or y < y0 + 4 or y >= y1 - 4
            if on_metal and noise(x, y) < 0.16:
                cv.set(x, y, RUST[0] if noise(x, y, 1) < 0.6 else RUST[1])
    cv.rect(x0 + 4, y0 + 4, x1 - x0 - 8, y1 - y0 - 8, INK)
    cv.rect(x0 + 5, y0 + 5, x1 - x0 - 10, y1 - y0 - 10, BEIGE)
    cv.rect(x0 + 5, y0 + 5, x1 - x0 - 10, 1, BEIGE_HI)
    for rx, ry in ((x0 + 1, y0 + 1), (x1 - 4, y0 + 1), (x0 + 1, y1 - 4), (x1 - 4, y1 - 4)):
        cv.rect(rx, ry, 3, 3, METAL[2])
        cv.set(rx, ry, METAL[0])
    return x0 + 5, y0 + 5, x1 - 5, y1 - 5


def header(cv: Canvas, icon: str | tuple[str, str], title: str, lines: list[str]) -> None:
    """Une matrice croise deux mesures : sa case porte les deux icones, de part et d'autre d'une diagonale."""
    cv.rect(8, 9, 36, 36, INK)
    cv.rect(9, 10, 34, 34, METAL[2])
    cv.rect(10, 11, 32, 32, METAL[1])
    if isinstance(icon, str):
        cv.sprite(ASSETS / "Items" / icon, 10, 11)
    else:
        first, second = icon
        cv.sprite_fit(ASSETS / "Items" / first, 11, 12, 17, lambda lx, ly: lx + ly < 28)
        cv.sprite_fit(ASSETS / "Items" / second, 24, 25, 17, lambda lx, ly: lx + ly > 4)
        cv.line(10, 42, 41, 11, INK)
        cv.line(11, 42, 41, 12, METAL[2])
    text(cv, title, 50, 12, CREAM, 2, shadow=INK)
    for i, line in enumerate(lines):
        text(cv, line, 50, 32 + 10 * i, YELLOW, shadow=INK)


def legend(cv: Canvas, y: int, pareto: bool = False) -> None:
    x = 8
    for col, label in ((FAMILY["decision"][1], "DÉCISION"), (FAMILY["llm"][1], "LLM")):
        cv.rect(x, y, 7, 7, INK)
        cv.rect(x + 1, y + 1, 5, 5, col)
        x += 10 + text(cv, label, x + 10, y, CREAM, shadow=INK) + 9
    cv.rect(x, y, 7, 7, INK)
    cv.outline(x + 1, y + 1, 5, 5, YELLOW)
    x += 10 + text(cv, "JEV", x + 10, y, CREAM, shadow=INK) + 9
    if pareto:
        cv.line(x, y + 3, x + 10, y + 3, CREAM, (3, 1))
        text(cv, "PARETO", x + 14, y, CREAM, shadow=INK)


# --- Barres ----------------------------------------------------------------------------------------

def bars(cv: Canvas, scores, value_of, fmt, better: str, jev_model: str, t: float = 1.0) -> None:
    ix0, iy0, ix1, iy1 = frame(cv, 4, 54, 266, 320)
    ordered = sorted(scores, key=value_of, reverse=(better == "high"))
    values = [value_of(s) for s in ordered]
    top_two = sorted(values, reverse=True)[:2]
    outlier = top_two[0] if top_two[0] > 3 * top_two[1] else None
    scale_max = top_two[1] * 1.05 if outlier else top_two[0]
    name_x, bar_x = ix0 + 82, ix0 + 86
    bar_max = ix1 - bar_x - 8 - max(measure(fmt(v)) for v in values if v != outlier)
    row = (iy1 - iy0 - 6) // len(ordered)
    for i, (s, v) in enumerate(zip(ordered, values)):
        y = iy0 + 4 + i * row
        if s.model == jev_model:
            cv.rect(ix0 + 1, y - 3, ix1 - ix0 - 2, row + 1, BEIGE_HI)
            cv.outline(ix0 + 1, y - 3, ix1 - ix0 - 2, row + 1, INK)
            cv.outline(ix0 + 2, y - 2, ix1 - ix0 - 4, row - 1, YELLOW)
        text(cv, name(s), name_x, y + 2, INK, anchor="end")
        broken = v == outlier
        grow = phase(t, 0.04 + 0.025 * i, 0.32)
        if not grow:
            continue
        full = bar_max + 24 if broken else max(3, round(bar_max * v / scale_max))
        length = max(3, round(full * grow))
        hi, mid, lo = FAMILY[s.family]
        cv.rect(bar_x, y, length, 11, INK)
        cv.rect(bar_x + 1, y + 1, length - 2, 9, mid)
        cv.rect(bar_x + 1, y + 1, length - 2, 2, hi)
        cv.rect(bar_x + 1, y + 8, length - 2, 2, lo)
        if broken and grow == 1:
            # La cassure : deux traits obliques, le fond du panneau entre eux.
            bx = bar_x + length * 3 // 4
            for r in range(-1, 12):
                shift = (11 - r) // 3
                for off, col in ((0, INK), (1, BEIGE), (2, BEIGE), (3, INK)):
                    cv.set(bx + off + shift, y + r, col)
            text(cv, fmt(v), bar_x + 4, y + 2, CREAM, shadow=INK)
        elif not broken:
            text(cv, fmt(v * grow), bar_x + length + 4, y + 2, INK)


# --- Matrice ---------------------------------------------------------------------------------------

DOT = ["..###..", ".#ooo#.", "#oo*oo#", "#ooooo#", "#ooooo#", ".#ooo#.", "..###.."]


def matrix(cv: Canvas, scores, x_of, tick_fmt, axis: str, jev_model: str, t: float = 1.0) -> None:
    ix0, iy0, ix1, iy1 = frame(cv, 4, 54, 266, 320)
    left, right, top, bottom = ix0 + 26, ix1 - 6, iy0 + 6, iy1 - 26
    xs = [x_of(s) for s in scores]
    # Les axes serrent les donnees, a une marge pres : chaque pixel gagne ecarte les grappes de points.
    lo, hi = math.log10(min(xs)) - 0.12, math.log10(max(xs)) + 0.12
    tx = lambda v: round(left + (right - left) * (math.log10(v) - lo) / (hi - lo))  # noqa: E731
    ys = [s.balanced for s in scores]
    y_lo, y_hi = min(ys) - 0.02, min(1.0, max(ys) + 0.025)
    ty = lambda v: round(bottom - (bottom - top) * (v - y_lo) / (y_hi - y_lo))  # noqa: E731

    # La zone ideale : plus precis et moins couteux que la mediane des juges.
    mx, my = sorted(xs)[len(xs) // 2], sorted(ys)[len(ys) // 2]
    zx1, zy1 = tx(mx), ty(my)
    cv.rect(left, top, zx1 - left, zy1 - top, SAGE)
    cv.outline(left, top, zx1 - left, zy1 - top, SAGE_INK, 2)
    placed = [(left + 1, top + 1, left + 5 + measure("IDÉAL"), top + 12)]
    text(cv, "IDÉAL", left + 3, top + 4, SAGE_INK)

    for k in range(math.ceil(y_lo * 20), math.floor(y_hi * 20) + 1):
        v = k / 20
        for x in range(left, right + 1, 2):
            if cv.px[ty(v)][x] in (BEIGE, BEIGE_HI):
                cv.set(x, ty(v), BEIGE_LO)
        text(cv, pct(v), left - 3, ty(v) - 3, INK, anchor="end")
    ticks = [m * 10 ** k for k in range(math.floor(lo), math.ceil(hi) + 1) for m in (1, 2, 5)
             if lo <= math.log10(m * 10 ** k) <= hi]
    last_end = -99
    for v in ticks:
        x = tx(v)
        for y in range(top, bottom + 1, 2):
            if cv.px[y][x] in (BEIGE, BEIGE_HI):
                cv.set(x, y, BEIGE_LO)
        width = measure(tick_fmt(v))
        anchor = "start" if x - width // 2 < left else "end" if x + width // 2 > right else "middle"
        start = x if anchor == "start" else x - width if anchor == "end" else x - width // 2
        if start > last_end + 6:  # une graduation qui chevaucherait la precedente se tait
            text(cv, tick_fmt(v), x, bottom + 4, INK, anchor=anchor)
            last_end = start + width
    cv.rect(left, bottom, right - left + 1, 1, INK)
    cv.rect(left, top, 1, bottom - top, INK)
    text(cv, axis, (left + right) // 2, bottom + 15, INK, anchor="middle")

    frontier, best = [], -1.0
    for s in sorted(scores, key=lambda s: (x_of(s), -s.balanced)):
        if s.balanced > best:
            frontier.append(s)
            best = s.balanced
    on_front = {s.model for s in frontier}
    segments = [(tx(x_of(a)), ty(a.balanced), tx(x_of(b)), ty(b.balanced)) for a, b in zip(frontier, frontier[1:])]
    total = sum(math.hypot(x1 - x0, y1 - y0) for x0, y0, x1, y1 in segments) or 1
    drawn = phase(t, 0.5, 0.2) * total
    for x0, y0, x1, y1 in segments:
        seg = math.hypot(x1 - x0, y1 - y0)
        if drawn > 0:
            k = min(1.0, drawn / seg)
            cv.line(x0, y0, round(x0 + (x1 - x0) * k), round(y0 + (y1 - y0) * k), INK, (3, 2))
        drawn -= seg
        # La frontiere compte comme occupee : une etiquette posee dessus la rendrait illisible.
        steps = max(abs(x1 - x0), abs(y1 - y0)) // 3 + 1
        placed += [(x0 + (x1 - x0) * k // steps - 1, y0 + (y1 - y0) * k // steps - 1,
                    x0 + (x1 - x0) * k // steps + 1, y0 + (y1 - y0) * k // steps + 1) for k in range(steps + 1)]

    pos = {s.model: (tx(x_of(s)), ty(s.balanced)) for s in scores}
    dots_at = [(px - 4, py - 4, px + 4, py + 4) for px, py in pos.values()]
    placed += dots_at
    labels, leaders, label_boxes = [], [], []

    def cut(a, b, c, d) -> bool:
        def side(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0

    def crosses(x0, y0, x1, y1) -> bool:
        # Une ligne de rappel ne traverse ni une autre etiquette, ni un autre point, ni un autre rappel.
        if any(cut((x0, y0), (x1, y1), (l[0], l[1]), (l[2], l[3])) for l in leaders):
            return True
        n = max(abs(x1 - x0), abs(y1 - y0)) // 2 + 1
        for k in range(2, n + 1):
            x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
            if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in label_boxes):
                return True
            if k > 3 and any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in dots_at):
                return True
        return False
    for s in sorted(scores, key=lambda s: (s.model != jev_model, s.model not in on_front, -s.balanced)):
        px, py = pos[s.model]
        jev = s.model == jev_model
        label = f"{name(s)} {pct(s.balanced)}" if jev or s.model in on_front else name(s)
        w, gap = measure(label) + (4 if jev else 0), (8 if jev else 5)
        for reach in (0, 6, 12, 20, 30, 42, 56, 72, 90):
            spot = None
            for ux, uy in ((1, 0), (-1, 0), (1, -1), (1, 1), (-1, -1), (-1, 1), (0, -1), (0, 1)):
                bx = px + gap + reach if ux > 0 else px - gap - reach - w if ux < 0 else px - w // 2
                by = py - 3 + uy * (gap + reach // 2 + 3)
                box = (bx - 2, by - 2, bx + w + 2, by + 9)
                inside = box[0] >= left + 2 and box[2] <= ix1 - 1 and box[1] >= top and box[3] <= bottom
                if inside and not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed):
                    ex = bx - 2 if ux > 0 else bx + w + 1 if ux < 0 else px
                    ey = by + 3 if uy == 0 else by + 8 if uy < 0 else by - 2
                    if reach and crosses(px, py, ex, ey):
                        continue
                    spot = (bx, by, ux, uy)
                    placed.append(box)
                    label_boxes.append(box)
                    break
            if spot:
                bx, by, ux, uy = spot
                if reach:
                    ex = bx - 2 if ux > 0 else bx + w + 1 if ux < 0 else px
                    ey = by + 3 if uy == 0 else by + 8 if uy < 0 else by - 2
                    leaders.append((px, py, ex, ey))
                labels.append((bx, by, label, jev, w))
                break
    named = t >= 0.72
    if named:
        for px, py, ex, ey in leaders:
            cv.line(px, py, ex, ey, BEIGE_LO)
    for i, s in enumerate(sorted(scores, key=x_of)):
        px, py = pos[s.model]
        hi_c, mid, _ = FAMILY[s.family]
        drop = phase(t, 0.04 + 0.028 * i, 0.12)
        if not drop:
            continue
        py -= round((1 - drop) * 14)  # le point tombe a sa place
        if s.model == jev_model and named:
            for dy in range(-7, 8):
                for dx in range(-7, 8):
                    d = math.hypot(dx, dy)
                    if 4.5 <= d < 5.9:
                        cv.set(px + dx, py + dy, YELLOW)
                    elif 5.9 <= d < 6.9:
                        cv.set(px + dx, py + dy, INK)
        for r, row in enumerate(DOT):
            for c, bit in enumerate(row):
                if bit != ".":
                    cv.set(px - 3 + c, py - 3 + r, INK if bit == "#" else hi_c if bit == "*" else mid)
    for bx, by, label, jev, w in labels if named else []:
        if jev:
            cv.rect(bx - 1, by - 2, w + 2, 11, INK)
            cv.rect(bx, by - 1, w, 9, YELLOW)
            text(cv, label, bx + 2, by, INK)
        else:
            # Un fond sous le texte : la grille et les rappels passent dessous, pas a travers.
            under = SAGE if cv.px[by + 3][bx + w // 2] == SAGE else BEIGE
            cv.rect(bx - 1, by - 1, w + 2, 9, under)
            text(cv, label, bx, by, INK)


def tick_money(v: float) -> str:
    return f"{v:.{max(0, -math.floor(math.log10(v) + 1e-9))}f}".replace(".", ",")


def tick_ms(v: float) -> str:
    return f"{v / 1000:g}S".replace(".", ",") if v >= 1000 else f"{v:g}MS"


# --- Les cinq images -------------------------------------------------------------------------------

def ease(t: float) -> float:
    return 1 - (1 - t) ** 3


def phase(t: float, start: float, length: float) -> float:
    """Avancement, adouci, d'une etape qui commence a `start` et dure `length` (sur une animation de 0 a 1)."""
    return ease(min(1.0, max(0.0, (t - start) / length)))


def typed(lines: list[str], t: float) -> list[str]:
    """Les accroches tapees a la machine sur la fin de l'animation."""
    left = round(min(1.0, max(0.0, (t - 0.72) / 0.24)) * sum(len(line) for line in lines))
    out = []
    for line in lines:
        out.append(line[:left])
        left = max(0, left - len(line))
    return out


def render(scores, jev, pairs: int) -> list[tuple[str, Canvas]]:
    return [(stem, compose()) for stem, compose in pages(scores, jev, pairs)]


def pages(scores, jev, pairs: int):
    """Chaque page est une fonction `compose(t, levels)` : t=1 donne l'image fixe, 0 < t < 1 une image du GIF."""
    jm = jev.model if jev else ""
    by_bal = sorted(scores, key=lambda s: -s.balanced)
    by_time = sorted(scores, key=lambda s: s.mean_ms)
    by_cost = sorted(scores, key=lambda s: s.total_cost)
    rank = next((i + 1 for i, s in enumerate(by_bal) if s.model == jm), None)
    top = by_bal[0]
    value = min((s for s in scores if s.balanced >= top.balanced - 0.02), key=lambda s: s.total_cost)
    fast = [s for s in scores if s.mean_ms < 1000]
    lead = max(fast, key=lambda s: s.balanced) if fast else top
    out = []

    def page(stem, icon, title, lines, draw, pareto=False):
        def compose(t: float = 1.0, levels: int = 0) -> Canvas:
            cv = Canvas(CW, CH)
            backdrop(cv, levels)
            header(cv, icon, title, typed([line for line in lines if line], t))
            draw(cv, t)
            legend(cv, 326, pareto)
            return cv
        out.append((stem, compose))

    page("1-precision", "WeaponRevolver.png", "PRÉCISION",
         [f"JEV : {rank}E SUR {len(scores)}" if rank else f"{name(top)} EN TETE"],
         lambda cv, t: bars(cv, scores, lambda s: s.balanced, pct, "high", jm, t))
    f, slow = by_time[0], by_time[-1]
    page("2-temps", "ItemRadio.png", "VITESSE",
         [f"{name(f)} : {ms(f.mean_ms)}", f"{name(slow)} {times(slow.mean_ms, f.mean_ms)} PLUS LENT"],
         lambda cv, t: bars(cv, scores, lambda s: s.mean_ms, ms, "low", jm, t))
    c, dear = by_cost[0], by_cost[-1]
    page("3-cout", "ItemFuelCan.png", "COÛT",
         [f"{pairs} JUGEMENTS : {money(c.total_cost)}", f"{name(c)} {times(dear.total_cost, c.total_cost)} MOINS CHER"],
         lambda cv, t: bars(cv, scores, lambda s: s.total_cost, money, "low", jm, t))
    page("4-matrice-cout", ("WeaponRevolver.png", "ItemFuelCan.png"), "PRÉCISION × COÛT",
         [f"{name(value)} {pct(value.balanced)} / {name(top)} {pct(top.balanced)}",
          f"{times(top.total_cost, value.total_cost)} MOINS CHER"] if value is not top else [f"{name(top)} EN TETE"],
         lambda cv, t: matrix(cv, scores, lambda s: s.total_cost, tick_money, "COÛT TOTAL $ (LOG)", jm, t), pareto=True)
    lines = [f"{name(lead)} : {pct(lead.balanced)} EN {ms(lead.mean_ms)}"]
    if jev and jev is not lead and jev.mean_ms < lead.mean_ms:
        lines.append(f"JEV : -{lead.mean_ms - jev.mean_ms:.0f}MS MAIS -{(lead.balanced - jev.balanced) * 100:.0f} POINTS")
    page("5-matrice-temps", ("WeaponRevolver.png", "ItemRadio.png"), "PRÉCISION × TEMPS", lines,
         lambda cv, t: matrix(cv, scores, lambda s: s.mean_ms, tick_ms, "TEMPS MOYEN (LOG)", jm, t), pareto=True)
    return out


def main() -> None:
    pairs, _, _, scores, jev = load_scores()
    if any(s.mean_ms is None for s in scores):
        sys.exit("Temps non mesure pour un juge : lancer d'abord `python -m evals.judge_bench --live`.")
    OUT.mkdir(parents=True, exist_ok=True)
    stills = render(scores, jev, len(pairs))
    for stem, cv in stills:
        cv.save(OUT / f"{stem}.png", ZOOM)
    carousel = OUT / "carrousel.html"
    carousel.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><style>@page{size:1080px 1352px;margin:0}"
        "body{margin:0}img{display:block;width:1080px;height:1352px;image-rendering:pixelated;break-after:page}"
        "</style></head><body>" + "".join(f"<img src='{stem}.png'>" for stem, _ in stills) + "</body></html>",
        encoding="utf-8")
    subprocess.run([edge(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT / 'carrousel.pdf'}", carousel.as_uri()], check=True, capture_output=True)
    print(f"{len(stills)} images pixel et le carrousel PDF dans {OUT}")
    if "--gif" in sys.argv:
        gifs = OUT / "gif"
        gifs.mkdir(exist_ok=True)
        for stem, compose in pages(scores, jev, len(pairs)):
            # 2 s d'animation a 25 images/s, puis l'image finie tenue 5 s avant de reprendre.
            frames = [(compose(i / GIF_FRAMES, GIF_LEVELS), 4) for i in range(GIF_FRAMES)]
            write_gif(gifs / f"{stem}.gif", frames + [(compose(1.0, GIF_LEVELS), 500)], GIF_ZOOM)
            print(f"  {stem}.gif")


if __name__ == "__main__":
    main()
