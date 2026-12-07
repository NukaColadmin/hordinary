"""Les graphiques du banc du juge, mis en diapositives pour LinkedIn.

Le tableau de bord (`judge_dashboard.py`) est fait pour etre lu a l'ecran, au survol ; une diapositive
de carrousel se lit sur un telephone, en trois secondes, sans infobulle. D'ou trois choix :

* le **titre est le constat**, calcule sur les mesures (« Jev repond le plus vite… ») et non le nom de
  la mesure — c'est lui qu'on lit en faisant defiler ;
* les colonnes deviennent des **barres horizontales** : quinze noms de modeles se lisent a plat, pas
  tournes de quarante degres sur un ecran de six pouces ;
* un juge hors d'echelle (Carbon coute cent fois les autres) a sa barre **brisee** et sa valeur ecrite,
  plutot qu'une echelle qui ecraserait les quatorze autres en traits indiscernables. Une echelle
  logarithmique sur des barres mentirait sur les longueurs ; elle n'est employee que dans les nuages
  de points, ou seule la position compte.

Le format est 1080 x 1350 (4:5, le plus grand qu'accepte le fil LinkedIn), rendu a l'echelle 2 par
Edge sans tete. Le PDF reunit les cinq diapositives : c'est la forme d'un carrousel LinkedIn.

    python -m evals.judge_linkedin          # depuis service/, apres un passage --live
"""

from __future__ import annotations

import html
import math
import shutil
import subprocess
import sys
from pathlib import Path

from evals.judge_bench import HERE, load_scores

OUT = HERE / "linkedin"
W, H = 1080, 1350

NAMES = {
    "typesafe/jev-1.14": "Jev 1.14",
    "liquid/d1.2-ultra": "Liquid d1.2 Ultra",
    "liquid/d1.2": "Liquid d1.2",
    "microsoft/microsoft-decision-1.1": "Microsoft Decision 1.1",
    "perplexity/pplx-decider-v1.2": "Perplexity Decider 1.2",
    "google/gemini-decision-1": "Gemini Decision 1",
    "baseten/mammoth-1": "Baseten Mammoth 1",
    "nace-ai/drex-max": "Nace Drex Max",
    "morph/reflex": "Morph Reflex",
    "deepseek/deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "deepseek/deepseek-v4.1-flash-1017": "DeepSeek V4.1 Flash 1017",
    "tencent/hy4-flash": "Tencent HY4 Flash",
    "openai/gpt-6-luna": "GPT-6 Luna",
    "xiaomi/mimo-v2.6-flash": "MiMo V2.6 Flash",
    "google/gemini-4-carbon": "Gemini 4 Carbon",
}


def name(s) -> str:
    return NAMES.get(s.model, s.model.split("/", 1)[1])


# --- Les nombres, a la francaise -------------------------------------------------------------------

NB = "\u202f"  # espace fine insecable, devant % et $


def pct(v: float) -> str:
    return f"{v * 100:.0f}{NB}%"


def money(v: float) -> str:
    digits = max(2, 1 - math.floor(math.log10(abs(v)))) if v else 2
    return f"{v:.{digits}f}".replace(".", ",") + f"{NB}$"


def ms(v: float) -> str:
    return f"{v / 1000:.1f}".replace(".", ",") + f"{NB}s" if v >= 1000 else f"{v:.0f}{NB}ms"


def ratio(a: float, b: float) -> str:
    r = a / b
    return f"{r:.1f}".replace(".", ",") if r < 10 else f"{r:.0f}"


def tick_money(v: float) -> str:
    return f"{v:g}".replace(".", ",") + f"{NB}$" if v >= 1e-4 else f"{v:.0e}"


def tick_ms(v: float) -> str:
    return f"{v / 1000:g}".replace(".", ",") + f"{NB}s" if v >= 1000 else f"{v:g}{NB}ms"


# --- La charte -------------------------------------------------------------------------------------

