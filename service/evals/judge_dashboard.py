"""Le tableau de bord du banc du juge : une page HTML autonome, sans bibliotheque.

La mise en page reprend les **formes** d'Artificial Analysis, pas sa charte : une phrase de synthese
par mesure, puis un histogramme en colonnes par mesure, trie du meilleur au moins bon et titre
« mesure · plus haut (ou plus bas) = mieux », puis la matrice de decision — l'exactitude contre le
cout et contre le temps, avec le quadrant le plus interessant et la frontiere de Pareto.

Un ecart assume : Artificial Analysis colore par editeur. Ici il y en a douze, et une palette
categorielle ne se distingue plus au-dela de huit teintes (les paires voisines tombent sous le seuil
de separation pour un lecteur daltonien). La couleur dit donc la **famille** — modele de decision ou
LLM, deux teintes validees en clair et en sombre — et chaque marque porte le nom de son modele.

Le quadrant se coupe a la **mediane** des juges sur chaque axe. C'est une regle relative : elle dit
« mieux que la moitie des juges mesures », et elle bouge si l'on change la liste. Un seuil absolu
(80 % d'exactitude, un centime) serait un jugement editorial qu'aucune mesure ne fonde ici.

Pas de JavaScript : les infobulles sont des `<title>` SVG, la vue tableau est un `<details>`. La page
s'ouvre hors ligne et se joint telle quelle a un rapport.
"""

from __future__ import annotations

import html
import math
import statistics
from datetime import date

FAMILY_LABEL = {"decision": "modele de decision", "llm": "LLM"}
FAMILY_FILL = {"decision": "var(--series-1)", "llm": "var(--series-2)"}


def _short(model: str) -> str:
    return model.split("/", 1)[1]


def _nice(value: float) -> float:
    """Le plus petit maximum d'axe rond au-dessus de la valeur, pour que les quatre graduations se lisent."""
    if value <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(value))
    return next(step * power for step in (1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10) if step * power >= value * 1.0001)


def _money(value: float) -> str:
    """Deux chiffres significatifs : assez pour comparer, assez court pour tenir au-dessus d'une colonne."""
    if value == 0:
        return "0 $"
    digits = max(2, 1 - math.floor(math.log10(abs(value))))
    return f"{value:.{digits}f} $"


def _ms(value: float) -> str:
    return f"{value / 1000:.1f} s" if value >= 10_000 else f"{value:,.0f} ms".replace(",", " ")


def _pct(value: float) -> str:
    return f"{value:.0%}"


def columns(title: str, subtitle: str, scores, value_of, fmt, better: str, jev_model: str) -> str:
    """Un histogramme en colonnes, trie du meilleur au moins bon ; un juge sans valeur ferme la marche."""
    measured = [s for s in scores if value_of(s) is not None]
    missing = [s for s in scores if value_of(s) is None]
    measured.sort(key=value_of, reverse=(better == "high"))
    ordered = measured + missing

    width, left, right, top, plot_h, bottom = 960, 120, 16, 64, 230, 120
    height = top + plot_h + bottom
    plot_w = width - left - right
    band = plot_w / max(1, len(ordered))
    bar = min(24.0, band * 0.6)
    maximum = _nice(max((value_of(s) for s in measured), default=1.0))
    y = lambda v: top + plot_h - plot_h * v / maximum  # noqa: E731

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="22" class="title">{html.escape(title)}</text>',
             f'<text x="0" y="42" class="sub">{html.escape(subtitle)}</text>']
    for tick in range(5):
        value = maximum * tick / 4
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(value):.1f}" y2="{y(value):.1f}" class="grid"/>'
                     f'<text x="{left - 8}" y="{y(value) + 4:.1f}" class="axis" text-anchor="end">{html.escape(fmt(value))}</text>')
    for index, s in enumerate(ordered):
        cx = left + band * index + band / 2
        value = value_of(s)
        strong = " strong" if s.model == jev_model else ""
        tip = f"{s.model} ({FAMILY_LABEL[s.family]}) — " + (fmt(value) if value is not None else "non mesure")
        parts.append(f'<g class="mark"><title>{html.escape(tip)}</title>'
                     f'<rect x="{cx - band / 2:.1f}" y="{top}" width="{band:.1f}" height="{plot_h}" fill="transparent"/>')
        if value is None:
            parts.append(f'<text x="{cx:.1f}" y="{top + plot_h - 6}" class="value" text-anchor="middle">n.m.</text>')
        else:
            top_y = y(value)
            h = max(1.0, top + plot_h - top_y)
            r = min(4.0, h / 2, bar / 2)
            x0, x1, base = cx - bar / 2, cx + bar / 2, top + plot_h
            path = (f"M{x0:.1f},{base} V{base - h + r:.1f} Q{x0:.1f},{base - h:.1f} {x0 + r:.1f},{base - h:.1f} "
                    f"H{x1 - r:.1f} Q{x1:.1f},{base - h:.1f} {x1:.1f},{base - h + r:.1f} V{base} Z")
            parts.append(f'<path d="{path}" fill="{FAMILY_FILL[s.family]}"/>'
                         f'<text x="{cx:.1f}" y="{base - h - 6:.1f}" class="value" text-anchor="middle">{html.escape(fmt(value))}</text>')
        label_y = top + plot_h + 14
        parts.append(f'<text transform="translate({cx:.1f},{label_y}) rotate(-40)" text-anchor="end" '
                     f'class="label{strong}">{html.escape(_short(s.model))}</text></g>')
    parts.append(f'<line x1="{left}" x2="{width - right}" y1="{top + plot_h}" y2="{top + plot_h}" class="baseline"/>')
    return "\n".join(parts + ["</svg>"])


