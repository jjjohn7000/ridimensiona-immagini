# -*- coding: utf-8 -*-
"""Disegna l'icona del programma (uccellino bianco su tavoletta gialla) e crea
RidimensionaImmagini.ico (16-256 px) e icona.png (256 px). Si usa solo se si vuole cambiare il disegno."""
import os
from PIL import Image, ImageDraw

here = os.path.dirname(os.path.abspath(__file__))
S = 1024                    # disegno in grande, poi ridotto
K = S / 140.0
TILE, ACCENT, EYE, WHITE = "#F3CB6F", "#D9A441", "#B98524", "#FFFFFF"


def bez(p0, p1, p2, n=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in [i / n for i in range(n + 1)]]


def draw_icon():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=int(32 * K), fill=TILE)
    ox, oy, sc = 15 - 3.5, 12 - 2, 1.08     # uccellino un po' più grande, centrato nella tavoletta

    def P(x, y):
        return ((x * sc + ox) * K, (y * sc + oy) * K)

    def circle(cx, cy, r, fill):
        x, y = P(cx, cy)
        d.ellipse((x - r * sc * K, y - r * sc * K, x + r * sc * K, y + r * sc * K), fill=fill)

    circle(58, 68, 30, WHITE)
    circle(42, 48, 19, WHITE)
    d.polygon([P(24, 46), P(11, 51), P(24, 55)], fill=ACCENT)                 # becco
    d.polygon([P(80, 76), P(106, 92), P(99, 99), P(76, 86)], fill=WHITE)      # coda
    wing = bez((52, 66), (72, 58), (80, 74)) + bez((80, 74), (66, 86), (50, 78))
    d.polygon([P(x, y) for x, y in wing], fill=ACCENT)                        # ala
    circle(37, 44, 2.8, EYE)                                                   # occhio
    for (x0, y0, x1, y1) in ((50, 96, 48, 108), (62, 97, 61, 108)):           # zampe
        d.line([P(x0, y0), P(x1, y1)], fill=ACCENT, width=int(3.5 * sc * K))
        for x, y in (P(x0, y0), P(x1, y1)):
            d.ellipse((x - 1.75 * sc * K, y - 1.75 * sc * K, x + 1.75 * sc * K, y + 1.75 * sc * K), fill=ACCENT)
    return im


if __name__ == "__main__":
    big = draw_icon()
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    imgs = [big.resize((s, s), Image.LANCZOS) for s in sizes]
    imgs[-1].save(os.path.join(here, "icona.png"))
    imgs[-1].save(os.path.join(here, "RidimensionaImmagini.ico"), sizes=[(s, s) for s in sizes],
                  append_images=imgs[:-1])
    print("Icona creata")