CSS = """
* { box-sizing:border-box; margin:0; }
@page { size:1080px 1350px; margin:0; }
html, body { background:#0b1022; -webkit-print-color-adjust:exact; print-color-adjust:exact; }
body { font-family:"Segoe UI Variable Display","Segoe UI","Inter",system-ui,sans-serif; color:#f2f4f8; }
.slide { width:1080px; height:1350px; position:relative; overflow:hidden; padding:72px 64px 0;
  background:
    radial-gradient(900px 600px at 100% -10%, rgba(57,135,229,.28), transparent 60%),
    radial-gradient(800px 700px at -20% 110%, rgba(217,89,38,.20), transparent 60%),
    linear-gradient(160deg, #0f1630 0%, #0b1022 55%, #090d1c 100%);
  page-break-after:always; break-after:page; }
.slide::before { content:""; position:absolute; inset:0; pointer-events:none;
  background-image:linear-gradient(rgba(255,255,255,.025) 1px, transparent 1px),
                   linear-gradient(90deg, rgba(255,255,255,.025) 1px, transparent 1px);
  background-size:54px 54px; mask-image:linear-gradient(#000, transparent 70%); }
.kicker { display:flex; align-items:center; gap:14px; font-size:20px; font-weight:700; letter-spacing:.18em;
  text-transform:uppercase; color:#8fb8f5; }
.kicker .dot { width:10px; height:10px; border-radius:50%; background:#3987e5; box-shadow:0 0 16px #3987e5; }
.kicker .page { margin-left:auto; color:#6b7390; letter-spacing:.1em; }
h1 { font-size:60px; line-height:1.06; font-weight:800; letter-spacing:-.02em; margin:26px 0 0; max-width:950px; }
h1 em { font-style:normal; background:linear-gradient(90deg,#6fb0ff,#3987e5 60%,#9a7bff);
  -webkit-background-clip:text; background-clip:text; color:transparent; }
.deck { font-size:27px; line-height:1.35; color:#c6cbe0; margin-top:18px; max-width:940px; }
.deck b { color:#fff; }
.metric { font-size:19px; color:#7d86a6; margin-top:18px; letter-spacing:.02em; }
.metric span { color:#b8c0dc; font-weight:600; }
svg { display:block; margin-top:22px; }
.lbl { font-size:23px; fill:#dfe3f0; font-weight:500; }
.lbl.jev { fill:#fff; font-weight:800; }
.rank { font-size:18px; fill:#5d6584; font-weight:700; font-variant-numeric:tabular-nums; }
.val { font-size:23px; fill:#fff; font-weight:700; font-variant-numeric:tabular-nums; }
.axis { font-size:18px; fill:#7d86a6; font-variant-numeric:tabular-nums; }
.axis-title { font-size:19px; fill:#a3abc6; font-weight:600; letter-spacing:.04em; }
.grid { stroke:rgba(255,255,255,.07); stroke-width:1; }
.pt-lbl { font-size:20px; fill:#dfe3f0; font-weight:600; paint-order:stroke; stroke:#0b1022; stroke-width:8px; stroke-linejoin:round; }
.pt-lbl.jev { fill:#fff; font-weight:800; }
.pt-lbl.front { fill:#fff; font-weight:700; }
.zone { font-size:17px; font-weight:800; letter-spacing:.16em; fill:#8fb8f5; }
.legend { margin-top:16px; display:flex; gap:30px; flex-wrap:wrap;
  font-size:19px; color:#aab2cc; }
.legend i { display:inline-block; width:16px; height:16px; border-radius:4px; margin-right:9px; vertical-align:-2px; }
.legend .ring { border-radius:50%; background:transparent; border:3px solid #fff; box-shadow:0 0 10px rgba(255,255,255,.6); }
.legend .dash { width:30px; height:0; border-radius:0; border-top:3px dashed #ffd27a; vertical-align:4px; }
.legend .zone-chip { background:rgba(57,135,229,.18); border:1.5px dashed rgba(143,184,245,.7); }
footer { position:absolute; left:0; right:0; bottom:0; height:86px; padding:0 64px; display:flex; align-items:center;
  gap:18px; border-top:1px solid rgba(255,255,255,.08); background:rgba(5,8,18,.55); font-size:18px; color:#7d86a6; }
footer .brand { font-weight:800; letter-spacing:.2em; color:#f2f4f8; font-size:19px; }
footer .sep { width:5px; height:5px; border-radius:50%; background:#3987e5; }
footer .right { margin-left:auto; text-align:right; }
"""

DEFS = """<defs>
<linearGradient id="g-decision" x1="0" x2="1"><stop offset="0" stop-color="#2a63b8"/><stop offset="1" stop-color="#3987e5"/></linearGradient>
<linearGradient id="g-llm" x1="0" x2="1"><stop offset="0" stop-color="#a8431b"/><stop offset="1" stop-color="#d95926"/></linearGradient>
<linearGradient id="g-row" x1="0" x2="1"><stop offset="0" stop-color="rgba(255,255,255,.10)"/><stop offset="1" stop-color="rgba(255,255,255,0)"/></linearGradient>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6" result="b"/>
<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>"""

