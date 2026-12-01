"""Draw the profile's SVGs from data/profile.json and data/stats.json.

Every image comes in two themes, matching leahweldon.com: "ink" for GitHub's
dark mode and "paper" for light mode. Fonts are subset to the characters each
image uses and embedded, so the images look the same everywhere.

    python scripts/build.py
"""

from __future__ import annotations

import base64
import io
import json
import math
import random
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "fonts"
ASSETS = ROOT / "assets"

THEMES = {
    "dark": {  # leahweldon.com "ink"
        "bg": "#0e1320", "surface": "#151b2b", "line": "#262e42", "text": "#ece6da",
        "soft": "#c5c2bb", "muted": "#98a0b3", "accent": "#ff8d6b", "on_accent": "#1a0e0a",
        "accent_soft": "#ff8d6b33", "track": "#1d2436",
    },
    "light": {  # leahweldon.com "paper"
        "bg": "#f3efe6", "surface": "#fbf8f1", "line": "#dcd5c6", "text": "#1b1b1f",
        "soft": "#3d3c44", "muted": "#5f5e66", "accent": "#2e46e6", "on_accent": "#ffffff",
        "accent_soft": "#2e46e622", "track": "#e8e2d4",
    },
}

FONT_FILES = {
    "serif": "InstrumentSerif-Regular.woff2",
    "serif-italic": "InstrumentSerif-Italic.woff2",
    "mono": "JetBrainsMono-Regular.woff2",
    "mono-medium": "JetBrainsMono-Medium.woff2",
    "sans": "Inter-Regular.woff2",
    "sans-semibold": "Inter-SemiBold.woff2",
}
FAMILY = {
    "serif": ("lw-serif", "normal", 400),
    "serif-italic": ("lw-serif", "italic", 400),
    "mono": ("lw-mono", "normal", 400),
    "mono-medium": ("lw-mono", "normal", 500),
    "sans": ("lw-sans", "normal", 400),
    "sans-semibold": ("lw-sans", "normal", 600),
}
FALLBACK = {"lw-serif": "Georgia, serif", "lw-mono": "ui-monospace, Menlo, monospace", "lw-sans": "system-ui, sans-serif"}

_fonts: dict[str, TTFont] = {}


def font(key: str) -> TTFont:
    if key not in _fonts:
        _fonts[key] = TTFont(FONTS / FONT_FILES[key])
    return _fonts[key]


def text_width(s: str, key: str, size: float) -> float:
    f = font(key)
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    total = 0
    for ch in s:
        glyph = cmap.get(ord(ch)) or cmap.get(ord("?"))
        total += hmtx[glyph][0]
    return total * size / upm


def wrap(s: str, key: str, size: float, width: float) -> list[str]:
    lines, line = [], ""
    for word in s.split():
        trial = f"{line} {word}".strip()
        if text_width(trial, key, size) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


class Svg:
    """Collects elements and the characters each font draws, then embeds subset fonts."""

    def __init__(self, w: int, h: int, label: str):
        self.w, self.h, self.label = w, h, label
        self.parts: list[str] = []
        self.css: list[str] = []
        self.used: dict[str, set[str]] = {}

    def add(self, s: str) -> None:
        self.parts.append(s)

    def text(self, x, y, s, key, size, fill, anchor="start", extra="", spacing=None) -> None:
        self.used.setdefault(key, set()).update(s)
        family, style, weight = FAMILY[key]
        ls = f' letter-spacing="{spacing}"' if spacing is not None else ""
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}, {FALLBACK[family]}" font-style="{style}" '
            f'font-weight="{weight}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{ls} {extra}>{escape(s)}</text>'
        )

    def font_css(self) -> str:
        rules = []
        for key, chars in sorted(self.used.items()):
            chars = set(chars) | {" "}
            src = TTFont(FONTS / FONT_FILES[key])
            opts = Options()
            opts.flavor = "woff2"
            opts.layout_features = ["kern", "liga"]
            opts.name_IDs = []
            opts.notdef_outline = True
            sub = Subsetter(opts)
            sub.populate(text="".join(sorted(chars)))
            sub.subset(src)
            src["head"].modified = src["head"].created  # keep the output identical between runs
            src.recalcTimestamp = False
            buf = io.BytesIO()
            src.flavor = "woff2"
            src.save(buf)
            family, style, weight = FAMILY[key]
            data = base64.b64encode(buf.getvalue()).decode()
            rules.append(
                f"@font-face{{font-family:{family};font-style:{style};font-weight:{weight};"
                f"src:url(data:font/woff2;base64,{data}) format('woff2')}}"
            )
        return "".join(rules)

    def render(self) -> str:
        css = self.font_css() + "".join(self.css) + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
            f'role="img" aria-label="{escape(self.label)}"><title>{escape(self.label)}</title>'
            f"<style>{css}</style>" + "".join(self.parts) + "</svg>\n"
        )


