# -*- coding: utf-8 -*-
"""Crea l'icona del programma: uccellino bianco su tavoletta azzurra pastello.
Legge la sagoma da uccellino.png (maschera: bianco = uccellino, nero = sfondo), la capovolge verso destra
e crea RidimensionaImmagini.ico (16-256 px) e icona.png (256 px).
Si usa solo se si vuole cambiare il disegno."""
import os
from PIL import Image, ImageDraw, ImageOps

here = os.path.dirname(os.path.abspath(__file__))
S = 1024                    # disegno in grande, poi ridotto
TILE = (159, 187, 232, 255)  # #9FBBE8, azzurro pastello
QUOTA = 0.76                # larghezza dell'uccellino rispetto alla tavoletta
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def draw_icon():
    tile = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.23), fill=TILE)
    mask = Image.open(os.path.join(here, "uccellino.png")).convert("L")
    mask = ImageOps.mirror(mask)                       # rivolto a destra
    w = int(S * QUOTA)
    h = round(mask.height * w / mask.width)
    mask = mask.resize((w, h), Image.LANCZOS)
    white = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    white.putalpha(mask)                               # l'occhio resta un buco: si vede il giallo
    tile.alpha_composite(white, ((S - w) // 2, (S - h) // 2))
    return tile


if __name__ == "__main__":
    big = draw_icon()
    imgs = [big.resize((s, s), Image.LANCZOS) for s in SIZES]
    imgs[-1].save(os.path.join(here, "icona.png"))
    imgs[-1].save(os.path.join(here, "RidimensionaImmagini.ico"), sizes=[(s, s) for s in SIZES],
                  append_images=imgs[:-1])
    print("Icona creata.")