SOLID = {"decision": "#3987e5", "llm": "#d95926"}


def legend(*extra: str) -> str:
    chips = ['<span><i style="background:#3987e5"></i>Modèle de décision</span>',
             '<span><i style="background:#d95926"></i>LLM généraliste</span>', *extra]
    return '<div class="legend">' + "".join(chips) + "</div>"


def slide(index: int, total: int, kicker: str, title: str, deck: str, metric: str, body: str, legend_html: str, pairs: int) -> str:
    return f"""<section class="slide">
<div class="kicker"><span class="dot"></span>{kicker}<span class="page">{index}/{total}</span></div>
<h1>{title}</h1>
<div class="deck">{deck}</div>
<div class="metric">{metric}</div>
{body}
{legend_html}
<footer><span class="brand">HORDINARY</span><span class="sep"></span><span>Juge de traduction · spec 17</span>
<span class="right">{pairs} paires à vérité connue · 1 tirage par juge<br>tarifs OpenRouter du 19/11/2026</span></footer>
</section>"""


# --- Barres horizontales ---------------------------------------------------------------------------

def hbars(scores, value_of, fmt, better: str, jev_model: str) -> str:
    ordered = sorted(scores, key=value_of, reverse=(better == "high"))
    values = [value_of(s) for s in ordered]
    top_two = sorted(values, reverse=True)[:2]
    # Une valeur qui vaut plus de trois fois la suivante ecraserait toutes les autres : sa barre est brisee.
    outlier = top_two[0] if len(top_two) == 2 and top_two[0] > 3 * top_two[1] else None
    scale_max = top_two[1] * 1.08 if outlier else top_two[0]

    width, row, label_w, bar_x = 952, 48, 330, 392
    bar_w_max = width - bar_x - 120
    height = row * len(ordered) + 8
    out = [f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">', DEFS]
    for i, (s, v) in enumerate(zip(ordered, values)):
        y = i * row + 4
        cy = y + row / 2
        jev = s.model == jev_model
        if jev:
            out.append(f'<rect x="-8" y="{y}" width="{width + 8}" height="{row - 4}" rx="12" fill="url(#g-row)" '
                       f'stroke="rgba(255,255,255,.22)" stroke-width="1.5"/>')
        out.append(f'<text x="8" y="{cy + 7:.1f}" class="rank">{i + 1:02d}</text>'
                   f'<text x="{label_w + 40}" y="{cy + 8:.1f}" text-anchor="end" class="lbl{" jev" if jev else ""}">'
                   f'{html.escape(name(s))}</text>')
        broken = outlier is not None and v == outlier
        length = bar_w_max if broken else max(6.0, bar_w_max * v / scale_max)
        bh = 30
        filt = ' filter="url(#glow)"' if jev else ""
        out.append(f'<rect x="{bar_x}" y="{cy - bh / 2:.1f}" width="{length:.1f}" height="{bh}" rx="7" '
                   f'fill="url(#g-{s.family})"{filt}/>')
        if broken:
            bx = bar_x + bar_w_max * 0.72
            out.append(f'<path d="M{bx:.1f},{cy - 22:.1f} l10,0 l-8,44 l-10,0 Z" fill="#0b1022"/>'
                       f'<path d="M{bx:.1f},{cy - 22:.1f} l-8,44 M{bx + 10:.1f},{cy - 22:.1f} l-8,44" stroke="#fff" stroke-width="2" opacity=".8"/>')
            out.append(f'<text x="{bar_x + 16}" y="{cy + 8:.1f}" class="val">{html.escape(fmt(v))} · hors échelle</text>')
        else:
            out.append(f'<text x="{bar_x + length + 14:.1f}" y="{cy + 8:.1f}" class="val">{html.escape(fmt(v))}</text>')
    return "\n".join(out + ["</svg>"])


# --- Nuage de points -------------------------------------------------------------------------------

def scatter(scores, x_of, tick_fmt, x_title: str, jev_model: str, height: int = 760) -> str:
    width, left, right, top, bottom = 952, 78, 18, 14, 74
    pw, ph = width - left - right, height - top - bottom
    xs = [x_of(s) for s in scores]
    lo, hi = math.floor(math.log10(min(xs))), math.ceil(math.log10(max(xs)))
    tx = lambda v: left + pw * (math.log10(v) - lo) / (hi - lo)  # noqa: E731
    ys = [s.balanced for s in scores]
    y_lo = math.floor((min(ys) - 0.04) * 20) / 20
    y_hi = min(1.0, math.ceil((max(ys) + 0.03) * 20) / 20)
    ty = lambda v: top + ph - ph * (v - y_lo) / (y_hi - y_lo)  # noqa: E731

    out = [f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">', DEFS,
           '<defs><radialGradient id="g-zone" cx="0" cy="0" r="1.2"><stop offset="0" stop-color="rgba(57,135,229,.30)"/>'
           '<stop offset="1" stop-color="rgba(57,135,229,.06)"/></radialGradient></defs>']
    mx = sorted(xs)[len(xs) // 2]
    my = sorted(ys)[len(ys) // 2]
    out.append(f'<rect x="{left}" y="{top}" width="{tx(mx) - left:.1f}" height="{ty(my) - top:.1f}" rx="14" '
               f'fill="url(#g-zone)" stroke="rgba(143,184,245,.55)" stroke-width="1.5" stroke-dasharray="7 6"/>')
    placed = [(left + 4, top + 4, left + 210, top + 34)]
    out.append(f'<text x="{left + 16}" y="{top + 28}" class="zone">★ ZONE IDÉALE</text>')

    for k in range(lo, hi + 1):
        for m in (1, 2, 5):
            if k == hi and m > 1:
                continue
            v = m * 10 ** k
            x = tx(v)
            out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{top + ph}" class="grid" '
                       f'{"" if m == 1 else 'opacity=".5"'}/>'
                       f'<text x="{x:.1f}" y="{top + ph + 30}" text-anchor="middle" class="axis">{html.escape(tick_fmt(v))}</text>')
    steps = round((y_hi - y_lo) * 20)
    for k in range(steps + 1):
        v = y_lo + k / 20
        out.append(f'<line x1="{left}" x2="{left + pw}" y1="{ty(v):.1f}" y2="{ty(v):.1f}" class="grid"/>'
                   f'<text x="{left - 12}" y="{ty(v) + 6:.1f}" text-anchor="end" class="axis">{pct(v)}</text>')
    out.append(f'<text x="{left + pw / 2}" y="{height - 8}" text-anchor="middle" class="axis-title">{html.escape(x_title)} →</text>'
               f'<text transform="translate(18,{top + ph / 2}) rotate(-90)" text-anchor="middle" class="axis-title">↑ précision</text>')

    frontier, best = [], -1.0
    for s in sorted(scores, key=lambda s: (x_of(s), -s.balanced)):
        if s.balanced > best:
            frontier.append(s)
            best = s.balanced
    on_front = {s.model for s in frontier}
    if len(frontier) > 1:
        pts = " ".join(f"{tx(x_of(s)):.1f},{ty(s.balanced):.1f}" for s in frontier)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#ffd27a" stroke-width="3" stroke-dasharray="10 7" '
                   f'stroke-linejoin="round" opacity=".9"/>')

    placed += [(tx(x_of(s)) - 13, ty(s.balanced) - 13, tx(x_of(s)) + 13, ty(s.balanced) + 13) for s in scores]
    dots, labels, leaders = [], [], []
    for s in sorted(scores, key=lambda s: (s.model != jev_model, s.model not in on_front, -s.balanced)):
        px, py = tx(x_of(s)), ty(s.balanced)
        jev = s.model == jev_model
        if jev:
            dots.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="22" fill="none" stroke="#fff" stroke-width="3" filter="url(#glow)"/>')
        dots.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{13 if jev else 10}" fill="{SOLID[s.family]}" stroke="#0b1022" stroke-width="3"/>')
        text = f"{name(s)}  {pct(s.balanced)}" if jev or s.model in on_front else name(s)
        w, hgt = 10.6 * len(text) + (12 if jev else 0), 22
        gap = 26 if jev else 18
        # Au plus pres d'abord ; plus loin, une ligne de rappel relie l'etiquette a son point, sans quoi
        # un nom pose au milieu d'une grappe ne dit plus a quel point il appartient.
        for reach in (0, 34, 70, 110):
            found = False
            for ux, uy in ((1, 0), (-1, 0), (1, -1), (1, 1), (-1, -1), (-1, 1), (0, -1), (0, 1)):
                dx = ux * (gap + reach * 0.9)
                dy = uy * (gap + reach * 0.6) + (7 if uy == 0 else 14 if uy > 0 else 0)
                anchor = "start" if ux > 0 else "end" if ux < 0 else "middle"
                x0 = px + dx if anchor == "start" else px + dx - w if anchor == "end" else px - w / 2
                box = (x0, py + dy - hgt + 4, x0 + w, py + dy + 6)
                inside = box[0] >= left and box[2] <= left + pw and box[1] >= top and box[3] <= top + ph
                if inside and not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed):
                    placed.append(box)
                    cls = "jev" if jev else "front" if s.model in on_front else ""
                    if reach:
                        ex = box[0] - 4 if ux > 0 else box[2] + 4 if ux < 0 else px
                        ey = py + dy - 7 if uy == 0 else box[3] if uy < 0 else box[1]
                        leaders.append(f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                                       f'stroke="rgba(223,227,240,.45)" stroke-width="1.5"/>')
                    labels.append(f'<text x="{px + dx:.1f}" y="{py + dy:.1f}" text-anchor="{anchor}" class="pt-lbl {cls}">'
                                  f'{html.escape(text)}</text>')
                    found = True
                    break
            if found:
                break
    return "\n".join(out + leaders + dots + labels + ["</svg>"])