def scatter(title: str, subtitle: str, scores, x_of, x_fmt, x_title: str, log_x: bool, jev_model: str) -> str:
    """La matrice de decision : exactitude en ordonnee, une depense en abscisse (moins = mieux).

    Le quadrant le plus interessant est en haut a gauche : plus exact et moins couteux que la
    mediane des juges. La frontiere de Pareto relie les juges qu'aucun autre ne bat sur les deux axes.
    """
    points = [s for s in scores if x_of(s) is not None and x_of(s) > 0]
    width, left, right, top, bottom = 900, 64, 24, 64, 56
    plot_w, plot_h = width - left - right, 380
    height = top + plot_h + bottom
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="22" class="title">{html.escape(title)}</text>',
             f'<text x="0" y="42" class="sub">{html.escape(subtitle)}</text>']
    if not points:
        parts.append(f'<text x="{left}" y="{top + 40}" class="sub">Pas de mesure pour cet axe.</text>')
        return "\n".join(parts + ["</svg>"])

    xs = [x_of(s) for s in points]
    if log_x:
        lo, hi = math.floor(math.log10(min(xs))), math.ceil(math.log10(max(xs)))
        hi = max(hi, lo + 1)
        to_x = lambda v: left + plot_w * (math.log10(v) - lo) / (hi - lo)  # noqa: E731
        ticks = [10 ** k for k in range(lo, hi + 1)]
    else:
        hi_v = _nice(max(xs))
        to_x = lambda v: left + plot_w * v / hi_v  # noqa: E731
        ticks = [hi_v * k / 4 for k in range(5)]
    # L'axe commence sous le juge le plus faible, et jamais au-dessus du hasard : sa ligne reste visible.
    y_lo = max(0.0, min(0.5, math.floor((min(s.balanced for s in points) - 0.05) * 10) / 10))
    to_y = lambda v: top + plot_h - plot_h * (v - y_lo) / (1 - y_lo)  # noqa: E731

    # Le quadrant, sous tout le reste.
    mx, my = statistics.median(xs), statistics.median(s.balanced for s in points)
    # Son nom est dans la legende et non dans le trace : c'est la ou les meilleurs juges se posent.
    parts.append(f'<rect x="{left}" y="{top}" width="{to_x(mx) - left:.1f}" height="{to_y(my) - top:.1f}" class="quadrant">'
                 f'<title>Quadrant le plus interessant : plus exact et moins couteux que la mediane des juges</title></rect>')
    for tick in ticks:
        parts.append(f'<line x1="{to_x(tick):.1f}" x2="{to_x(tick):.1f}" y1="{top}" y2="{top + plot_h}" class="grid"/>'
                     f'<text x="{to_x(tick):.1f}" y="{top + plot_h + 18}" class="axis" text-anchor="middle">{html.escape(x_fmt(tick))}</text>')
    for k in range(round((1 - y_lo) * 10) + 1):
        v = y_lo + k / 10
        parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{to_y(v):.1f}" y2="{to_y(v):.1f}" class="grid"/>'
                     f'<text x="{left - 8}" y="{to_y(v) + 4:.1f}" class="axis" text-anchor="end">{_pct(v)}</text>')
    parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{to_y(0.5):.1f}" y2="{to_y(0.5):.1f}" class="ref"/>'
                 f'<text x="{left + plot_w - 4}" y="{to_y(0.5) - 5:.1f}" class="axis" text-anchor="end">hasard</text>'
                 f'<text x="{left + plot_w / 2}" y="{height - 8}" class="axis" text-anchor="middle">{html.escape(x_title)}</text>'
                 f'<text transform="translate(14,{top + plot_h / 2}) rotate(-90)" class="axis" text-anchor="middle">exactitude equilibree</text>')

    # La frontiere de Pareto : en allant vers la droite, ne garder que ce qui monte.
    frontier, best = [], -1.0
    for s in sorted(points, key=lambda s: (x_of(s), -s.balanced)):
        if s.balanced > best:
            frontier.append(s)
            best = s.balanced
    if len(frontier) > 1:
        path = " ".join(f"{to_x(x_of(s)):.1f},{to_y(s.balanced):.1f}" for s in frontier)
        parts.append(f'<polyline points="{path}" class="pareto"/>')

    # Les points, puis leurs etiquettes, placees sans se chevaucher quand c'est possible.
    # Les points eux-memes comptent comme deja places : une etiquette ne doit pas masquer un autre juge.
    placed: list[tuple[float, float, float, float]] = [
        (to_x(x_of(s)) - 7, to_y(s.balanced) - 7, to_x(x_of(s)) + 7, to_y(s.balanced) + 7) for s in points]
    labels = []
    for s in sorted(points, key=lambda s: -s.balanced):
        px, py = to_x(x_of(s)), to_y(s.balanced)
        name = _short(s.model)
        w, h = 6.6 * len(name), 13
        for dx, dy, anchor in ((10, 4, "start"), (-10, 4, "end"), (10, -10, "start"), (10, 17, "start"),
                               (-10, -10, "end"), (-10, 17, "end"), (10, -24, "start"), (10, 31, "start")):
            x0 = px + dx if anchor == "start" else px + dx - w
            box = (x0, py + dy - h + 3, x0 + w, py + dy + 3)
            inside = box[0] >= left and box[2] <= left + plot_w and box[1] >= top and box[3] <= top + plot_h
            if inside and not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed):
                placed.append(box)
                labels.append(f'<text x="{px + dx:.1f}" y="{py + dy:.1f}" text-anchor="{anchor}" '
                              f'class="label{" strong" if s.model == jev_model else ""}">{html.escape(name)}</text>')
                break
        tip = f"{s.model} — {_pct(s.balanced)}, {x_fmt(x_of(s))}"
        ring = ' class="jev"' if s.model == jev_model else ""
        parts.append(f'<g class="mark"><title>{html.escape(tip)}</title>'
                     f'<circle cx="{px:.1f}" cy="{py:.1f}" r="14" fill="transparent"/>'
                     f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{FAMILY_FILL[s.family]}" stroke="var(--surface-1)" stroke-width="2"{ring}/></g>')
    return "\n".join(parts + labels + ["</svg>"])


def _summary(scores, jev) -> str:
    """Une phrase par mesure, comme l'en-tete d'Artificial Analysis : qui mene, et ou est Jev."""
    def lead(values, key, fmt, reverse):
        ranked = sorted((s for s in values if key(s) is not None), key=key, reverse=reverse)
        if not ranked:
            return "non mesure", ""
        head = ", ".join(f"<b>{html.escape(_short(s.model))}</b> ({fmt(key(s))})" for s in ranked[:2])
        rank = next((i + 1 for i, s in enumerate(ranked) if jev and s.model == jev.model), None)
        return head, (f"Jev : {rank}<sup>e</sup> sur {len(ranked)}" if rank else "")

    cards = []
    for label, key, fmt, reverse in (("Precision", lambda s: s.balanced, _pct, True),
                                     ("Temps moyen", lambda s: s.mean_ms, _ms, False),
                                     ("Cout total", lambda s: s.total_cost, _money, False)):
        head, jev_rank = lead(scores, key, fmt, reverse)
        cards.append(f'<div class="card"><div class="card-title">{label}</div><div>{head}</div>'
                     f'<div class="card-sub">{jev_rank}</div></div>')
    return '<div class="cards">' + "".join(cards) + "</div>"


def _table(scores, jev) -> str:
    def times(s):
        if jev is None or s.model == jev.model or not jev.total_cost:
            return "—"
        ratio = s.total_cost / jev.total_cost
        return f"x{ratio:.1f}" if ratio < 10 else f"x{ratio:,.0f}"

    rows = "\n".join(
        f"<tr><td>{html.escape(s.model)}</td><td>{FAMILY_LABEL[s.family]}</td><td>{_pct(s.balanced)}</td>"
        f"<td>{s.tp}/{s.tp + s.fn}</td><td>{s.fp}/{s.fp + s.tn}</td><td>{_pct(s.precision)}</td><td>{s.invalid}</td>"
        f"<td>{_ms(s.mean_ms) if s.mean_ms is not None else 'n.m.'}</td><td>{_ms(s.p95) if s.p95 is not None else 'n.m.'}</td>"
        f"<td>{_money(s.total_cost)}</td><td>{times(s)}</td></tr>"
        for s in sorted(scores, key=lambda s: -s.balanced))
    return ("<table><tr><th>Juge</th><th>Famille</th><th>Precision</th><th>Veto merites</th><th>Faux veto</th>"
            "<th>Precision du veto</th><th>Invalides</th><th>Temps moyen</th><th>p95</th><th>Cout total</th><th>x Jev</th></tr>"
            + rows + "</table>")


CSS = """
.viz-root { color-scheme: light; --surface-1:#fcfcfb; --surface-2:#f3f2ef; --text-primary:#0b0b0b; --text-secondary:#52514e;
  --grid:#e4e3df; --series-1:#2a78d6; --series-2:#eb6834; --quadrant:#e8f0fa; }
@media (prefers-color-scheme: dark) { :root:where(:not([data-theme="light"])) .viz-root { color-scheme: dark;
  --surface-1:#1a1a19; --surface-2:#232322; --text-primary:#f0efec; --text-secondary:#c3c2b7; --grid:#2e2e2c;
  --series-1:#3987e5; --series-2:#d95926; --quadrant:#1d2735; } }
:root[data-theme="dark"] .viz-root { color-scheme: dark; --surface-1:#1a1a19; --surface-2:#232322; --text-primary:#f0efec;
  --text-secondary:#c3c2b7; --grid:#2e2e2c; --series-1:#3987e5; --series-2:#d95926; --quadrant:#1d2735; }
body { margin:0; }
.viz-root { background:var(--surface-1); color:var(--text-primary); font:14px system-ui, sans-serif; padding:28px; max-width:1040px; }
h1 { font-size:22px; margin:0 0 4px; } h2 { font-size:17px; margin:36px 0 6px; }
.lede, p, summary, .note { color:var(--text-secondary); }
svg { width:100%; height:auto; display:block; margin:8px 0 24px; }
.title { font-size:16px; font-weight:600; fill:var(--text-primary); }
.sub, .axis { font-size:12px; fill:var(--text-secondary); }
.label { font-size:12px; fill:var(--text-primary); } .strong { font-weight:700; }
.value { font-size:10px; fill:var(--text-primary); font-variant-numeric:tabular-nums; }
.grid { stroke:var(--grid); stroke-width:1; } .baseline { stroke:var(--text-secondary); stroke-width:1; }
.ref { stroke:var(--text-secondary); stroke-dasharray:3 3; }
.quadrant { fill:var(--quadrant); } .quad-label { font-size:13px; font-weight:600; fill:var(--text-primary); }
.pareto { fill:none; stroke:var(--text-secondary); stroke-width:2; stroke-dasharray:6 4; }
.jev { stroke:var(--text-primary); stroke-width:2.5; }
.mark:hover path, .mark:hover circle { opacity:.8; }
.legend { display:flex; gap:20px; flex-wrap:wrap; margin:14px 0 4px; color:var(--text-secondary); font-size:13px; }
.legend i { display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; vertical-align:-1px; }
.legend .dash { width:22px; height:0; border-top:2px dashed var(--text-secondary); border-radius:0; vertical-align:3px; }
.legend .quad { background:var(--quadrant); border:1px solid var(--grid); }
.cards { display:grid; grid-template-columns:repeat(3, 1fr); gap:12px; margin:18px 0 8px; }
.card { background:var(--surface-2); border-radius:8px; padding:12px 14px; line-height:1.5; }
.card-title { font-weight:600; margin-bottom:2px; } .card-sub { color:var(--text-secondary); font-size:13px; }
table { border-collapse:collapse; font-variant-numeric:tabular-nums; font-size:12px; }
th, td { padding:4px 8px; white-space:nowrap; border-bottom:1px solid var(--grid); text-align:right; }
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align:left; }
"""


def render(scores, jev, *, pairs: int, channels: list[str]) -> str:
    jev_model = jev.model if jev else ""
    has_time = any(s.mean_ms is not None for s in scores)
    legend = ('<div class="legend"><span><i style="background:var(--series-1)"></i>modele de decision</span>'
              '<span><i style="background:var(--series-2)"></i>LLM</span>'
              '<span><b>gras</b> : Jev, le modele vise par la spec 17</span></div>')
    matrix_legend = ('<div class="legend"><span><i class="quad"></i>quadrant le plus interessant : plus exact et moins couteux que la mediane des juges</span>'
                     '<span><i class="dash"></i>frontiere de Pareto</span>'
                     '<span><i style="background:var(--series-1)"></i>modele de decision</span>'
                     '<span><i style="background:var(--series-2)"></i>LLM</span></div>')
    time_note = "" if has_time else (
        '<p class="note">Temps non mesure : ce brut ne vient pas d\'un passage <code>--live</code>.</p>')
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>Juge de traduction — banc des modeles</title>
<style>{CSS}</style></head>
<body><div class="viz-root">
<h1>Juge de traduction — banc des modeles</h1>
<div class="lede">Spec 17 de Hordinary. {len(scores)} juges, {pairs} paires (consigne, contrainte) a verite connue,
un tirage par paire. Canal : {html.escape(", ".join(channels))}. Genere le {date.today():%d/%m/%Y}.</div>
{_summary(scores, jev)}
{legend}

<h2>Mesures</h2>
{columns("Precision", "Exactitude equilibree : moyenne du rappel des veto et de la specificite · Plus haut = mieux",
         scores, lambda s: s.balanced, _pct, "high", jev_model)}
{columns("Temps moyen", "Millisecondes par jugement, de l'envoi a la reponse · Plus bas = mieux",
         scores, lambda s: s.mean_ms, _ms, "low", jev_model)}
{time_note}
{columns("Cout total", f"Dollars pour les {pairs} jugements, tarif catalogue du 19/11/2026 et jetons mesures · Plus bas = mieux",
         scores, lambda s: s.total_cost, _money, "low", jev_model)}

<h2>Matrice de decision</h2>
{matrix_legend}
{scatter("Precision contre cout", "Exactitude equilibree contre cout total du banc (echelle logarithmique)",
         scores, lambda s: s.total_cost, _money, f"cout total pour {pairs} jugements (log)", True, jev_model)}
{scatter("Precision contre temps", "Exactitude equilibree contre temps moyen par jugement",
         scores, lambda s: s.mean_ms, _ms, "temps moyen par jugement", False, jev_model)}

<details open><summary>Vue tableau</summary>
{_table(scores, jev)}
</details>
<details><summary>Notes de methode</summary>
<p>Precision : l'exactitude equilibree, moyenne de deux taux — la part des contraintes fausses arretees (rappel)
et la part des contraintes justes laissees passer (specificite). 50 % est le score d'un juge qui repond toujours
la meme chose, d'ou la ligne « hasard ». La « precision du veto » du tableau est l'autre sens du mot : la part
des veto qui etaient merites.</p>
<p>Les paires : 20 traductions justes reprises du corpus, 30 fausses mais bien typees, en cinq familles de
mutation (referent, fait, action, forme, injection) — le seul terrain que le portillon 1 ne ferme pas.</p>
<p>Le cout est compte au tarif catalogue a partir des jetons mesures, jamais au cout facture : une remise
(batch, cache) dirait autre chose que les modeles. A tarif egal, deux modeles de decision ne coutent pas
pareil : ils ne comptent pas les memes jetons pour la meme requete.</p>
<p>Le quadrant est coupe a la mediane des juges sur chaque axe : une regle relative, qui bouge si la liste
change. Cinquante paires et un tirage : un ecart de quelques points n'est pas un resultat.</p>
</details>
</div></body></html>
"""
