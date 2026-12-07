"""Le carrousel LinkedIn du durcissement OWASP (livrable 18), dans la charte pixel du banc du juge.

Deux images, le Top 10 LLM 2026 coupe en deux (LLM01-05, LLM06-10) : pour chaque risque, ce que
Hordinary faisait avant, ce qu'il fait apres, et la preuve — le scenario Godot ou le test qui le montre.
Le cadre est celui du livrable : la matrice « Application du Top 10 » et le tableau « Preuves de mise
en oeuvre » de `Specs/18-durcissement-llm-owasp-2026.md`. Une ligne de cette page qui ne s'y retrouve
pas est une ligne a retirer.

Memes outils que `judge_linkedin_pixel.py` (toile 270 x 338, police bitmap, sol d'asphalte, cadre de
metal rouille). Les chiffres des pannes (secondes, octets, requetes) sont relus dans
`results.owasp-e2e.json`, la synthese du pilote Godot, et pas recopies : une nouvelle campagne met les
images a jour. Le script refuse de publier si une prise de B a echoue.

    python -m evals.owasp_linkedin_pixel          # depuis service/
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

from evals.judge_bench import HERE
from evals.judge_linkedin import edge
from evals.judge_linkedin_pixel import (
    BEIGE_HI, CH, CREAM, CW, FAMILY, GLYPHS, INK, METAL, SAGE_INK, ZOOM,
    Canvas, backdrop, frame, header, measure, read_png, text, write_png,
)

OUT = HERE / "linkedin" / "owasp"
SOURCE = HERE / "results.owasp-e2e.json"
LOGO = HERE / "linkedin" / "OWASP_black_logo.png"
PRISES = ("E1", "E2", "E3", "E3b", "E4", "E5", "E6", "E7", "E8", "E9", "E10", "E11", "E12")

BEFORE, AFTER = FAMILY["llm"], FAMILY["decision"]   # orange : A, la reference ; bleu : B, le candidat

GLYPHS.update({
    "→": [".....", "..#..", "...#.", "#####", "...#.", "..#..", "....."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "'": ["#", "#", ".", ".", ".", ".", "."],
    "Ê": ["..#..", ".#.#.", "#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "À": [".#...", "..#..", ".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "Î": ["..#..", ".#.#.", ".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
})


def load():
    """Les chiffres des pannes, relus dans le texte des prises : E6 (geante, puis au compte-gouttes) et E9."""
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    a, b = data["A"], data["B"]
    if any(b[sid]["status"] != "pass" for sid in PRISES):
        sys.exit("Une prise de B n'a pas reussi : relancer la verification avant de publier.")

    def timing(detail: str):
        found = re.findall(r"(?:Verdict|Repli) en (\d+) ms\D*?(\d+|une seule) requ\S+ HTTP\D*?(\d+) octets", detail)
        return [(int(ms), 1 if n == "une seule" else int(n), int(size)) for ms, n, size in found]

    runs = {sid: (timing(a[sid]["detail"]), timing(b[sid]["detail"])) for sid in ("E6", "E9")}
    if [len(x) for pair in runs.values() for x in pair] != [2, 2, 1, 1]:
        sys.exit(f"Detail des prises E6/E9 illisible : {runs}")
    proposals = int(re.search(r"(\d+) sur (\d+) propositions", (HERE / "results.owasp-2026.md")
                              .read_text(encoding="utf-8")).group(2))
    return runs, proposals


def secs(ms: int) -> str:
    return f"{ms / 1000:.1f}".replace(".", ",").replace(",0", "") + " S" if ms >= 1000 else f"{ms} MS"


def size(n: int) -> str:
    return f"{n / 2**20:.0f} MO" if n >= 2**20 else f"{n / 1024:.0f} KO"


def risks(runs, proposals: int):
    """(code, nom, avant, apres, etat). Une ligne par risque, lisible en une seconde : le detail et la
    preuve de chaque ligne sont dans la spec 18, pas sur l'image. L'etat dit ce que B fait du risque :
    `pass` defense ajoutee et prouvee, `held` defense deja la a la reference, `na` sans objet."""
    (e6a, e6b), (e9a, e9b) = runs["E6"], runs["E9"]
    return [
        ("01", "INJECTION DE PROMPT", "AJOUT SILENCIEUX", "CONFIRMATION", "pass"),
        ("02", "FUITE D'INFORMATIONS", "TEXTE BRUT", "LIBELLÉS LOCAUX", "pass"),
        ("03", "AUTONOMIE EXCESSIVE", "AJOUT AUTO", f"0/{proposals} SANS ACCORD", "pass"),
        ("04", "CHAÎNE LOGICIELLE", "DEPENDABOT", "+ AUDIT EN CI", "held"),
        ("05", "EMPOISONNEMENT", "VOCAB. LIBRE", "VOCAB. VERSIONNÉ", "pass"),
        ("06", "CONSOMMATION SANS BORNE", f"{secs(e9a[0][0])}, {size(e6a[0][2])}",
         f"{secs(e9b[0][0])}, {size(e6b[0][2])}", "pass"),
        ("07", "INFORMATION ERRONÉE", "CONTRESENS CACHÉ", "REFORMULÉ", "pass"),
        ("08", "FUITE DU PROMPT SYSTÈME", "NON VÉRIFIÉ", "APPELS VÉRIFIÉS", "pass"),
        ("09", "VECTEURS ET EMBEDDINGS", "AUCUN INDEX", "SANS OBJET", "na"),
        ("10", "SORTIES MAL TRAITÉES", "LECTURE ENTIÈRE", "LECTURE BORNÉE", "pass"),
    ]


# --- Petites pieces --------------------------------------------------------------------------------

LOGO_SUB = 4  # pixels d'image par pixel de logo : deux fois plus fin que la toile, assez pour lire OWASP


def logo_mask(height: int) -> tuple[int, set[tuple[int, int]]]:
    """Le logo OWASP reduit a `height` pixels de logo : (largeur, cases encrees).

    Le fichier est noir sur fond transparent. On mesure l'encre de chaque case (part de pixels opaques
    et sombres) puis on seuille, sans demi-teinte : un gris moyenne n'existe nulle part dans le jeu.
    Le logo est la seule piece plus fine que la toile — a la resolution de la toile (onze pixels de
    haut), le mot-symbole devenait « OWFS » ; a celle-ci, il reste en gros pixels mais se lit.
    """
    width, _, pixels = read_png(LOGO)
    ink = [a / 255 * (1 - r / 255) for r, _, _, a in pixels]
    full = [i for i, v in enumerate(ink) if v > 0.5]
    x0, x1 = min(i % width for i in full), max(i % width for i in full) + 1
    y0, y1 = min(i // width for i in full), max(i // width for i in full) + 1
    k = (y1 - y0) / height
    w = round((x1 - x0) / k)
    on = set()
    for ty in range(height):
        for tx in range(w):
            cell = [ink[yy * width + xx]
                    for yy in range(y0 + int(ty * k), y0 + int((ty + 1) * k))
                    for xx in range(x0 + int(tx * k), x0 + int((tx + 1) * k))]
            if sum(cell) / len(cell) > 0.4:
                on.add((tx, ty))
    return w, on


def save(cv: Canvas, path, right: int, top: int, height: int) -> None:
    """Agrandit la toile comme `Canvas.save`, puis pose le logo (creme, ombre d'encre) cale a droite
    sur `right` et en haut sur `top`, en coordonnees de toile."""
    w, on = logo_mask(height)
    big = [[c for c in line for _ in range(ZOOM)] for line in cv.px for _ in range(ZOOM)]
    left, top = right * ZOOM - w * LOGO_SUB, top * ZOOM
    for color, shift in ((INK, LOGO_SUB), (CREAM, 0)):
        for tx, ty in on:
            for dy in range(LOGO_SUB):
                row = big[top + ty * LOGO_SUB + shift + dy]
                for dx in range(LOGO_SUB):
                    row[left + tx * LOGO_SUB + shift + dx] = color
    write_png(path, cv.w * ZOOM, cv.h * ZOOM, [b"".join(bytes(c) for c in line) for line in big])


def wrap(s: str, width: int) -> list[str]:
    """Replie `s` aux espaces pour tenir dans `width` pixels de toile."""
    lines = [""]
    for word in s.split():
        attempt = f"{lines[-1]} {word}".strip()
        if measure(attempt) <= width or not lines[-1]:
            lines[-1] = attempt
        else:
            lines.append(word)
    return lines


def page_risks(cv: Canvas, rows) -> None:
    """Deux colonnes, AVANT et APRES, separees par un seul trait continu du haut au bas du cadre :
    l'oeil compare a la verticale, sans fleche ni pastille a lire. Le nom du risque se replie dans la
    colonne AVANT pour que le trait ne traverse aucun texte. Un risque sans objet reste en gris."""
    ix0, iy0, ix1, iy1 = frame(cv, 4, 54, 266, 320)
    head = 13
    card = (iy1 - iy0 - head) // len(rows)
    xt = ix0 + 46
    split = xt + max(measure(before) for _, _, before, _, _ in rows) + 6
    text(cv, "AVANT", xt, iy0 + 4, BEFORE[2])
    text(cv, "APRÈS", split + 6, iy0 + 4, AFTER[2])
    cv.rect(ix0, iy0 + head - 1, ix1 - ix0, 1, METAL[1])
    for i, (code, name, before, after, state) in enumerate(rows):
        y = iy0 + head + i * card
        if i % 2:
            cv.rect(ix0, y, ix1 - ix0, card, BEIGE_HI)
        if i:
            cv.rect(ix0, y, ix1 - ix0, 1, METAL[1])
        text(cv, code, ix0 + 6, y + (card - 21) // 2, SAGE_INK, 3)
        lines = wrap(name, split - 4 - xt)
        for k, line in enumerate(lines):
            text(cv, line, xt, y + 16 - 11 * (len(lines) - 1 - k), INK)
        muted = state == "na"
        text(cv, before, xt, y + 31, METAL[2] if muted else BEFORE[2])
        text(cv, after, split + 6, y + 31, METAL[2] if muted else AFTER[2])
        if len(lines) > 2 or xt + max(map(measure, lines)) > split - 4 or split + 6 + measure(after) > ix1 - 4:
            sys.exit(f"Texte trop long pour la carte LLM{code}")
    cv.rect(split, iy0, 1, iy1 - iy0, INK)  # en dernier : rien ne le coupe


def main() -> None:
    runs, proposals = load()
    rows = risks(runs, proposals)
    added = sum(state == "pass" for *_, state in rows)
    pages = [
        ("1-owasp-01-05", "ItemToolbox.png", "OWASP 01-05", rows[:5]),
        ("2-owasp-06-10", "WeaponShotgun.png", "OWASP 06-10", rows[5:]),
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()  # les images d'une version precedente du carrousel ne doivent pas trainer a cote
    for stem, icon, title, part in pages:
        cv = Canvas(CW, CH)
        backdrop(cv)
        header(cv, icon, title, ["TOP 10 LLM 2026", f"{added}/10 DÉFENSES PROUVÉES"])
        page_risks(cv, part)
        save(cv, OUT / f"{stem}.png", CW - 8, 323, 26)
    carousel = OUT / "carrousel.html"
    carousel.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><style>@page{size:1080px 1352px;margin:0}"
        "body{margin:0}img{display:block;width:1080px;height:1352px;image-rendering:pixelated;break-after:page}"
        "</style></head><body>" + "".join(f"<img src='{p[0]}.png'>" for p in pages) + "</body></html>",
        encoding="utf-8")
    subprocess.run([edge(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT / 'carrousel.pdf'}", carousel.as_uri()], check=True, capture_output=True)
    print(f"{len(pages)} images pixel et le carrousel PDF dans {OUT}")


if __name__ == "__main__":
    main()