# --- Les cinq diapositives -------------------------------------------------------------------------

MATRIX_LEGEND = ('<span><i class="ring"></i>Jev, le juge visé</span>',
                 '<span><i class="dash"></i>Frontière de Pareto</span>',
                 '<span><i class="zone-chip"></i>Zone idéale</span>')


def slides(scores, jev, pairs: int) -> list[str]:
    jm = jev.model if jev else ""
    total = 5
    by_bal = sorted(scores, key=lambda s: -s.balanced)
    by_time = sorted(scores, key=lambda s: s.mean_ms)
    by_cost = sorted(scores, key=lambda s: s.total_cost)
    rank = lambda ordered: next(i + 1 for i, s in enumerate(ordered) if s.model == jm)  # noqa: E731
    out = []

    # 1. Precision
    a, b = by_bal[0], by_bal[1]
    title = (f"<em>{name(a)}</em> et <em>{name(b)}</em> jugent le mieux" if a.balanced - b.balanced <= 0.02
             else f"<em>{name(a)}</em> juge le mieux")
    deck = (f"Le juge visé, <b>Jev</b>, finit <b>{rank(by_bal)}<sup>e</sup> sur {len(scores)}</b> "
            f"avec {pct(jev.balanced)} : il laisse passer {jev.fn} contraintes fausses sur {jev.tp + jev.fn}."
            if jev else "")
    out.append(slide(1, total, "Banc du juge · précision", title, deck,
                     "<span>Exactitude équilibrée</span> (fautes arrêtées + traductions justes admises) "
                     "· 50 % = hasard · <span>plus haut = mieux</span>",
                     hbars(scores, lambda s: s.balanced, pct, "high", jm), legend(), pairs))

    # 2. Temps
    f, slow = by_time[0], by_time[-1]
    title = f"<em>{name(f)}</em> répond le plus vite : {ms(f.mean_ms)}"
    deck = f"{name(slow)} met <b>{ratio(slow.mean_ms, f.mean_ms)}× plus de temps</b> par jugement."
    decision = [s for s in scores if s.family == "decision"]
    if decision and all(s.mean_ms < 1000 for s in decision):
        deck += f" Les {len(decision)} modèles de décision restent tous sous la seconde."
    out.append(slide(2, total, "Banc du juge · vitesse", title, deck,
                     "<span>Temps moyen</span> par jugement, de l'envoi de la requête à la réponse · "
                     "<span>plus bas = mieux</span>",
                     hbars(scores, lambda s: s.mean_ms, ms, "low", jm), legend(), pairs))

    # 3. Cout
    c, dear = by_cost[0], by_cost[-1]
    title = f"<em>{pairs} jugements</em> pour {money(c.total_cost)}"
    deck = (f"C'est {name(c)} : <b>{money(c.cost_per_1000)} les 1 000 jugements</b>, "
            f"{ratio(dear.total_cost, c.total_cost)}× moins que {name(dear)}"
            + (f" et {ratio(jev.total_cost, c.total_cost)}× moins que Jev." if jev and jev is not c else "."))
    out.append(slide(3, total, "Banc du juge · coût", title, deck,
                     f"<span>Coût total</span> des {pairs} jugements, tarif catalogue × jetons mesurés · "
                     "<span>plus bas = mieux</span>",
                     hbars(scores, lambda s: s.total_cost, money, "low", jm), legend(), pairs))

    # 4. Matrice precision / cout
    top = by_bal[0]
    value = min((s for s in scores if s.balanced >= top.balanced - 0.02), key=lambda s: s.total_cost)
    if value is top:
        title, deck = f"<em>{name(top)}</em> est le plus précis et le moins cher", ""
    else:
        factor = ratio(top.total_cost, value.total_cost)
        title = f"La précision du meilleur, <em>{factor}× moins cher</em>"
        deck = (f"<b>{name(value)}</b> : {pct(value.balanced)} pour {money(value.total_cost)}. "
                f"<b>{name(top)}</b> : {pct(top.balanced)} pour {money(top.total_cost)}. "
                f"Un point d'écart sur {pairs} paires n'est pas un résultat ; un facteur {factor}, si.")
    out.append(slide(4, total, "Matrice de décision · précision × coût", title, deck,
                     "Coût en <span>échelle logarithmique</span> · axe des précisions zoomé · "
                     "zone idéale = plus précis <i>et</i> moins cher que la médiane",
                     scatter(scores, lambda s: s.total_cost, tick_money, f"coût total des {pairs} jugements (log)", jm),
                     legend(*MATRIX_LEGEND), pairs))

    # 5. Matrice precision / temps
    fast = [s for s in scores if s.mean_ms < 1000]
    lead = max(fast, key=lambda s: s.balanced) if fast else by_bal[0]
    title = f"Sous la seconde, <em>{name(lead)}</em> mène avec {pct(lead.balanced)}"
    deck = ""
    if jev and jev is not lead and jev.mean_ms < lead.mean_ms:
        deck = (f"Jev lui reprend <b>{lead.mean_ms - jev.mean_ms:.0f}{NB}ms</b>… et lui cède "
                f"<b>{(lead.balanced - jev.balanced) * 100:.0f} points</b> de précision. "
                f"Le seul juge plus précis, {name(by_bal[0])}, met {ms(by_bal[0].mean_ms)}.")
    out.append(slide(5, total, "Matrice de décision · précision × temps", title, deck,
                     "Temps moyen en <span>échelle logarithmique</span> · axe des précisions zoomé · "
                     "zone idéale = plus précis <i>et</i> plus rapide que la médiane",
                     scatter(scores, lambda s: s.mean_ms, tick_ms, "temps moyen par jugement (log)", jm),
                     legend(*MATRIX_LEGEND), pairs))
    return out