def frame(svg: Svg, t: dict, radius: int = 14) -> None:
    svg.add(
        f'<rect x="0.5" y="0.5" width="{svg.w - 1}" height="{svg.h - 1}" rx="{radius}" '
        f'fill="{t["bg"]}" stroke="{t["line"]}"/>'
    )


def save(name: str, theme: str, svg: Svg) -> None:
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / f"{name}-{theme}.svg").write_text(svg.render())


def ago(iso: str, now: datetime) -> str:
    then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    days = (now.date() - then.date()).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    return then.strftime("%-d %b").lower()


# ---------------------------------------------------------------- header


def particles(text: str, size: int, step: int) -> list[tuple[float, float]]:
    """Samples points inside the italic serif name, like the hero on leahweldon.com."""
    ttf = io.BytesIO()
    f = TTFont(FONTS / FONT_FILES["serif-italic"])
    f.flavor = None
    f.save(ttf)
    ttf.seek(0)
    pil_font = ImageFont.truetype(ttf, size)
    left, top, right, bottom = pil_font.getbbox(text)
    img = Image.new("L", (right - left + 20, bottom - top + 20), 0)
    ImageDraw.Draw(img).text((10 - left, 10 - top), text, font=pil_font, fill=255)
    px = img.load()
    points = []
    for y in range(0, img.height, step):
        offset = (y // step % 2) * step / 2
        for x in range(int(offset), img.width, step):
            if px[x, y] > 140:
                points.append((x, y))
    return points, img.width, img.height


def header(data: dict, stats: dict, theme: str, now: datetime) -> Svg:
    t = THEMES[theme]
    W, H = 1000, 318
    svg = Svg(W, H, f"Leah Weldon, {data['role']}. Latest push: {stats['latest_repo']}.")
    frame(svg, t)

    # Faint background stars.
    rng = random.Random(7)
    stars = "".join(
        f'<circle cx="{rng.uniform(10, W - 10):.0f}" cy="{rng.uniform(10, H - 10):.0f}" r="{rng.choice([0.7, 1, 1.3])}"/>'
        for _ in range(46)
    )
    svg.add(f'<g fill="{t["muted"]}" opacity="0.35" class="stars">{stars}</g>')

    # The name, made of dots, with a slow brightness wave across it.
    pts, pw, ph = particles(data["name"], 186, 5)
    ox, oy = 40, 30
    bands = 18
    groups: dict[int, list[str]] = {}
    for x, y in pts:
        band = min(bands - 1, int(x / pw * bands))
        groups.setdefault(band, []).append(f'<circle cx="{ox + x:.0f}" cy="{oy + y:.0f}" r="1.45"/>')
    for band, circles in sorted(groups.items()):
        svg.add(f'<g class="b" style="animation-delay:{band * 0.12:.2f}s">{"".join(circles)}</g>')
    svg.css.append(
        f".b{{fill:{t['text']};opacity:.82;animation:wave 6s ease-in-out infinite}}"
        "@keyframes wave{0%,100%{opacity:.82}12%{opacity:.35}24%{opacity:.95}36%{opacity:.82}}"
        ".stars{animation:tw 5s ease-in-out infinite alternate}@keyframes tw{to{opacity:.12}}"
    )
    svg.text(44, oy + ph + 12, f"{len(pts):,} particles · {data['site']}", "mono", 11, t["muted"])
    svg.text(W - 44, oy + ph + 12, data["role"], "mono", 11, t["muted"], anchor="end", spacing=1)

    # Terminal line that types each role in turn.
    y = oy + ph + 58
    svg.text(44, y, "~ $", "mono", 20, t["muted"])
    x0 = 92
    roles = data["roles"]
    slot, n = 3.2, len(roles)
    total = slot * n
    cw = text_width("m", "mono", 20)
    for i, role in enumerate(roles):
        width = len(role) * cw
        a, b = i / n * 100, (i + 1) / n * 100
        span = b - a
        type_end = a + span * 0.45
        hold_end = a + span * 0.85
        k = (
            f"@keyframes r{i}{{0%,{a:.2f}%{{width:0}}{type_end:.2f}%{{width:{width + 2:.0f}px}}"
            f"{hold_end:.2f}%{{width:{width + 2:.0f}px}}{b:.2f}%,100%{{width:0}}}}"
            f"@keyframes c{i}{{0%,{a:.2f}%{{transform:translateX(0);opacity:{1 if i == 0 else 0}}}"
            f"{a + 0.01:.2f}%{{opacity:1}}{type_end:.2f}%{{transform:translateX({width + 4:.0f}px)}}"
            f"{hold_end:.2f}%{{transform:translateX({width + 4:.0f}px)}}{b - 0.01:.2f}%{{transform:translateX(0);opacity:1}}"
            f"{b:.2f}%,100%{{opacity:0}}}}"
        )
        svg.css.append(k)
        steps = len(role)
        svg.css.append(
            f"#m{i}{{animation:r{i} {total}s steps({steps * 6},end) infinite}}"
            f".k{i}{{animation:c{i} {total}s steps({steps * 6},end) infinite}}"
        )
        svg.add(f'<clipPath id="cp{i}"><rect id="m{i}" x="{x0}" y="{y - 22}" height="30" width="0"/></clipPath>')
        svg.add(f'<g clip-path="url(#cp{i})">')
        svg.text(x0, y, role, "mono", 20, t["text"])
        svg.add("</g>")
        svg.add(f'<rect class="k{i}" x="{x0}" y="{y - 17}" width="11" height="21" fill="{t["accent"]}" opacity="0"/>')
    svg.css.append(".k0{opacity:1}")

    # Live chips.
    chips = [
        (True, f"latest push: {stats['latest_repo']} · {ago(stats['latest_push'], now)}"),
        (False, f"{stats['public_repos']} public repos"),
    ]
    if stats.get("commits_this_year"):
        chips.append((False, f"{stats['commits_this_year']:,} commits in {stats['year']}"))
    cx, cy = 44, y + 26
    for dot, label in chips:
        w = text_width(label, "mono", 12) + (40 if dot else 26)
        svg.add(f'<rect x="{cx}" y="{cy}" width="{w:.0f}" height="30" rx="15" fill="none" stroke="{t["line"]}"/>')
        tx = cx + 13
        if dot:
            svg.add(f'<circle class="pulse" cx="{cx + 16}" cy="{cy + 15}" r="4" fill="{t["accent"]}"/>')
            svg.add(f'<circle cx="{cx + 16}" cy="{cy + 15}" r="7" fill="none" stroke="{t["accent"]}" opacity=".35"/>')
            tx = cx + 28
        svg.text(tx, cy + 19.5, label, "mono", 12, t["soft"])
        cx += w + 10
    svg.css.append(".pulse{animation:p 2.4s ease-in-out infinite}@keyframes p{50%{opacity:.35}}")
    return svg


# ---------------------------------------------------------------- awards


def trophy(x: float, y: float, colour: str) -> str:
    return (
        f'<g transform="translate({x},{y})" fill="none" stroke="{colour}" stroke-width="1.6" stroke-linejoin="round">'
        '<path d="M6 2h12v6a6 6 0 0 1-12 0z"/><path d="M6 4H2.5a3.5 3.5 0 0 0 4 4.8M18 4h3.5a3.5 3.5 0 0 1-4 4.8"/>'
        '<path d="M12 14v4M8 21h8M9 18h6"/></g>'
    )


def awards(data: dict, theme: str) -> Svg:
    t = THEMES[theme]
    W, H = 1000, 118
    items = data["awards"]
    svg = Svg(W, H, "Awards: " + "; ".join(f"{a['title']}, {a['event']} ({a['project']})" for a in items))
    frame(svg, t)
    col = W / len(items)
    for i, a in enumerate(items):
        x = i * col
        if i:
            svg.add(f'<line x1="{x:.0f}" y1="22" x2="{x:.0f}" y2="{H - 22}" stroke="{t["line"]}"/>')
        svg.add(trophy(x + 20, 26, t["accent"]))
        svg.text(x + 52, 44, a["title"], "serif", 20.5, t["text"])
        svg.text(x + 52, 68, a["event"], "sans", 12, t["soft"])
        svg.text(x + 52, 90, a["project"].lower(), "mono", 11, t["muted"])
    return svg


# ---------------------------------------------------------------- project cards


def motif(kind: str, x: float, y: float, w: float, h: float, t: dict, rng: random.Random) -> str:
    a, m, line = t["accent"], t["muted"], t["line"]
    out = []
    if kind == "bars":  # bypass rates by group, the dissertation's headline chart
        vals = [92, 92, 92, 83, 83, 83, 67, 67, 58]
        bw = w / len(vals)
        for i, v in enumerate(vals):
            bh = h * v / 100
            out.append(
                f'<rect class="grow" style="animation-delay:{i * 0.07:.2f}s" x="{x + i * bw + 2:.1f}" y="{y + h - bh:.1f}" '
                f'width="{bw - 4:.1f}" height="{bh:.1f}" rx="2" fill="{a}" opacity="{0.95 - i * 0.07:.2f}"/>'
            )
    elif kind == "hex":  # a honeycomb with one cell lit: the tripwire
        r = 13
        for row in range(5):
            for col in range(5):
                cx = x + 18 + col * r * 1.75 + (row % 2) * r * 0.875
                cy = y + 14 + row * r * 1.5
                if cx > x + w - 8:
                    continue
                pts = " ".join(
                    f"{cx + r * math.cos(math.radians(60 * k + 30)):.1f},{cy + r * math.sin(math.radians(60 * k + 30)):.1f}"
                    for k in range(6)
                )
                lit = (row, col) == (2, 2)
                cls = 'class="blink"' if lit else ""
                out.append(
                    f'<polygon points="{pts}" fill="{a if lit else "none"}" stroke="{a if lit else line}" '
                    f'{cls} stroke-width="1.3"/>'
                )
    elif kind == "cells":  # a swarm of creatures, a few of them predators
        for i in range(34):
            cx, cy = x + rng.uniform(6, w - 6), y + rng.uniform(6, h - 6)
            pred = i % 9 == 0
            out.append(
                f'<circle class="drift" style="animation-delay:-{rng.uniform(0, 6):.1f}s" cx="{cx:.1f}" cy="{cy:.1f}" '
                f'r="{5.5 if pred else rng.uniform(2.2, 3.8):.1f}" fill="{a if pred else "none"}" '
                f'stroke="{a if pred else m}" stroke-width="1.2" opacity="{1 if pred else 0.75}"/>'
            )
    elif kind == "contours":  # contour lines of a hilly island
        for i in range(7):
            k = 1 - i * 0.13
            path = []
            for s in range(0, 361, 12):
                ang = math.radians(s)
                rr = k * (1 + 0.18 * math.sin(3 * ang + i * 0.4) + 0.1 * math.cos(5 * ang))
                path.append(f"{x + w / 2 + rr * w * 0.42 * math.cos(ang):.1f},{y + h / 2 + rr * h * 0.42 * math.sin(ang):.1f}")
            out.append(
                f'<polygon points="{" ".join(path)}" fill="none" stroke="{a if i == 6 else m}" '
                f'stroke-width="1.2" opacity="{0.35 + i * 0.09:.2f}"/>'
            )
    elif kind == "highlight":  # a post with the risky phrases highlighted
        words = [7, 4, 9, 6, 5, 8, 3, 7, 6, 9, 4, 6, 8, 5]
        risky = {2, 6, 9}
        cx, cy, row = x, y + 6, 0
        for i, n in enumerate(words):
            ww = n * 6.4
            if cx + ww > x + w:
                cx, cy, row = x, cy + 22, row + 1
                if row > 3:
                    break
            fill = a if i in risky else m
            cls = 'class="blink"' if i in risky else ""
            out.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{ww:.1f}" height="11" rx="3" fill="{fill}" '
                f'opacity="{0.9 if i in risky else 0.3}" {cls}/>'
            )
            cx += ww + 7
    elif kind == "speedup":  # speed-ups across the 13 configurations
        vals = [6.2, 9, 14, 19, 26, 31, 40, 47, 58, 66, 77, 88, 98.3]
        bw = w / len(vals)
        for i, v in enumerate(vals):
            bh = h * v / 100
            out.append(
                f'<rect class="grow" style="animation-delay:{i * 0.05:.2f}s" x="{x + i * bw + 1.5:.1f}" y="{y + h - bh:.1f}" '
                f'width="{bw - 3:.1f}" height="{bh:.1f}" rx="1.5" fill="{a if i == len(vals) - 1 else m}" '
                f'opacity="{1 if i == len(vals) - 1 else 0.45}"/>'
            )
    elif kind == "code":  # an editor window: a prompt in, code out
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="none" stroke="{line}"/>')
        for k, c in enumerate([m, m, m]):
            out.append(f'<circle cx="{x + 10 + k * 9}" cy="{y + 9}" r="2.4" fill="{c}" opacity="0.6"/>')
        rows = [(0, 52), (1, 78), (1, 40), (2, 64), (1, 30), (0, 46)]
        for i, (indent, length) in enumerate(rows):
            ly = y + 24 + i * 11.5
            hl = i in (2, 3)
            out.append(
                f'<rect class="grow" style="animation-delay:{i * 0.08:.2f}s" x="{x + 10 + indent * 12}" y="{ly:.1f}" '
                f'width="{length}" height="5" rx="2.5" fill="{a if hl else m}" opacity="{0.9 if hl else 0.4}"/>'
            )
    elif kind == "pianoroll":  # a piano roll: the tune in grey, the model's continuation in colour
        notes = [(3, 2), (5, 1), (7, 2), (5, 1), (8, 3), (7, 1), (5, 2), (3, 2), (5, 1), (7, 2), (10, 2), (8, 1), (7, 3)]
        unit = w / sum(d for _, d in notes)
        cx = x
        for i, (n, d) in enumerate(notes):
            gen = i >= 7
            out.append(
                f'<rect class="grow" style="animation-delay:{i * 0.06:.2f}s" x="{cx:.1f}" y="{y + h - n * h / 11:.1f}" '
                f'width="{d * unit - 2:.1f}" height="8" rx="2" fill="{a if gen else m}" opacity="{0.95 if gen else 0.5}"/>'
            )
            cx += d * unit
        for k in range(1, 11):
            out.insert(0, f'<line x1="{x}" x2="{x + w}" y1="{y + h - k * h / 11 + 4:.1f}" y2="{y + h - k * h / 11 + 4:.1f}" stroke="{line}" opacity="0.6"/>')
    return "".join(out)


