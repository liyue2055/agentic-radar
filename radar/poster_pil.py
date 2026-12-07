#!/usr/bin/env python3
"""PIL fallback renderer for digest posters.

Mirrors poster.py's render_html layout (cream infographic, 1536x1024 at 2x)
without needing Chromium — used when the headless-browser screenshot path
is unavailable (e.g. VM memory too low for Chromium to start).

Usage: poster_pil.py <extract.json> <day> <out.png>
"""
import json
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFont

S = 2  # scale
W, H = 1536 * S, 1024 * S
BG = "#faf8f1"
INK = "#191919"
ACCENTS = [
    ("#0d7a79", "#d8edeb"),  # teal
    ("#1c5fd6", "#dde8fa"),  # blue
    ("#dd6f0e", "#fbe8d3"),  # orange
]
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
FONTB = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
FONTX = "/usr/share/fonts/truetype/noto/NotoSans-ExtraBold.ttf"


def f(path, size):
    return ImageFont.truetype(path, size * S)


def wrap(draw, text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def main():
    d = json.load(open(sys.argv[1]))
    day, out = sys.argv[2], sys.argv[3]
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    px = 48 * S

    # Header
    y = 34 * S
    brand = f(FONTX, 54)
    dr.text((px, y), "AGENTIC RADAR", font=brand, fill=INK)
    x = px + dr.textlength("AGENTIC RADAR", font=brand)
    dr.text((x + 14 * S, y + 14 * S), "|", font=f(FONT, 30), fill="#9a9a9a")
    x += 44 * S
    dr.text((x, y + 8 * S), d["date"], font=f(FONTX, 29), fill="#1c5fd6")
    x += dr.textlength(d["date"], font=f(FONTX, 29)) + 30 * S
    dr.text((x, y + 16 * S), d["tagline"], font=f(FONTB, 25), fill=INK)

    # Themes row
    y = 118 * S
    tw = (W - 2 * px - 2 * 40 * S) // 3
    for i, t in enumerate(d["themes"][:3]):
        main, soft = ACCENTS[i % 3]
        tx = px + i * (tw + 40 * S)
        dr.rounded_rectangle([tx, y, tx + tw, y + 104 * S], 14 * S, fill=soft)
        dr.text((tx + 22 * S, y + 14 * S), t["title"], font=f(FONTX, 25), fill=INK)
        items = " • ".join(t["items"][:4])
        lines = wrap(dr, items, f(FONT, 20), tw - 44 * S)
        for j, ln in enumerate(lines[:2]):
            dr.text((tx + 22 * S, y + (48 + j * 26) * S), ln, font=f(FONT, 20), fill="#3c3c3c")

    # Pill
    y = 246 * S
    pill = "AGENTS THAT DO WORK"
    pf = f(FONTX, 25)
    pw = dr.textlength(pill, font=pf) + 90 * S
    dr.rounded_rectangle([(W - pw) // 2, y, (W + pw) // 2, y + 56 * S], 28 * S, fill="#0a2540")
    dr.text(((W - dr.textlength(pill, font=pf)) // 2, y + 12 * S), pill, font=pf, fill="#ffffff")

    # Constraints
    y = 322 * S
    dr.rounded_rectangle([px, y, W - px, y + 46 * S], 10 * S, fill="#dfe4ef")
    cons = "Constraints:  " + "  •  ".join(d["constraints"][:3])
    cf = f(FONTB, 21)
    dr.text(((W - dr.textlength(cons, font=cf)) // 2, y + 10 * S), cons, font=cf, fill=INK)

    # Story cards: 2x2 grid
    y = 388 * S
    cw = (W - 2 * px - 18 * S) // 2
    ch = 256 * S
    for i, s in enumerate(d["stories"][:4]):
        main, soft = ACCENTS[i % 3]
        cx = px + (i % 2) * (cw + 18 * S)
        cy = y + (i // 2) * (ch + 18 * S)
        dr.rounded_rectangle([cx, cy, cx + cw, cy + ch], 14 * S, fill="#ffffff", outline=soft, width=2 * S)
        # monogram
        dr.rounded_rectangle([cx + 18 * S, cy + 16 * S, cx + 64 * S, cy + 62 * S], 11 * S, fill=soft)
        ini = (s.get("org") or "?")[:2].upper()
        mf = f(FONTX, 21)
        dr.text((cx + 41 * S - dr.textlength(ini, font=mf) // 2, cy + 26 * S), ini, font=mf, fill=main)
        dr.text((cx + 76 * S, cy + 20 * S), s["org"], font=f(FONTX, 19), fill="#141414")
        dr.text((cx + 76 * S, cy + 44 * S), "/ " + s["category"], font=f(FONTB, 17), fill=main)
        ly = cy + 78 * S
        for line in s["lines"][:2]:
            for ln in wrap(dr, line, f(FONT, 18), cw - 36 * S):
                dr.text((cx + 18 * S, ly), ln, font=f(FONT, 18), fill="#2e2e2e")
                ly += 27 * S
            ly += 6 * S
        for ln in wrap(dr, s["takeaway"], f(FONTX, 18), cw - 36 * S):
            dr.text((cx + 18 * S, ly), ln, font=f(FONTX, 18), fill=main)
            ly += 27 * S

    # Footer
    dr.text((px, H - 40 * S), f"Source: Agentic Radar • {day} digest", font=f(FONT, 16), fill="#777777")
    r = "Summary of the page's reporting"
    dr.text((W - px - dr.textlength(r, font=f(FONT, 16)), H - 40 * S), r, font=f(FONT, 16), fill="#777777")

    img.save(out)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