def page(sections: list[str]) -> str:
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Banc du juge — LinkedIn</title>'
            f"<style>{CSS}</style></head><body>{''.join(sections)}</body></html>")


def edge() -> str:
    for candidate in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                      r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", shutil.which("chrome")):
        if candidate and Path(candidate).exists():
            return candidate
    sys.exit("Ni Edge ni Chrome : les pages HTML sont ecrites, le rendu PNG/PDF est a faire a la main.")


def main() -> None:
    pairs, _, _, scores, jev = load_scores()
    if any(s.mean_ms is None for s in scores):
        sys.exit("Temps non mesure pour un juge : lancer d'abord `python -m evals.judge_bench --live`.")
    OUT.mkdir(exist_ok=True)
    sections = slides(scores, jev, len(pairs))
    browser = edge()
    stems = ["1-precision", "2-temps", "3-cout", "4-matrice-cout", "5-matrice-temps"]
    for stem, section in zip(stems, sections):
        source = OUT / f"{stem}.html"
        source.write_text(page([section]), encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--window-size={W},{H}", f"--screenshot={OUT / f'{stem}.png'}", source.as_uri()],
                       check=True, capture_output=True)
    carousel = OUT / "carrousel.html"
    carousel.write_text(page(sections), encoding="utf-8")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT / 'carrousel.pdf'}", carousel.as_uri()], check=True, capture_output=True)
    print(f"{len(sections)} diapositives et le carrousel PDF dans {OUT}")


if __name__ == "__main__":
    main()