def card(p: dict, theme: str) -> Svg:
    t = THEMES[theme]
    W, H = 600, 330
    svg = Svg(W, H, f"{p['title']}: {p['text']} {p['metric']} {p['metric_label']}.")
    frame(svg, t, 16)
    svg.css.append(
        f".grow{{transform-box:fill-box;transform-origin:bottom;animation:g 1.1s cubic-bezier(.2,.8,.2,1) both}}"
        "@keyframes g{from{transform:scaleY(0)}}"
        ".blink{animation:bl 2.6s ease-in-out infinite}@keyframes bl{50%{opacity:.35}}"
        ".drift{animation:dr 6s ease-in-out infinite alternate}@keyframes dr{to{transform:translate(6px,-5px)}}"
    )
    pad = 34
    svg.text(pad, 50, p["meta"], "mono", 12, t["muted"], spacing=0.5)
    svg.text(pad, 98, p["title"], "serif", 40, t["text"])
    for i, line in enumerate(wrap(p["text"], "sans", 15, 330)[:4]):
        svg.text(pad, 132 + i * 23, line, "sans", 15, t["soft"])

    rng = random.Random(p["repo"])
    svg.add(motif(p["motif"], 404, 128, 166, 96, t, rng))

    svg.add(f'<line x1="{pad}" y1="{H - 88}" x2="{W - pad}" y2="{H - 88}" stroke="{t["line"]}"/>')
    svg.text(pad, H - 34, p["metric"], "serif", 50, t["accent"])
    mw = text_width(p["metric"], "serif", 50)
    for i, line in enumerate(wrap(p["metric_label"], "mono", 12, W - pad * 2 - mw - 24 - 110)[:2]):
        svg.text(pad + mw + 18, H - 52 + i * 18, line, "mono", 12, t["muted"])
    tag = "live demo ↗" if p.get("demo") else "view code ↗"
    tw = text_width(tag, "mono", 12) + 24
    svg.add(
        f'<rect x="{W - pad - tw:.0f}" y="{H - 62}" width="{tw:.0f}" height="28" rx="14" '
        f'fill="{t["accent"] if p.get("demo") else "none"}" stroke="{t["accent"] if p.get("demo") else t["line"]}"/>'
    )
    svg.text(W - pad - tw / 2, H - 43.5, tag, "mono", 12, t["on_accent"] if p.get("demo") else t["soft"], anchor="middle")
    return svg


# ---------------------------------------------------------------- research chart


def research(r: dict, theme: str) -> Svg:
    t = THEMES[theme]
    groups = r["groups"]
    W = 1000
    top, row = 92, 30
    H = top + row * len(groups) + 56
    svg = Svg(W, H, r["title"] + " " + "; ".join(f"{g}: {'n/a' if v is None else f'{v}%'}" for g, v in groups))
    frame(svg, t)
    svg.css.append(
        ".bar{transform-box:fill-box;transform-origin:left;animation:gx 1.2s cubic-bezier(.2,.8,.2,1) both}"
        "@keyframes gx{from{transform:scaleX(0)}}"
    )
    svg.text(40, 60, r["title"], "serif", 28, t["text"])
    label_w, x0, x1 = 150, 200, W - 110
    for i, (g, v) in enumerate(groups):
        y = top + i * row
        svg.text(x0 - 16, y + 15, g, "mono", 12.5, t["soft"], anchor="end")
        svg.add(f'<rect x="{x0}" y="{y + 3}" width="{x1 - x0}" height="16" rx="3" fill="{t["track"]}"/>')
        if v is None:
            svg.text(x0 + 10, y + 15.5, "n/a", "mono", 12, t["muted"])
            continue
        bw = (x1 - x0) * v / 100
        op = 0.45 + 0.55 * (v - 50) / 42
        svg.add(
            f'<rect class="bar" style="animation-delay:{i * 0.06:.2f}s" x="{x0}" y="{y + 3}" width="{bw:.1f}" height="16" '
            f'rx="3" fill="{t["accent"]}" opacity="{max(0.45, min(1, op)):.2f}"/>'
        )
        svg.text(x1 + 14, y + 16, f"{v:.1f}%", "mono", 13, t["text"])
    svg.text(40, H - 26, r["note"], "mono", 11, t["muted"])
    return svg


# ---------------------------------------------------------------- languages


LANGUAGE_ORDER_LIMIT = 7


def languages(stats: dict, theme: str) -> Svg:
    t = THEMES[theme]
    langs = list(stats["languages"].items())
    total = sum(v for _, v in langs) or 1
    top = langs[:LANGUAGE_ORDER_LIMIT]
    other = total - sum(v for _, v in top)
    if other > 0:
        top.append(("other", other))
    W, H = 1000, 128
    svg = Svg(W, H, "Languages across my public repositories: " + ", ".join(f"{k} {v / total:.0%}" for k, v in top))
    frame(svg, t)
    svg.text(40, 40, "~/languages", "mono", 13, t["muted"])
    svg.text(W - 40, 40, f"by bytes of code across {stats['public_repos']} public repos · updated daily", "mono", 11, t["muted"], anchor="end")
    x, bx, by, bw = 40, 40, 56, W - 80
    n = len(top)
    for i, (name, v) in enumerate(top):
        w = bw * v / total
        op = 1 - i * (0.75 / max(1, n - 1))
        svg.add(
            f'<rect class="bar" style="animation-delay:{i * 0.08:.2f}s" x="{x:.1f}" y="{by}" width="{max(w - 2, 1):.1f}" '
            f'height="12" rx="2" fill="{t["accent"] if name != "other" else t["muted"]}" opacity="{op:.2f}"/>'
        )
        x += w
    svg.css.append(
        ".bar{transform-box:fill-box;transform-origin:left;animation:gx 1.2s cubic-bezier(.2,.8,.2,1) both}"
        "@keyframes gx{from{transform:scaleX(0)}}"
    )
    lx = 40
    for i, (name, v) in enumerate(top):
        op = 1 - i * (0.75 / max(1, n - 1))
        label = f"{name.lower()} {v / total * 100:.0f}%"
        svg.add(
            f'<rect x="{lx}" y="{by + 33}" width="9" height="9" rx="2" fill="{t["accent"] if name != "other" else t["muted"]}" opacity="{op:.2f}"/>'
        )
        svg.text(lx + 15, by + 42, label, "mono", 12, t["soft"])
        lx += text_width(label, "mono", 12) + 38
    return svg


# ---------------------------------------------------------------- section headings

SECTIONS = [
    ("selected-work", "six projects, with the result each is proudest of"),
    ("play", "runs in your browser, nothing to install"),
    ("explore-the-research", "from my MSc dissertation"),
    ("more", "everything else, by area"),
]


def section(slug: str, note: str, theme: str) -> Svg:
    t = THEMES[theme]
    W, H = 1000, 64
    svg = Svg(W, H, f"~/{slug}: {note}")
    y = 40
    svg.text(0, y, "~/", "mono-medium", 22, t["accent"])
    x = text_width("~/", "mono-medium", 22) + 2
    svg.text(x, y, slug, "mono-medium", 22, t["text"])
    x += text_width(slug, "mono-medium", 22) + 6
    svg.add(f'<rect class="cur" x="{x:.0f}" y="{y - 17}" width="11" height="21" fill="{t["accent"]}"/>')
    x += 30
    nw = text_width(note, "mono", 12)
    svg.add(f'<line x1="{x:.0f}" y1="{y - 7}" x2="{W - nw - 18:.0f}" y2="{y - 7}" stroke="{t["line"]}" stroke-dasharray="2 5"/>')
    svg.text(W, y - 3, note, "mono", 12, t["muted"], anchor="end")
    svg.css.append(".cur{animation:blink 1.1s steps(1) infinite}@keyframes blink{50%{opacity:0}}")
    return svg


# ---------------------------------------------------------------- links and play tiles


def link_pill(label: str, theme: str, primary: bool) -> Svg:
    t = THEMES[theme]
    tw = text_width(label + "  ↗", "mono-medium", 14)
    W, H = int(tw + 44), 42
    svg = Svg(W, H, label)
    svg.add(
        f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" '
        f'fill="{t["accent"] if primary else t["bg"]}" stroke="{t["accent"] if primary else t["line"]}"/>'
    )
    svg.text(W / 2, 26.5, label + "  ↗", "mono-medium", 14, t["on_accent"] if primary else t["text"], anchor="middle")
    return svg


def play_tile(p: dict, theme: str) -> Svg:
    t = THEMES[theme]
    W, H = 240, 132
    svg = Svg(W, H, f"{p['title']}: {p['what']}. Opens the live demo.")
    frame(svg, t, 12)
    svg.text(18, 30, p["stack"], "mono", 10.5, t["muted"])
    svg.text(18, 62, p["title"], "serif", 24, t["text"])
    svg.text(18, 86, p["what"], "sans", 12.5, t["soft"])
    svg.add(f'<circle cx="26" cy="110" r="8" fill="{t["accent"]}"/>')
    svg.add(f'<path d="M23.5 106 L30 110 L23.5 114 Z" fill="{t["on_accent"]}"/>')
    svg.text(42, 114, "open", "mono", 11, t["accent"])
    return svg


def main() -> None:
    data = json.loads((ROOT / "data" / "profile.json").read_text())
    stats = json.loads((ROOT / "data" / "stats.json").read_text())
    now = datetime.now(timezone.utc)
    for theme in THEMES:
        save("header", theme, header(data, stats, theme, now))
        save("awards", theme, awards(data, theme))
        save("research", theme, research(data["research"], theme))
        save("languages", theme, languages(stats, theme))
        for i, link in enumerate(data["links"]):
            save(f"link-{link['id']}", theme, link_pill(link["label"], theme, i == 0))
        for p in data["play"]:
            save(f"play-{p['id']}", theme, play_tile(p, theme))
        for slug, note in SECTIONS:
            save(f"h-{slug}", theme, section(slug, note, theme))
        for p in data["projects"]:
            save(f"card-{p['repo'].lower()}", theme, card(p, theme))
    print(f"built {len(list(ASSETS.glob('*.svg')))} images")


if __name__ == "__main__":
    main()
