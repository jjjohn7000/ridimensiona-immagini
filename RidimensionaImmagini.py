# -*- coding: utf-8 -*-
"""
Ridimensiona Immagini - ridimensionamento in serie di immagini.
Autore: Giovanni Orlando - https://github.com/jjjohn7000/ridimensiona-immagini

Richiede: Python 3.9+ e Pillow.
Opzionali: pillow-heif (foto HEIC/HEIF degli iPhone), tkinterdnd2 (trascinamento dei file).
"""
import hashlib
import io
import json
import math
import os
import queue
import random
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter import font as tkfont

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageTk, features

APP_NAME = "Ridimensiona Immagini"
APP_VERSION = "0.24 beta"
AUTHOR_NAME = "Giovanni Orlando"

# Come è stato creato il programma: compilato con Nuitka, impacchettato con PyInstaller, oppure script Python
IS_NUITKA = "__compiled__" in globals()
IS_PACKAGED = IS_NUITKA or bool(getattr(sys, "frozen", False))
SKIP_STARTUP_CHECK = False  # vero durante la misura del tempo di apertura


def program_path():
    """Percorso dell'exe (o dello script) avviato dall'utente: è il file che l'aggiornamento sostituisce."""
    if IS_NUITKA:
        orig = getattr(globals()["__compiled__"], "original_argv0", None)
        return os.path.abspath(orig or sys.argv[0])
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return os.path.abspath(sys.argv[0])


def resource_path(name):
    """Percorso di un file di risorse (icona) accanto al programma, anche nella versione impacchettata."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


# --------------------------------------------------------------------------- schermata di avvio

SPLASH_KEY = (215, 219, 226)   # colore reso trasparente dagli angoli arrotondati (Windows)
EARLY_ROOT = None              # finestra principale creata subito, insieme alla schermata di avvio
_SPLASH = None


def set_dpi_aware():
    if sys.platform == "win32":
        try:  # testo nitido sugli schermi ad alta risoluzione
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def splash_font(bold, size):
    """Carattere della schermata di avvio: Segoe UI su Windows, un altro carattere pulito altrove."""
    names = (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make_splash_image(scale=1.0):
    """Disegna la schermata di avvio: riquadro bianco, icona a sinistra, nome, versione e 'Caricamento in corso...'."""
    k = 3  # si disegna in grande e poi si riduce, per avere bordi lisci
    w, h = int(580 * scale), int(262 * scale)
    big = Image.new("RGBA", (w * k, h * k), SPLASH_KEY + (255,))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=int(24 * scale * k), fill=(255, 255, 255, 255),
                        outline=(214, 218, 224, 255), width=max(1, int(2 * scale * k)))
    try:
        ic = Image.open(resource_path("icona.png")).convert("RGBA")
        side = int(148 * scale * k)
        big.alpha_composite(ic.resize((side, side), Image.LANCZOS), (int(36 * scale * k), int(57 * scale * k)))
    except Exception:
        pass

    def text(x, y, t, bold, size, col):
        d.text((int(x * scale * k), int(y * scale * k)), t, font=splash_font(bold, int(size * scale * k)), fill=col)

    text(208, 66, APP_NAME, True, 26, (30, 38, 50, 255))
    text(208, 118, "Versione " + APP_VERSION, False, 18, (85, 92, 104, 255))
    text(208, 156, "Caricamento in corso\u2026", False, 15, (160, 166, 176, 255))
    return big.resize((w, h), Image.LANCZOS).convert("RGB")

# --- finestra Informazioni: tavola pastello con il passero a pezzi (cartelle "info" e "font")
INFO_AUTHOR = "ORLANDO Giovanni"
INFO_W, INFO_H = 705, 507                       # dimensioni a 96 dpi; le immagini di partenza sono a grandezza doppia
INFO_INK, INFO_PAPER = (0x5b, 0x4b, 0x63), (0xfb, 0xf1, 0xea)
INFO_CLICKS, INFO_CLICK_SECS = 5, 3.0           # clic sul passero, da dare entro questo tempo
INFO_PARTS = ("ala_lontana", "zampe", "corpo", "ala")      # ordine di disegno
INFO_S_REST, INFO_S_FLY = 0.68, 0.29            # scala del disegno: nella tavola e in volo
INFO_PIVOT = (110.0, 110.0)                     # centro di rotazione e di posizione del disegno
INFO_FEET = (100.0, 203.0)                      # punto dei piedi
INFO_REST_CENTER = (544.8, 178.8)               # centro del passero nella tavola (unità della finestra a 96 dpi)
INFO_WAKE_TO = (470.0, 205.0)                   # dove arriva il centro al risveglio
INFO_WAKE_SECS, INFO_BACK_SECS = 2.0, 1.87
INFO_VERSION_BOX = (70, 168, 420, 216)          # nello sfondo: dove c'è scritta la versione (a grandezza doppia)
INFO_LINKS_2X = (((80, 553, 466, 590), "https://github.com/jjjohn7000/ridimensiona-immagini"),
                 ((80, 601, 598, 638), "https://github.com/jjjohn7000/ridimensiona-immagini/issues/new"))
INFO_BUTTONS_2X = {"update": (764, 888, 1164, 964), "ok": (1188, 888, 1336, 964)}
# scritte sulle quali si posa il passero: (x sinistra, x destra, bordo superiore delle lettere), a grandezza doppia
INFO_PERCHES_2X = ((86, 746, 87), (81, 373, 180), (83, 664, 298), (83, 705, 417), (81, 387, 500),
                   (80, 465, 553), (80, 597, 601), (81, 713, 693))


def info_rgb_hex(c):
    return "#%02x%02x%02x" % c


def info_scale(widget):
    """Scala della finestra Informazioni rispetto a 96 dpi (100%, 125%, 150%...), a passi di un quarto."""
    try:
        return max(1.0, round(widget.winfo_fpixels("1i") / 96.0 * 4) / 4)
    except Exception:
        return 1.0


def info_font(name, px):
    return ImageFont.truetype(resource_path("font/%s.ttf" % name), max(1, int(round(px))))


def info_smooth(q):
    """s(q) = 3q^2 - 2q^3, con q fra 0 e 1."""
    q = 0.0 if q < 0 else 1.0 if q > 1 else q
    return q * q * (3 - 2 * q)


# trasformazioni affini (a, b, c, d, e, f): x' = a x + b y + c,  y' = d x + e y + f
def aff_mul(m, n):
    """Prima n, poi m."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * D, a * B + b * E, a * C + b * F + c, d * A + e * D, d * B + e * E, d * C + e * F + f)


def aff_inv(m):
    a, b, c, d, e, f = m
    det = a * e - b * d
    ia, ib, id_, ie = e / det, -b / det, -d / det, a / det
    return (ia, ib, -(ia * c + ib * f), id_, ie, -(id_ * c + ie * f))


def aff_rot(deg, cx, cy):
    """Rotazione di deg gradi attorno a (cx, cy); positiva in senso orario sullo schermo (y verso il basso)."""
    r = math.radians(deg)
    co, si = math.cos(r), math.sin(r)
    return (co, -si, cx - co * cx + si * cy, si, co, cy - si * cx - co * cy)


def aff_points(src, dst):
    """L'affine che porta i tre punti src nei tre punti dst."""
    (x0, y0), (x1, y1), (x2, y2) = src
    det = x0 * (y1 - y2) - y0 * (x1 - x2) + (x1 * y2 - x2 * y1)

    def solve(v0, v1, v2):
        a = (v0 * (y1 - y2) - y0 * (v1 - v2) + (v1 * y2 - v2 * y1)) / det
        b = (x0 * (v1 - v2) - v0 * (x1 - x2) + (x1 * v2 - x2 * v1)) / det
        c = (x0 * (y1 * v2 - y2 * v1) - y0 * (x1 * v2 - x2 * v1) + v0 * (x1 * y2 - x2 * y1)) / det
        return a, b, c
    a, b, c = solve(dst[0][0], dst[1][0], dst[2][0])
    d, e, f = solve(dst[0][1], dst[1][1], dst[2][1])
    return (a, b, c, d, e, f)


def aff_apply(m, x, y):
    return m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]


WING_CLOSED = ((64, 84), (214, 163), (108, 146))
WING_OPEN = ((66, 90), (214, 2), (182, 112))


def info_wing_matrix(o, angle):
    """Ala (o = apertura da 0 a 1, angle = battito in gradi): da chiusa ad aperta, poi ruotata attorno alla spalla."""
    pts = [(c[0] + (a[0] - c[0]) * o, c[1] + (a[1] - c[1]) * o) for c, a in zip(WING_CLOSED, WING_OPEN)]
    return aff_mul(aff_rot(angle, 74.0, 92.0), aff_points(WING_CLOSED, pts))


def info_put_text(img, xy, t, name, px, fill, anchor="ls"):
    """Scrive il testo in grande e lo riduce: le lettere restano ben spaziate anche a dimensioni piccole.
    Restituisce il rettangolo delle lettere (in pixel dell'immagine)."""
    k = 4
    ft = info_font(name, px * k)
    l, t0, r, b = ft.getbbox(t, anchor=anchor)
    pad = 4
    w, h = int((r - l) / k) + 2 * pad + 2, int((b - t0) / k) + 2 * pad + 2
    ox = int(math.floor(xy[0] + l / k)) - pad
    oy = int(math.floor(xy[1] + t0 / k)) - pad
    mask = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(mask).text(((xy[0] - ox) * k, (xy[1] - oy) * k), t, font=ft, fill=255, anchor=anchor)
    mask = mask.resize((w, h), Image.LANCZOS)
    img.paste(Image.new("RGB", (w, h), fill), (ox, oy), mask)
    return (xy[0] + l / k, xy[1] + t0 / k, xy[0] + r / k, xy[1] + b / k)


class InfoBird:
    """Il passero della tavola, a pezzi: li compone a ogni fotogramma con Pillow (trasformazioni affini, ricampionamento
    di qualità) e restituisce un'immagine con la trasparenza. Due serie di pezzi: linee 'tavola' e linee più spesse 'volo'."""

    K = 2                                        # il disegno si compone al doppio e poi si riduce: bordi lisci
    PAD = 5

    def __init__(self, s):
        self.s = s
        self.src = {}
        self.ext = {}
        for var in ("tavola", "volo"):
            for part in INFO_PARTS:
                im = Image.open(resource_path("info/parti/%s_%s.png" % (part, var))).convert("RGBA")
                self.src[(var, part)] = im.convert("RGBa")
                bb = im.getchannel("A").getbbox()     # rettangolo occupato dal pezzo, in unità del disegno
                self.ext[(var, part)] = (bb[0] / 3.0 - 11, bb[1] / 3.0 - 11, bb[2] / 3.0 - 9, bb[3] / 3.0 - 9)
        self.cache = {}
        self.last_alpha = None
        self.last_origin = (0, 0)

    def level(self, px_per_unit):
        """Risoluzione dei pezzi ridotti da usare: la più piccola che non costringe a ingrandire."""
        i = 0
        while 3.0 * (0.8 ** (i + 1)) >= px_per_unit and i < 14:
            i += 1
        return i

    def piece(self, var, part, lvl):
        key = (var, part, lvl)
        if key not in self.cache:
            src = self.src[(var, part)]
            f = 0.8 ** lvl
            self.cache[key] = src if lvl == 0 else src.resize((max(1, int(round(src.width * f))), max(1, int(round(src.height * f)))), Image.LANCZOS)
        return self.cache[key], 3.0 * (0.8 ** lvl)

    def render(self, pose):
        """pose: ax, ay (dove sta il perno sullo schermo), pivot, S, rot, fx, squash, o, flap, retr, blink, w.
        Restituisce (immagine RGBA, (x, y) dell'angolo in alto a sinistra sullo schermo)."""
        s = self.s
        K = pose.get("K", self.K)                # in movimento si compone a risoluzione più bassa: più fluido
        sc = pose["S"] * s
        px, py = pose.get("pivot", INFO_PIVOT)
        sq = pose.get("squash", 1.0)
        fx = pose.get("fx", 1.0)
        # dal disegno allo schermo (in pixel finali, senza lo spostamento): schiaccia, ruota attorno al perno, gira, scala
        squash = (1, 0, 0, 0, sq, INFO_FEET[1] * (1 - sq))
        base = aff_mul(aff_rot(pose.get("rot", 0.0), px, py), squash)
        g = aff_mul((fx * sc, 0, 0, 0, sc, 0), aff_mul((1, 0, -px, 0, 1, -py), base))
        corners = [aff_apply(g, x, y) for x, y in ((-14, -14), (276, -14), (276, 206), (-14, 206))]
        ox = int(math.floor(min(c[0] for c in corners) + pose["ax"])) - self.PAD
        oy = int(math.floor(min(c[1] for c in corners) + pose["ay"])) - self.PAD
        ex = int(math.ceil(max(c[0] for c in corners) + pose["ax"])) + self.PAD
        ey = int(math.ceil(max(c[1] for c in corners) + pose["ay"])) + self.PAD
        w, h = ex - ox, ey - oy
        wk, hk = int(math.ceil(w * K)), int(math.ceil(h * K))
        kx, ky = wk / float(w), hk / float(h)
        # dal disegno ai pixel del foglio di lavoro (grandezza K)
        local = aff_mul((kx, 0, -ox * kx, 0, ky, -oy * ky), aff_mul((1, 0, pose["ax"], 0, 1, pose["ay"]), g))
        o, retr = pose.get("o", 0.0), pose.get("retr", 0.0)
        flap = pose.get("flap", 0.0)
        mats = {"corpo": (1, 0, 0, 0, 1, 0)}
        mats["ala"] = info_wing_matrix(o, flap * o)
        mats["ala_lontana"] = aff_mul((1, 0, -14, 0, 1, -7), info_wing_matrix(o, (flap * 0.8 + 10) * o))
        mats["zampe"] = aff_mul(aff_rot(-62 * retr, 102.0, 166.0), (1, 0, 0, 0, 1 - 0.55 * retr, 166 * 0.55 * retr))
        wt = pose.get("w", 0.0)
        variants = [("tavola", 1.0)] if wt < 0.02 else [("volo", 1.0)] if wt > 0.98 else [("tavola", 1.0), ("volo", wt)]
        sheet = None
        for var, weight in variants:
            layer = Image.new("RGBA", (wk, hk), (0, 0, 0, 0))
            for part in INFO_PARTS:
                if part == "ala_lontana" and o <= 0.001:
                    continue
                piece, lv = self.piece(var, part, self.level(sc * max(kx, ky)))
                m = aff_mul(local, mats[part])
                ux0, uy0, ux1, uy1 = self.ext[(var, part)]
                pts = [aff_apply(m, x, y) for x, y in ((ux0, uy0), (ux1, uy0), (ux1, uy1), (ux0, uy1))]
                bx0, by0 = max(0, int(math.floor(min(p_[0] for p_ in pts))) - 1), max(0, int(math.floor(min(p_[1] for p_ in pts))) - 1)
                bx1, by1 = min(wk, int(math.ceil(max(p_[0] for p_ in pts))) + 1), min(hk, int(math.ceil(max(p_[1] for p_ in pts))) + 1)
                if bx1 <= bx0 or by1 <= by0:
                    continue
                src_m = aff_mul((lv, 0, 10 * lv, 0, lv, 10 * lv), aff_inv(m))
                data = aff_mul(src_m, (1, 0, bx0, 0, 1, by0))          # pixel della zona -> pixel del foglio -> pezzo
                tr = piece.transform((bx1 - bx0, by1 - by0), Image.AFFINE, data, Image.BILINEAR).convert("RGBA")
                if part == "ala_lontana" and o < 0.625:      # l'ala lontana compare con l'apertura
                    tr.putalpha(tr.getchannel("A").point(lambda v, q=min(1.0, 1.6 * o): int(v * q)))
                layer.alpha_composite(tr, (bx0, by0))
                if part == "corpo" and pose.get("blink", 0) > 0:   # battito di ciglia: palpebra color calotta, arco scuro sotto
                    lid = Image.new("RGBA", (wk, hk), (0, 0, 0, 0))
                    ld = ImageDraw.Draw(lid)
                    ring = [aff_apply(local, 35 + 8 * math.cos(t / 20 * math.pi), 21 + 8 * math.sin(t / 20 * math.pi))
                            for t in range(40)]
                    ld.polygon(ring, fill=(0xd9, 0xc2, 0xe2, 255))
                    arc = [aff_apply(local, 35 + 8 * math.cos(math.radians(t)), 21 + 8 * math.sin(math.radians(t)))
                           for t in range(15, 166, 5)]
                    ld.line(arc, fill=INFO_INK + (255,), width=max(1, int(round(1.6 * sc * K))), joint="curve")
                    body_a = Image.new("L", (wk, hk), 0)
                    body_a.paste(tr.getchannel("A"), (bx0, by0))
                    lid.putalpha(ImageChops.multiply(lid.getchannel("A"), body_a))
                    layer.alpha_composite(lid)
            if weight < 1.0:
                layer.putalpha(layer.getchannel("A").point(lambda v, q=weight: int(v * q)))
            if sheet is None:
                sheet = layer
            else:
                sheet.alpha_composite(layer)
        out = sheet.convert("RGBa").resize((w, h), Image.LANCZOS).convert("RGBA")
        self.last_alpha, self.last_origin = out.getchannel("A"), (ox, oy)
        return out, (ox, oy)

    def hit(self, x, y, margin=4):
        """True se il punto (x, y) cade sul passero disegnato per ultimo (con un po' di margine)."""
        if self.last_alpha is None:
            return False
        m = self.last_alpha.filter(ImageFilter.MaxFilter(2 * margin + 1))
        lx, ly = int(x - self.last_origin[0]), int(y - self.last_origin[1])
        return 0 <= lx < m.width and 0 <= ly < m.height and m.getpixel((lx, ly)) > 40


def build_info_art(s=1.0):
    """Prepara le immagini della finestra Informazioni alla scala s: sfondo con scritte e pulsanti (con la versione
    del programma), linee di richiamo, aree dei clic e posatoi."""
    f = s / 2.0                                   # dalle coordinate a grandezza doppia a quelle finali
    W, H = int(round(INFO_W * s)), int(round(INFO_H * s))
    bg2 = Image.open(resource_path("info/sfondo.png")).convert("RGB")
    bg2.paste(Image.open(resource_path("info/carta_versione.png")).convert("RGB"), INFO_VERSION_BOX[:2])
    base = bg2.resize((W, H), Image.LANCZOS)
    ver = "versione %s" % APP_VERSION
    l, t0, r, b = info_font("Jost-Regular", 34 * f * 4).getbbox(ver, anchor="ls")
    vbox = info_put_text(base, (80 * f, 180 * f - t0 / 4.0), ver, "Jost-Regular", 34 * f, INFO_INK)
    perches = []
    for x0, x1, top in INFO_PERCHES_2X:
        if top == 180:
            x0, x1 = vbox[0] / f, vbox[2] / f
        perches.append((x0 * f, x1 * f, top * f + 1.0))
    links = [(tuple(v * f for v in box), url) for box, url in INFO_LINKS_2X]
    buttons = {k: tuple(int(round(v * f)) for v in box) for k, box in INFO_BUTTONS_2X.items()}
    rich = Image.open(resource_path("info/richiami.png")).convert("RGBA")
    bbox = rich.getbbox()
    pad = 4
    box2 = (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
    lead = rich.crop(box2).resize((max(1, int(round((box2[2] - box2[0]) * f))), max(1, int(round((box2[3] - box2[1]) * f)))), Image.LANCZOS)
    lead_pos = (int(round(box2[0] * f)), int(round(box2[1] * f)))
    return {"size": (W, H), "base": base, "perches": perches, "links": links, "buttons": buttons,
            "leaders": lead, "leaders_pos": lead_pos, "scale": s}


def info_blit(dst, img, x, y):
    """Sovrappone img (RGBA) a dst (RGBA) con l'angolo in (x, y), tagliando quello che esce."""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.width, x + img.width), min(dst.height, y + img.height)
    if x1 > x0 and y1 > y0:
        dst.alpha_composite(img.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))


def info_patch(art, rect, sprite, lead_alpha):
    """La parte (rect) della finestra con il passero (sprite = (immagine, (x, y))) e le linee di richiamo."""
    out = art["base"].crop(rect).convert("RGBA")
    if sprite is not None:
        info_blit(out, sprite[0], sprite[1][0] - rect[0], sprite[1][1] - rect[1])
    if lead_alpha > 0.003:
        lead = art["leaders"]
        if lead_alpha < 0.999:
            lead = lead.copy()
            lead.putalpha(lead.getchannel("A").point(lambda v, q=lead_alpha: int(v * q)))
        info_blit(out, lead, art["leaders_pos"][0] - rect[0], art["leaders_pos"][1] - rect[1])
    return out.convert("RGB")



def show_splash():
    """Mostra subito la schermata di avvio, prima di caricare il resto. Resta ferma al centro e non sta sopra alle altre finestre."""
    global EARLY_ROOT, _SPLASH
    try:
        set_dpi_aware()
        root = tk.Tk()
        root.withdraw()
        scale = min(3.0, max(1.0, root.winfo_fpixels("1i") / 96.0))
        img = make_splash_image(scale)
        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top._img = ImageTk.PhotoImage(img)
        tk.Label(top, image=top._img, bd=0, highlightthickness=0, bg="#%02x%02x%02x" % SPLASH_KEY).pack()
        if sys.platform == "win32":
            top.attributes("-transparentcolor", "#%02x%02x%02x" % SPLASH_KEY)
        x = (root.winfo_screenwidth() - img.width) // 2
        y = (root.winfo_screenheight() - img.height) // 2
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        top.update()
        EARLY_ROOT, _SPLASH = root, top
    except Exception:
        EARLY_ROOT = _SPLASH = None


def close_splash():
    global _SPLASH
    try:
        if _SPLASH is not None:
            _SPLASH.destroy()
    except Exception:
        pass
    _SPLASH = None


if __name__ == "__main__" and not (len(sys.argv) >= 2 and sys.argv[1] == "--autotest"):
    show_splash()

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except Exception:
    HAS_DND = False

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass



def is_installed():
    """Vero se il programma è stato installato con il Setup (accanto all'exe c'è il disinstallatore)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    folder = os.path.dirname(program_path())
    return any(n.lower().startswith("unins") and n.lower().endswith(".exe") for n in os.listdir(folder))


def components_dir():
    """Cartella in cui si trovano i componenti del programma (con Nuitka: quella di estrazione)."""
    return os.path.dirname(os.path.abspath(__file__))


def nuitka_cache_dir():
    """Cartella in cui le versioni create con Nuitka (0.9.8 e 0.9.9) estraevano i componenti."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
                        or os.path.join(os.path.expanduser("~"), ".cache"), "RidimensionaImmagini")


def clean_old_extractions():
    """Con Nuitka i componenti vengono estratti una volta per versione, in una cartella per versione:
    elimina quelle delle versioni precedenti, che non servono più.
    Con PyInstaller quella cartella non serve affatto: viene eliminata per intero (lasciata dalla 0.9.8 e 0.9.9)."""
    if not IS_NUITKA:
        if IS_PACKAGED and os.environ.get("LOCALAPPDATA"):
            import shutil
            shutil.rmtree(nuitka_cache_dir(), ignore_errors=True)
        return
    try:
        here = components_dir()
        parent = os.path.dirname(here)
        # Per sicurezza si lavora solo nella nostra cartella. Il confronto è sulla cartella vera e non sul nome,
        # perché Windows può indicarla con il nome breve (es. RIDIME~1).
        expected = nuitka_cache_dir()
        if not os.path.isdir(expected) or not os.path.samefile(parent, expected):
            return
        import shutil
        for name in os.listdir(parent):
            path = os.path.join(parent, name)
            if os.path.isdir(path) and not os.path.samefile(path, here):
                shutil.rmtree(path, ignore_errors=True)  # una versione ancora aperta resta: ci si riproverà
    except Exception:
        pass



# --------------------------------------------------------------------------- aggiornamenti

GITHUB_REPO = "jjjohn7000/ridimensiona-immagini"
GITHUB_URL = "https://github.com/" + GITHUB_REPO
RELEASES_URL = GITHUB_URL + "/releases"
RELEASES_API = "https://api.github.com/repos/%s/releases" % GITHUB_REPO
EXE_ASSET = "RidimensionaImmagini.exe"
SETUP_ASSET = "RidimensionaImmagini_Setup.exe"

# Novità delle versioni, dalla più recente. La sezione della versione corrente viene usata
# anche come descrizione della versione pubblicata su GitHub.
CHANGELOG = """## 0.24 beta - 23 dicembre 2026
- Nuova voce nel menu Aiuto: "Crea pacchetto di installazione...". Salva sul Desktop (o dove vuoi) uno zip con il programma, INSTALLA.bat e le istruzioni, per installarlo su un altro PC anche senza internet. Il pacchetto non contiene i tuoi dati: profili e impostazioni restano sul tuo PC.
- INSTALLA.bat copia il programma in C:\\Portable\\Ridimensiona Immagini e crea l'icona sul Desktop e nel menu Start, senza permessi di amministratore. Se il programma c'è già lo aggiorna; se è installato con il Setup, chiede se sostituirlo e lo disinstalla da solo.
- Il menu "?" ora si chiama "Aiuto".

## 0.23.1 beta - 23 dicembre 2026
- Finestra Informazioni rifatta: il passero è quello della tavola, disegnato a pezzi (corpo, ali, zampe) con gli stessi colori e le stesse linee. Con 5 clic su di lui, entro 3 secondi, si stacca dalla tavola, rimpicciolisce e apre le ali; a ogni clic ha un piccolo sussulto.
- Da animato raggiunge il punto in cui clicchi, si libra e si posa sulle scritte, con il movimento di prima ma con il battito d'ali più lento. Al primo clic su di lui si ferma in volo, così è facile dargliene 5. Con altri 5 clic torna nella tavola da qualunque punto, e le linee di richiamo ricompaiono.
- La finestra è fluida e nitida al 100%, 125% e 150%, e resta pastello anche con il tema scuro.

## 0.23 beta - 23 dicembre 2026
- Nuova finestra Informazioni: una tavola pastello con l'uccellino inciso, i caratteri Jost ed EB Garamond e la nuova riga "Freeware: software libero (GNU AGPL v3)". Resta pastello anche con il tema scuro e si adatta agli schermi al 125% e al 150%.
- L'uccellino all'apertura è fermo nel disegno: con 5 clic su di lui (entro 3 secondi) si risveglia, vola e ti raggiunge dove clicchi. Mentre lo colpisci si ferma in volo; con altri 5 clic torna nel disegno. La frase che spiegava i clic è stata tolta.

## 0.22.1 beta - 22 dicembre 2026
- Dati della foto e dati GPS ora si scelgono separatamente: "Elimina i dati della foto (data di scatto, fotocamera)" ed "Elimina i dati GPS", entrambi spuntati di base, come prima. Si può quindi tenere il GPS e togliere il resto, o il contrario.
- "Salta le immagini già a posto" è sempre selezionabile. Se non c'è nulla da modificare, il lavoro lo dice e non crea copie inutili. Un'immagine con dati da eliminare viene comunque rielaborata.
- Le impostazioni e i profili salvati prima si convertono da soli.

## 0.22 beta - 22 dicembre 2026
- Tema chiaro e scuro: menu Opzioni > Tema, con "Automatico (come Windows)", "Chiaro" e "Scuro". Il cambio è immediato, senza riavviare; con Automatico il programma segue anche il cambio di tema di Windows mentre è aperto.
- Il tema scuro colora finestra principale, elenco, anteprima della qualità, guida, informazioni e finestre di dialogo del programma, e rende scura la barra del titolo.
- I messaggi di sistema di Windows e le finestre "Apri" e "Salva con nome" restano chiari, perché le disegna Windows.

## 0.21 beta - 22 dicembre 2026
- Finestra principale più semplice: le impostazioni usate di rado sono nel menu Opzioni > "Opzioni avanzate..." (non ingrandire le piccole, rotazione, nitidezza, nome dei file, dati della foto e GPS, salto delle immagini già a posto), con il pulsante "Valori di base".
- I profili passano nel menu Profili: un clic sul nome lo applica subito.
- Una riga sopra la barra di avanzamento ricorda le opzioni avanzate cambiate.
- La finestra è più bassa; il rapporto finale si salva dal menu File.

## 0.20 beta - 22 dicembre 2026
- Finestra adattabile: sugli schermi bassi la parte centrale diventa scorrevole (barra e rotella del mouse), mentre profili, avanzamento e pulsanti restano sempre visibili. La finestra si può anche allungare o accorciare.
- Sotto "Nome dei file" compare un esempio con la prima immagine dell'elenco (per esempio IMG_4521.jpg diventa viaggio_001.jpg); diventa rosso se il nome contiene caratteri non ammessi.
- Rapporto finale: dopo il lavoro, "Salva rapporto..." crea un file di testo con le impostazioni, il peso prima e dopo di ogni immagine, le immagini saltate e gli errori.
- Nuova casella "Salta le immagini che rispettano già dimensioni, formato e peso scelti": quelle immagini non vengono copiate né rinominate e il riepilogo indica quante erano già a posto.

## 0.19 beta - 22 dicembre 2026
- Profili: in alto puoi salvare le impostazioni con un nome ("Salva come...") e richiamarle quando vuoi; le ultime impostazioni usate vengono ricordate all'avvio.
- Se nella destinazione esistono già dei file con lo stesso nome, il programma chiede una volta sola: sostituire tutti, tenere entrambi (aggiunge _1) o annullare.
- Controlli prima di iniziare: avviso se il suffisso o il nuovo nome contengono caratteri non ammessi; le immagini con un risultato di oltre 150 megapixel vengono saltate con un messaggio chiaro.
- "Apri cartella di uscita" apre la cartella comune quando i risultati sono in più destinazioni.
- Tempo rimasto stimato durante il lavoro; alla fine, se la finestra non è in primo piano, un suono e il lampeggio sulla barra delle applicazioni.
- Nome dei file: originale + suffisso, nuovo nome + numero (viaggio_001) oppure data di scatto + numero (2026-08-14_001).
- "Conserva i dati della foto" (data di scatto, fotocamera) e, a parte, la posizione GPS: di base restano tolti, come prima.
- "Correggi la rotazione delle foto" (attiva di base) e "Rendi più nitide quelle rimpicciolite" (Leggera / Media / Forte), valide anche nell'anteprima e con i limiti di peso.

## 0.18.1 beta - 17 dicembre 2026
- Durante l'elaborazione i nomi di file troppo lunghi, mostrati nella riga di stato, vengono accorciati al centro (inizio…fine) e non allargano più la finestra. Lo stesso nell'anteprima.

## 0.18 beta - 17 dicembre 2026
- Tolto l'ingrandimento con l'IA introdotto nelle versioni 0.13-0.17: il programma torna leggero (Setup e file .exe di nuovo di circa 20 e 28 MB) e con le tre sezioni di prima: Dimensioni, Peso dei file, Salvataggio.
- Restano le novità di scansione e arresto della 0.16: ricerca delle cartelle in secondo piano, pulsante Ferma, elenco bloccato durante il lavoro e salvataggio dei file senza immagini a metà.

## 0.17 beta - 17 dicembre 2026
- Il modello "Qualità" dell'IA è ora incluso nel programma: non si scarica più nulla durante l'uso e l'IA funziona anche senza internet. Il programma è più grande di circa 33 MB.

## 0.16 beta - 17 dicembre 2026
- Il programma non si blocca più con le cartelle grandi: la ricerca delle immagini avviene in secondo piano (compare "scansione in corso…") sia quando aggiungi una cartella sia quando avvii l'elaborazione o apri l'anteprima.
- Nuovo pulsante rosso "Ferma": interrompe subito l'elaborazione, anche a metà di un'immagine con l'IA. Le immagini già salvate restano e nessuna viene lasciata a metà.
- Mentre il programma lavora l'elenco è bloccato; chiudendo la finestra durante il lavoro il programma chiede se fermarlo.
- L'ingrandimento e miglioramento con l'IA ha una sezione tutta sua, con intestazione viola e sfondo lavanda, ben distinta dalle altre. Le sezioni sono ora numerate 1-4 (dimensioni, IA, peso, salvataggio).

## 0.15 beta - 17 dicembre 2026
- Nuovo cursore "Intensità dell'IA" (0-100%), nelle impostazioni e nell'anteprima: mescola il risultato dell'IA con il ridimensionamento normale, così puoi scegliere quanto far intervenire l'IA. Nell'anteprima il risultato si aggiorna subito, senza rifare il calcolo dell'IA.

## 0.14 beta - 17 dicembre 2026
- Nell'opzione "Ingrandisci / migliora con l'IA" c'è la nuova voce "1× (solo qualità)": con "Mantieni le dimensioni originali" l'immagine resta della stessa misura, ma l'IA ne toglie sgranatura e artefatti e ne migliora la nitidezza. Tempi simili al 4×.

## 0.13 beta - 17 dicembre 2026
- Nuova opzione facoltativa "Ingrandisci con l'IA", nella sezione delle dimensioni: ingrandisce immagini e screenshot piccoli o sgranati con più dettaglio di un ingrandimento normale, sul tuo computer e senza inviare nulla a internet. Livello "Veloce" (incluso nel programma) o "Qualità" (più lento, si scarica una volta sola). Con "Ridimensiona a" agisce solo sulle immagini che diventano più grandi; con "Mantieni le dimensioni originali" ingrandisce di 2 o 4 volte.
- I modelli sono quelli di Real-ESRGAN (licenza BSD 3-Clause), citati nel file modelli\\LICENZA_MODELLI.txt.

## 0.12.1 beta - 17 dicembre 2026
- Un solo elenco al posto delle due schede: puoi aggiungere singole immagini, intere cartelle o tutte e due insieme, anche trascinandole. Le cartelle compaiono come righe evidenziate con il numero di immagini; le opzioni "Includi le sottocartelle" e "Mantieni la struttura" valgono per le cartelle dell'elenco.

## 0.12 beta - 13 dicembre 2026
- Nuova schermata di avvio: appena apri il programma compare un riquadro con l'icona, il nome, la versione e la scritta "Caricamento in corso...", che sparisce quando la finestra principale è pronta. Non resta mai sopra ai messaggi di avvio, come quello dell'aggiornamento.

## 0.11.3 beta - 13 dicembre 2026
- La tavoletta dell'icona è ora verde foglia, con l'uccellino bianco: vale per il programma, il Setup, i collegamenti e la finestra.

## 0.11.2 beta - 13 dicembre 2026
- La tavoletta dell'icona è ora azzurro pastello, con l'uccellino bianco: vale per il programma, il Setup, i collegamenti e la finestra.

## 0.11.1 beta - 13 dicembre 2026
- Nuova icona: un uccellino bianco, grande e rivolto a destra, su una tavoletta gialla. La usano il programma, il Setup, i collegamenti e la finestra.
- Con ogni versione si pubblicano sia il Setup sia il file .exe singolo.

## 0.11 beta - 13 dicembre 2026
- Il programma ora si installa: si scarica un solo file, RidimensionaImmagini_Setup.exe, che lo installa nella cartella personale (senza bisogno di essere amministratore), con collegamento nel menu Start e icona sul desktop. Si apre più in fretta perché non deve più decomprimersi a ogni avvio.
- L'aggiornamento automatico funziona come prima: scarica la nuova versione, ne controlla l'integrità, si aggiorna da solo e si riapre. Chi usa ancora il file .exe singolo riceve una volta la proposta di passare all'installazione.
- Nuova icona: un uccellino bianco su una tavoletta gialla, per il programma, il collegamento e la finestra.

## 0.10.8 beta - 10 dicembre 2026
- Anteprima della qualità sui display piccoli: si apre in versione compatta (miniatura e elenco più piccoli, senza il testo di aiuto). Se a destra non c'è abbastanza spazio, la finestra principale viene spostata a sinistra e, se serve, l'anteprima si restringe, in modo che le due finestre restino affiancate. Se è molto stretta, l'elenco delle immagini si nasconde (si scorre con Precedente e Successiva).

## 0.10.7 beta - 7 dicembre 2026
- Corrette le lettere accentate rovinate anche nella frase finale delle note di ogni versione.

## 0.10.6 beta - 7 dicembre 2026
- Finestra "È disponibile una nuova versione": corretti i titoli delle novità, che mostravano al posto delle lettere accentate dei simboli strani.

## 0.10.5 beta - 7 dicembre 2026
- I campi del peso massimo (per immagine e totale) e della qualità non possono più scendere a zero: con le frecce non vanno sotto 1 e, se scrivi un valore troppo basso, viene portato al minimo consentito (5 KB, 0,1 MB, qualità 1).

## 0.10.4 beta - 7 dicembre 2026
- Anteprima della qualità: "Riporta al 100%" si attiva solo se la dimensione della cornice è diversa dal ritaglio al 100%; un semplice spostamento non lo attiva.
- Anteprima della qualità: all'apertura è attaccata alla finestra principale e ha esattamente la sua altezza; se la sposti a mano, smette di seguirla.
- Informazioni: "Controlla aggiornamenti" non chiude più la finestra, che si chiude solo con OK o con la X.

## 0.10.3 beta - 7 dicembre 2026
- Anteprima della qualità: la finestra è attaccata alla principale, alta uguale, e si sposta insieme a lei.
- Anteprima della qualità: nuova disposizione, con i riquadri "Originale" e "Dopo l'elaborazione" a tutta larghezza e molto più grandi; elenco, miniatura e controlli stanno nella fascia alta.

## 0.10.2 beta - 7 dicembre 2026
- Anteprima della qualità: si apre automaticamente a destra della finestra principale, alla stessa altezza, e la segue quando la sposti.
- Anteprima della qualità: tolta la scelta "Visualizzazione": i due riquadri mostrano sempre la stessa porzione. Il pulsante "Riporta al 100%" rimette la cornice a grandezza 1:1 e si riattiva appena la cambi.
- Anteprima della qualità: all'apertura mostra un ritaglio al 100%; se ingrandisci il rettangolo, i due riquadri mostrano tutto il suo contenuto (anche l'intera immagine).

## 0.10.1 beta - 7 dicembre 2026
- Anteprima della qualità: se la cornice di controllo è più grande dei riquadri, i due riquadri si adattano e mostrano tutta la porzione (lo zoom è indicato sotto ciascuno); con la cornice più piccola restano al 100%. Nuovo pulsante "Al 100%".
- Anteprima della qualità: se cambi i valori nella finestra principale, l'anteprima si aggiorna subito, senza bisogno di tornarci sopra.

## 0.10 beta - 7 dicembre 2026
- Nuova "Anteprima della qualità" (pulsante accanto a "Ridimensiona" e voce nel menu File): mostra l'originale e il risultato affiancati, al 100%, in una cornice che si sposta e si ridimensiona con il mouse, fino a coprire l'immagine intera.
- Il risultato mostrato è quello vero, calcolato con le impostazioni attuali (pixel, peso per immagine, peso totale, formato). Due modi di vederlo: stessa porzione ingrandita come l'originale, oppure pixel reali del risultato.
- Elenco delle immagini con peso prima e dopo e qualità usata, ordinabile. "Calcola tutte" dà i valori esatti di tutto il gruppo, "Controlla a campione" una verifica rapida su cinque immagini.

## 0.9.11 beta - 1 dicembre 2026
- Tolta la scheda "Comprimi PDF": il programma torna a occuparsi solo di immagini.
- Programma più leggero e più rapido ad aprirsi, perché non contiene più la libreria per i PDF.

## 0.9.10 beta - 25 novembre 2026
- Il programma torna a essere creato come nelle versioni fino alla 0.9.7 (PyInstaller): non lascia più componenti sul disco tra un avvio e l'altro.
- Al primo avvio viene eliminata la cartella dei componenti lasciata dalle versioni 0.9.8 e 0.9.9 (circa 170 MB in AppData\\Local\\RidimensionaImmagini).

## 0.9.9 beta - 25 novembre 2026
- Corretta l'eliminazione automatica dei componenti delle versioni precedenti, che su Windows poteva non avvenire (circa 170 MB di spazio per ogni versione).

## 0.9.8 beta - 25 novembre 2026
- Apertura molto più rapida: il programma ora è compilato con Nuitka e prepara i suoi componenti una sola volta per versione, invece che a ogni avvio. Misurato su Windows: circa 0,7 secondi dal secondo avvio in poi, contro circa 2,8 secondi a ogni avvio prima.
- File più leggero: da 46,6 a 31,3 MB.
- I componenti delle versioni precedenti vengono eliminati automaticamente.

## 0.9.7 beta - 24 novembre 2026
- Il pulsante "Scarica e installa" si chiama ora "Aggiorna ora": il programma non installa nulla, sostituisce solo il proprio file con quello nuovo.
- Dopo un aggiornamento, alla riapertura il programma conferma il passaggio alla nuova versione e propone di vederne le novità.

## 0.9.6 beta - 24 novembre 2026
- Controllo degli aggiornamenti più affidabile: se il servizio principale di GitHub non risponde (per esempio perché la rete di un ufficio ha superato il limite di 60 controlli all'ora), il programma usa una seconda strada.
- Se il controllo non riesce, il messaggio spiega il motivo preciso (nessuna connessione, limite di GitHub, antivirus o rete aziendale che bloccano, proxy, tempo scaduto) e propone di aprire la pagina delle versioni.

## 0.9.5 beta - 24 novembre 2026
- Programma molto più leggero: il file scende da circa 114 MB a circa la metà, quindi si scarica e si aggiorna più in fretta.
- Tolte dall'eseguibile parti della libreria PDF che il programma non usava (un motore di intelligenza artificiale per riconoscere tabelle); funzioni e risultati restano identici.
- Ogni nuova versione viene provata automaticamente (immagini, tutti i formati e PDF) prima di essere pubblicata.
- Nella finestra "Informazioni su", al posto dell'indirizzo email, il link per segnalare problemi o suggerimenti sulla pagina del progetto.

## 0.9.4 beta - 24 novembre 2026
- Controllo degli aggiornamenti: all'avvio il programma verifica su GitHub se esiste una versione più recente e, se c'è, ne mostra le novità e permette di installarla con un clic.
- Nel menu "?": "Novità delle versioni", "Controlla aggiornamenti" e l'opzione per attivare o disattivare il controllo all'avvio.

## 0.9.3 beta - 16 novembre 2026
- Nuova scheda "Comprimi PDF": riduce il peso dei PDF che contengono immagini (documenti d'identità, scansioni), lasciando intatti testo e grafica.
- Tipi di documento pronti (a colori, scala di grigi, bianco e nero), risoluzione e qualità regolabili, peso massimo per ogni PDF.
- Rimozione di metadati e miniature; avvisi per i PDF protetti da password o con firma digitale.

## 0.9.2 beta - 10 novembre 2026
- Finestra semplificata: dimensioni in pixel e limiti di peso sono indipendenti e si possono combinare liberamente.
- Peso massimo per ogni immagine e peso massimo totale si possono usare anche insieme.
- Opzione "Se la qualità non basta, consenti di ridurre i pixel" (qualità minima 40).
- Elaborazione circa 3 volte più veloce con i limiti di peso.
- Indicazione del peso complessivo attuale delle immagini scelte.
- La casella Qualità compare solo quando serve; sezioni con barra colorata.
- Corretto l'errore "box can't exceed original image size" con alcune foto ritagliate.

## 0.9.1 beta - 10 novembre 2026
- Peso massimo totale del gruppo di immagini.
- Schede "Ridimensiona per immagine" e "Ridimensiona per cartella", con le sottocartelle.
- Molti più formati: HEIC/HEIF degli iPhone, WebP, AVIF, TIFF, JPEG 2000, PSD e altri.

## 0.9 beta - 10 novembre 2026
- Prima versione: ridimensionamento in serie in pixel o per peso massimo di ogni file.
- Guida completa (tasto F1) e finestra "Informazioni su".
"""


def parse_version(text):
    """'0.9.4 beta' oppure 'v0.9.4-beta' -> (0, 9, 4, 0). Una beta viene prima della versione definitiva."""
    text = text or ""
    nums = [int(x) for x in re.findall(r"\d+", text)[:3]]
    nums += [0] * (3 - len(nums))
    return tuple(nums) + (0 if "beta" in text.lower() else 1,)


def config_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "RidimensionaImmagini", "impostazioni.json")


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(config_path()), exist_ok=True)
        with open(config_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# --- pacchetto di installazione per un altro PC: uno zip con il programma, INSTALLA.bat e le istruzioni
PKG_FOLDER = "Ridimensiona Immagini"
PKG_ZIP_INSTRUCTIONS = "ISTRUZIONI - LEGGIMI PRIMA.txt"

# Crea le icone "Ridimensiona Immagini" sul Desktop e nel menu Start (sta dentro la cartella del programma).
PKG_SHORTCUT_BAT = """@echo off
setlocal
title Collegamenti a Ridimensiona Immagini
set "EXE=%~dp0@EXE@"
if not exist "%EXE%" goto :manca
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){ $s=$w.CreateShortcut($d+'\\Ridimensiona Immagini.lnk'); $s.TargetPath='%EXE%'; $s.WorkingDirectory='%~dp0'; $s.Save() }" >nul 2>&1
if errorlevel 1 goto :errore
if /i "%~1"=="silent" exit /b 0
echo.
echo  Fatto: l'icona "Ridimensiona Immagini" e' sul Desktop e nel menu Start.
echo.
pause
exit /b 0
:manca
echo.
echo  [ERRORE] Non trovo @EXE@ in questa cartella.
echo.
if /i not "%~1"=="silent" pause
exit /b 1
:errore
echo.
echo  [ERRORE] Non sono riuscito a creare le icone. Avvia direttamente @EXE@.
echo.
if /i not "%~1"=="silent" pause
exit /b 1
"""

# Installazione con un doppio clic: copia il programma in C:\Portable, toglie la vecchia copia e crea le icone.
PKG_INSTALL_BAT = """@echo off
setlocal EnableExtensions
title Installa Ridimensiona Immagini
set "SRC=%~dp0Ridimensiona Immagini"
set "SETUP=%LOCALAPPDATA%\\Programs\\Ridimensiona Immagini"
echo.
echo  Ridimensiona Immagini - installazione
echo.
if not exist "%SRC%\\@EXE@" goto :manca
tasklist /FI "IMAGENAME eq @EXE@" 2>nul | find /I "@EXE@" >nul
if not errorlevel 1 goto :aperto
if exist "%SETUP%\\unins000.exe" goto :setup
goto :cartella
:setup
echo  Trovata una versione gia' installata con il Setup:
echo    %SETUP%
echo.
echo  Per non avere due copie va tolta. Le tue impostazioni e i tuoi profili restano.
echo.
choice /C SN /M "Vuoi sostituirla con questa versione"
if errorlevel 2 goto :annullato
echo.
echo  Tolgo la vecchia versione...
start "" /wait "%SETUP%\\unins000.exe" /VERYSILENT /NORESTART
set /a N=0
:attesa
if not exist "%SETUP%\\unins000.exe" goto :cartella
set /a N+=1
if %N% GEQ 40 goto :errore_setup
timeout /t 1 /nobreak >nul
goto :attesa
:cartella
set "DEST=C:\\Portable\\Ridimensiona Immagini"
call :prova_scrittura "C:\\Portable"
if errorlevel 1 set "DEST=%LOCALAPPDATA%\\Ridimensiona Immagini"
set "OLD="
set "SOST="
if not exist "%DEST%\\@EXE@" goto :copia
set "SOST=1"
if exist "%DEST%\\versione.txt" set /p OLD=<"%DEST%\\versione.txt"
rmdir /s /q "%DEST%" >nul 2>&1
if exist "%DEST%\\@EXE@" goto :errore_sostituzione
:copia
echo  Copio il programma in:
echo    %DEST%
xcopy "%SRC%" "%DEST%" /E /I /Y /Q >nul
if errorlevel 1 goto :errore_copia
call "%DEST%\\crea_collegamento.bat" silent
if errorlevel 1 goto :errore_icone
echo.
if defined OLD echo  Aggiornato dalla versione %OLD%.
if defined SOST if not defined OLD echo  Sostituita la copia che c'era gia'.
echo  Fatto: il programma e' in %DEST%
echo  L'icona "Ridimensiona Immagini" e' sul Desktop e nel menu Start.
echo  Non servono altre installazioni ne' i permessi di amministratore.
echo.
pause
exit /b 0
:manca
echo  [ERRORE] Non trovo la cartella "Ridimensiona Immagini" accanto a questo file.
echo  Estrai prima tutto lo ZIP ^(tasto destro ^> Estrai tutto^) e riavvia INSTALLA.bat
echo  dalla cartella estratta.
echo.
pause
exit /b 1
:aperto
echo  Ridimensiona Immagini e' aperto: chiudilo e fai di nuovo doppio clic su INSTALLA.bat.
echo.
pause
exit /b 1
:annullato
echo.
echo  Non ho cambiato niente.
echo.
pause
exit /b 1
:errore_setup
echo.
echo  [ERRORE] Non sono riuscito a togliere la vecchia versione. Disinstallala da
echo  Impostazioni ^> App ^> App installate, poi riavvia INSTALLA.bat.
echo.
pause
exit /b 1
:errore_sostituzione
echo.
echo  [ERRORE] Non riesco a sostituire la copia che c'e' in %DEST%.
echo  Chiudi Ridimensiona Immagini e riprova.
echo.
pause
exit /b 1
:errore_copia
echo.
echo  [ERRORE] La copia non e' riuscita: chiudi Ridimensiona Immagini e riprova.
echo  Se si ripete, copia a mano la cartella "Ridimensiona Immagini" in Documenti
echo  e avvia crea_collegamento.bat al suo interno.
echo.
pause
exit /b 1
:errore_icone
echo.
echo  Il programma e' stato copiato in %DEST%
echo  ma non sono riuscito a creare le icone: avvia direttamente @EXE@.
echo.
pause
exit /b 1
:prova_scrittura
if not exist "%~1\\" mkdir "%~1" >nul 2>&1
if not exist "%~1\\" exit /b 1
(echo prova) > "%~1\\~prova_scrittura.tmp" 2>nul
if not exist "%~1\\~prova_scrittura.tmp" exit /b 1
del "%~1\\~prova_scrittura.tmp" >nul 2>&1
exit /b 0
"""


def package_source():
    """Cosa mettere nel pacchetto: ('file', percorso dell'exe singolo), ('cartella', cartella del programma installato)
    oppure None se il programma non è stato avviato da un exe."""
    if not getattr(sys, "frozen", False):
        return None
    exe = os.path.abspath(sys.executable)
    folder = os.path.dirname(exe)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and os.path.normcase(os.path.abspath(meipass)).startswith(os.path.normcase(folder)):
        return ("cartella", folder)
    return ("file", exe)


def package_default_name():
    return "Ridimensiona Immagini %s - installazione.zip" % APP_VERSION


def package_bat(template, exe_name):
    """Testo di un .bat del pacchetto: solo ASCII, righe CRLF."""
    text = template.replace("@EXE@", exe_name).replace("\r\n", "\n").replace("\n", "\r\n")
    return text.encode("ascii")


def package_instructions(version, exe_name, with_internal, updates_on):
    when = time.strftime("%d/%m/%Y")
    lines = ["Ridimensiona Immagini %s  -  pacchetto di installazione" % version,
             "FREEWARE - software libero e gratuito, licenza GNU AGPL v3",
             "Autore: %s" % INFO_AUTHOR, GITHUB_URL,
             "=" * 55, "",
             "Questo pacchetto e' stato creato dal programma (Aiuto > Crea pacchetto di installazione)",
             "il %s. Contiene solo il programma: nessun dato personale di chi l'ha creato" % when,
             "(profili, ultime scelte, impostazioni) - quelli restano sul suo PC.", "",
             "COME INSTALLARE",
             "1. Estrai tutto il contenuto di questo ZIP (tasto destro sullo ZIP > \"Estrai tutto...\").",
             "2. Nella cartella estratta fai doppio clic su  INSTALLA.bat : copia il programma in",
             "   C:\\Portable\\Ridimensiona Immagini e crea l'icona \"Ridimensiona Immagini\" sul Desktop",
             "   e nel menu Start. Se in C:\\ non si puo' scrivere, usa la cartella dell'utente",
             "   (%LOCALAPPDATA%\\Ridimensiona Immagini).",
             "3. Non serve installare nient'altro e non servono i permessi di amministratore.", "",
             "SE IL PROGRAMMA C'E' GIA'",
             "- Se e' gia' in C:\\Portable\\Ridimensiona Immagini: INSTALLA.bat lo sostituisce con questa",
             "  versione (e' un aggiornamento). Prima chiudi il programma.",
             "- Se e' installato con il Setup (compare in \"App installate\"): INSTALLA.bat ti chiede se",
             "  sostituirlo. Rispondendo S lo disinstalla da solo e installa questa versione. Le tue",
             "  impostazioni e i tuoi profili restano.",
             "- Se l'hai copiato a mano in un'altra cartella: INSTALLA.bat non lo vede. Cancella a mano",
             "  la cartella vecchia.", "",
             "INSTALLAZIONE A MANO (se INSTALLA.bat non si puo' usare)",
             "Sposta la cartella \"Ridimensiona Immagini\" dove puoi scrivere (es. Documenti), non in",
             "\"C:\\Programmi\", e fai doppio clic su  crea_collegamento.bat  al suo interno.",
             "(Se non c'e', avvia direttamente \"%s\".)" % exe_name, ""]
    if with_internal:
        lines += ["IMPORTANTE: \"%s\" funziona solo insieme alla sottocartella \"_internal\"" % exe_name,
                  "che gli sta accanto: sposta sempre l'intera cartella.", ""]
    lines += ["SE COMPARE L'AVVISO BLU \"Windows ha protetto il PC\"",
              "E' normale per i programmi gratuiti non ancora diffusi: clicca \"Ulteriori informazioni\"",
              "e poi \"Esegui comunque\".", "",
              "AGGIORNAMENTI"]
    if updates_on:
        lines += ["All'avvio il programma controlla da solo se ci sono versioni nuove (serve internet).",
                  "Senza internet funziona lo stesso: semplicemente non si aggiorna da solo."]
    else:
        lines += ["Dal menu Aiuto > Controlla aggiornamenti (serve internet). Senza internet il programma",
                  "funziona lo stesso: semplicemente non si aggiorna da solo."]
    lines += ["Le versioni nuove sono anche qui: " + GITHUB_URL + "/releases", "",
              "PER TOGLIERE IL PROGRAMMA",
              "Cancella la cartella del programma e le due icone \"Ridimensiona Immagini\" (Desktop e",
              "menu Start). Le impostazioni stanno in %APPDATA%\\RidimensionaImmagini.", "",
              "Altre informazioni nel file LEGGIMI.txt (se presente) e nella guida del programma (tasto F1).",
              ""]
    return "\r\n".join(lines)


def package_files(source, skip=None):
    """Elenco (percorso, nome relativo) dei file del programma da mettere nel pacchetto.
    Esclusi i file temporanei e di registro, le cartelle __pycache__, i file che iniziano con ~,
    il disinstallatore e lo zip stesso (skip)."""
    kind, path = source
    if kind == "file":
        return [(path, os.path.basename(path))]
    out = []
    skip_n = os.path.normcase(os.path.abspath(skip)) if skip else None
    for base, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith("~")]
        rel = os.path.relpath(base, path)
        for fn in files:
            low = fn.lower()
            if os.path.splitext(low)[1] in (".tmp", ".log", ".part", ".bak", ".lnk", ".parte") or fn.startswith("~"):
                continue
            if rel == "." and (low.startswith("unins") or low in ("crea_collegamento.bat", "versione.txt")):
                continue
            full = os.path.join(base, fn)
            if skip_n and os.path.normcase(os.path.abspath(full)) == skip_n:
                continue
            out.append((full, fn if rel == "." else rel.replace(os.sep, "/") + "/" + fn))
    return out


def make_install_package(dest, source, updates_on=True, progress=None, stop=None):
    """Crea lo zip del pacchetto. source = ('file', exe) o ('cartella', cartella). progress(0..1); stop = threading.Event.
    Scrive prima un file .parte e poi lo rinomina, così un annullamento non lascia uno zip a metà.
    Restituisce l'elenco dei nomi messi nello zip."""
    kind, path = source
    if kind == "file":
        exe_name = os.path.basename(path)
    elif os.path.isfile(os.path.join(path, "RidimensionaImmagini.exe")):
        exe_name = "RidimensionaImmagini.exe"
    else:
        exe_name = os.path.basename(os.path.abspath(sys.executable))
    items = [(p, PKG_FOLDER + "/" + n) for p, n in package_files(source, skip=dest)]
    with_internal = kind == "cartella" and os.path.isdir(os.path.join(path, "_internal"))
    texts = [
        (package_bat(PKG_INSTALL_BAT, exe_name), "INSTALLA.bat"),
        (b"\xef\xbb\xbf" + package_instructions(APP_VERSION, exe_name, with_internal, updates_on).encode("utf-8"),
         PKG_ZIP_INSTRUCTIONS),
        (package_bat(PKG_SHORTCUT_BAT, exe_name), PKG_FOLDER + "/crea_collegamento.bat"),
        (APP_VERSION.encode("ascii", "replace") + b"\r\n", PKG_FOLDER + "/versione.txt"),
    ]
    total = sum(os.path.getsize(p) for p, _ in items) + sum(len(d) for d, _ in texts) or 1
    done = 0
    tmp = dest + ".parte"
    names = []
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for data, name in texts:
                if stop is not None and stop.is_set():
                    raise Cancelled()
                zf.writestr(name, data)
                names.append(name)
                done += len(data)
            for src, name in items:
                info = zipfile.ZipInfo.from_file(src, name)
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(src, "rb") as fin, zf.open(info, "w") as fout:
                    while True:
                        if stop is not None and stop.is_set():
                            raise Cancelled()
                        chunk = fin.read(1 << 20)
                        if not chunk:
                            break
                        fout.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(min(1.0, done / total))
                names.append(name)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    if progress:
        progress(1.0)
    return names


def _http_open(url, timeout=10, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": "RidimensionaImmagini/%s" % APP_VERSION,
                                               "Accept": accept})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_releases():
    """Versioni pubblicate su GitHub, dalla più recente."""
    with _http_open(RELEASES_API) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = []
    for rel in data:
        if rel.get("draft"):
            continue
        tag = rel.get("tag_name") or ""
        assets = {a.get("name"): a for a in rel.get("assets", [])}
        exe = assets.get(EXE_ASSET, {})
        setup = assets.get(SETUP_ASSET, {})
        out.append({
            "version": parse_version(tag),
            "label": tag.lstrip("vV").replace("-", " "),
            "notes": fix_mojibake(re.split(r"(?m)^---\s*$", rel.get("body") or "")[0].strip()),
            "url": rel.get("html_url") or RELEASES_URL,
            "date": italian_date(rel.get("published_at") or ""),
            "exe": exe.get("browser_download_url"),
            "exe_size": exe.get("size", 0),
            "sha": assets.get(EXE_ASSET + ".sha256", {}).get("browser_download_url"),
            "setup": setup.get("browser_download_url"),
            "setup_size": setup.get("size", 0),
            "setup_sha": assets.get(SETUP_ASSET + ".sha256", {}).get("browser_download_url"),
        })
    out.sort(key=lambda r: r["version"], reverse=True)
    return out


MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
        "ottobre", "novembre", "dicembre")


def italian_date(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m:
        return ""
    y, mo, d = (int(x) for x in m.groups())
    return "%d %s %d" % (d, MESI[mo - 1], y) if 1 <= mo <= 12 else ""


class NoReleases(Exception):
    """Su GitHub non è ancora pubblicata nessuna versione."""


def fetch_latest_via_web():
    """Seconda strada: legge l'ultima versione dalla normale pagina web di GitHub (senza il limite
    di 60 controlli all'ora del servizio usato di solito). Non fornisce le novità, solo numero e file."""
    with _http_open(RELEASES_URL + "/latest", accept="text/html") as r:
        final = r.geturl()  # GitHub reindirizza a .../releases/tag/<etichetta>
    m = re.search(r"/releases/tag/([^/?#]+)/?$", final)
    if not m:
        raise NoReleases()
    tag = urllib.parse.unquote(m.group(1))
    base = RELEASES_URL + "/download/" + urllib.parse.quote(tag) + "/"
    return [{
        "version": parse_version(tag),
        "label": tag.lstrip("vV").replace("-", " "),
        "notes": "",
        "url": final,
        "date": "",
        "exe": base + EXE_ASSET,
        "exe_size": 0,
        "sha": base + EXE_ASSET + ".sha256",
        "setup": base + SETUP_ASSET,
        "setup_size": 0,
        "setup_sha": base + SETUP_ASSET + ".sha256",
    }]


def fix_mojibake(text):
    """Ripara i testi con le lettere accentate rovinate (simboli strani al posto delle lettere accentate),
    anche se il guasto è stato applicato più volte."""
    def back(t):
        out = bytearray()
        for ch in t:
            try:
                out += ch.encode("cp1252")
            except UnicodeEncodeError:
                out += ch.encode("latin-1")
        return bytes(out).decode("utf-8")
    for _ in range(5):
        if not re.search("[\u00c2\u00c3\u00e2][\u0080-\u00bf\u0192\u2018-\u203a\u20ac\u0152\u0153\u0160\u0161\u017d\u017e\u0178\u02c6\u02dc\u2122]?", text):
            break
        try:
            fixed = back(text)
        except (UnicodeError, ValueError):
            break
        if fixed == text:
            break
        text = fixed
    return text


LAST_LATEST = None


def latest_release():
    """La versione più recente pubblicata, letta dall'ultimo controllo."""
    return LAST_LATEST


def newer_releases():
    """Versioni più recenti di quella in uso. Se il servizio principale di GitHub non risponde
    (limite di controlli, blocco della rete...), prova la seconda strada."""
    try:
        releases = fetch_releases()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise NoReleases()
        first_error = e
        releases = None
    except Exception as e:
        first_error = e
        releases = None
    if releases is None:
        try:
            releases = fetch_latest_via_web()
        except NoReleases:
            raise
        except Exception:
            raise first_error
    if not releases:
        raise NoReleases()
    global LAST_LATEST
    LAST_LATEST = releases[0]
    current = parse_version(APP_VERSION)
    return [r for r in releases if r["version"] > current]


def describe_net_error(e):
    """Spiega in italiano perché il collegamento a GitHub non è riuscito."""
    reason = getattr(e, "reason", None)
    text = str(reason if reason is not None else e)
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 429 or (e.code == 403 and e.headers.get("X-RateLimit-Remaining") == "0"):
            when = ""
            try:
                when = " (dalle %s)" % time.strftime("%H:%M", time.localtime(int(e.headers.get("X-RateLimit-Reset"))))
            except (TypeError, ValueError):
                pass
            return ("GitHub ha raggiunto il numero massimo di controlli consentiti da questa rete senza account "
                    "(60 all'ora per indirizzo Internet; in un ufficio l'indirizzo è condiviso da tutti). "
                    "Riprova più tardi%s." % when)
        if e.code == 407:
            return ("La rete usa un proxy che richiede l'accesso: chiedi all'amministratore di rete di consentire "
                    "il collegamento a github.com e api.github.com.")
        return "GitHub ha risposto con un errore (codice %d)." % e.code
    if isinstance(reason, ssl.SSLCertVerificationError) or isinstance(e, ssl.SSLCertVerificationError) \
            or "CERTIFICATE_VERIFY_FAILED" in text:
        return ("Il certificato di sicurezza di GitHub non è stato accettato. Succede di solito quando un antivirus "
                "o la rete aziendale controllano le connessioni sicure: prova ad aggiungere il programma alle "
                "eccezioni dell'antivirus, oppure chiedi all'amministratore di rete.")
    if isinstance(reason, ssl.SSLError) or isinstance(e, ssl.SSLError):
        return "La connessione sicura con GitHub non è riuscita (%s)." % text
    if "407" in text or "Tunnel connection failed" in text or "proxy" in text.lower():
        return ("La rete usa un proxy che non consente il collegamento a GitHub: chiedi all'amministratore di rete "
                "di consentire github.com e api.github.com.")
    if isinstance(reason, socket.gaierror) or isinstance(e, socket.gaierror):
        return "Il computer non riesce a trovare GitHub: probabilmente non è collegato a Internet."
    if isinstance(reason, (TimeoutError, socket.timeout)) or isinstance(e, (TimeoutError, socket.timeout)) \
            or "timed out" in text:
        return ("GitHub non ha risposto in tempo: la connessione potrebbe essere lenta, oppure bloccata da un "
                "firewall o da un antivirus.")
    if isinstance(reason, (ConnectionRefusedError, ConnectionResetError, ConnectionAbortedError)) \
            or isinstance(e, (ConnectionRefusedError, ConnectionResetError, ConnectionAbortedError)):
        return ("Il collegamento a GitHub è stato rifiutato o interrotto: potrebbe bloccarlo un firewall "
                "o un antivirus.")
    return "Errore di connessione: %s" % text


def download_file(url, dest, progress=lambda done, total: None):
    """Scarica url in dest, comunicando l'avanzamento. Restituisce l'impronta SHA-256."""
    h = hashlib.sha256()
    with _http_open(url, timeout=30, accept="application/octet-stream") as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            progress(done, total)
    return h.hexdigest()


def can_write(folder):
    test = os.path.join(folder, ".ri_prova_scrittura")
    try:
        with open(test, "w") as f:
            f.write("x")
        os.remove(test)
        return True
    except OSError:
        return False


def launch_replacement(new_exe, exe):
    """Dopo la chiusura del programma sostituisce l'eseguibile con quello nuovo e lo riavvia (solo Windows)."""
    bat = os.path.join(tempfile.gettempdir(), "aggiorna_ridimensiona_immagini.bat")
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "set tentativi=0",
        ":sostituisci",
        'move /y "%s" "%s" >nul 2>&1' % (new_exe, exe),
        "if not errorlevel 1 goto avvia",
        "set /a tentativi+=1",
        'if %tentativi% geq 60 (start "" explorer /select,"' + new_exe + '" & goto fine)',
        "timeout /t 1 /nobreak >nul",
        "goto sostituisci",
        ":avvia",
        'start "" "%s"' % exe,
        ":fine",
        '(goto) 2>nul & del "%~f0"',
    ]
    with open(bat, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS", "NUITKA_"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # il nuovo eseguibile parte da zero
    subprocess.Popen(["cmd", "/c", bat], env=env, close_fds=True,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def launch_setup(setup_path):
    """Avvia il Setup scaricato in modo semplificato (barra di avanzamento, nessuna domanda): chiude il
    programma, aggiorna i file e lo riapre da solo (solo Windows)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS", "NUITKA_"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([setup_path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                      "/RELAUNCH=1"], env=env, close_fds=True)


def insert_markup(txt, text):
    """Scrive in un widget Text un testo con titoli (#, ##) ed elenchi (-)."""
    for line in text.strip().splitlines():
        line = line.rstrip().replace("**", "")
        if not line:
            continue
        if line.startswith("### ") or line.startswith("## "):
            txt.insert("end", line.lstrip("#").strip() + "\n", "sub")
        elif line.startswith("# "):
            txt.insert("end", line[2:] + "\n", "h")
        elif line.startswith(("- ", "* ")):
            txt.insert("end", "•  " + line[2:] + "\n", "li")
        else:
            txt.insert("end", line + "\n")


def make_text_window(parent, title, size="720x560"):
    """Finestra con un'area di testo formattato e scorrevole; restituisce (finestra, testo, riga dei pulsanti)."""
    win = tk.Toplevel(parent)
    win.title(title)
    win.geometry(size)
    win.minsize(420, 280)
    buttons = ttk.Frame(win)
    buttons.pack(side="bottom", fill="x", padx=10, pady=10)
    frame = ttk.Frame(win)
    frame.pack(fill="both", expand=True, padx=10, pady=(10, 0))
    txt = tk.Text(frame, wrap="word", padx=14, pady=10, relief="flat", bg=P("field"), fg=P("fg"),
                  insertbackground=P("fg"), font=("Segoe UI", 10), spacing1=2, spacing3=2, cursor="arrow")
    sb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True)
    txt.tag_configure("title", font=("Segoe UI", 15, "bold"), spacing3=6)
    txt.tag_configure("h", font=("Segoe UI", 11, "bold"), spacing1=12, spacing3=4, foreground=P("info"))
    txt.tag_configure("sub", font=("Segoe UI", 10, "bold"), spacing1=10, foreground=P("info"))
    txt.tag_configure("li", lmargin1=12, lmargin2=28)
    txt.tag_configure("small", font=("Segoe UI", 9), foreground=P("muted"))
    win.bind("<Escape>", lambda e: win.destroy())
    return win, txt, buttons

LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

# --- temi: chiaro e scuro -------------------------------------------------------------------------
PALETTES = {
    "chiaro": dict(bg="#f0f0f0", fg="#1a1a1a", field="#ffffff", muted="#555555", info="#1a4f8b", adv="#534AB7",
                   err="#b3261e", ok="#1e6b34", low="#9a3412", border="#c9c9c9", list_bg="#e4eefb", list_fg="#12365f",
                   list_missing="#8a1c1c", box="#ffffff", canvas="#d6d6d6", hdr_o="#e3edf7", hdr_r="#e6f2e8",
                   sample="#fff4d6", stop_off_bg="#e3d3d1", stop_off_fg="#9a8a88", about_fg="#1f1f1f",
                   about_line="#b8b8b8", about_link="#1a5fb4", about_small="#7a7a7a",
                   pixel="#8DB3DE", peso="#86C394", salva="#E2AA78"),
    "scuro": dict(bg="#202124", fg="#e8e8e8", field="#2b2d30", muted="#a3a3a3", info="#7fb2ee", adv="#a9a2f5",
                  err="#ff8a80", ok="#6fcf8a", low="#f0a070", border="#4a4d52", list_bg="#243447", list_fg="#9cc3ee",
                  list_missing="#ff9a9a", box="#2b2d30", canvas="#3a3a3a", hdr_o="#26384a", hdr_r="#27402e",
                  sample="#4a4120", stop_off_bg="#4a3a38", stop_off_fg="#8a7a78", about_fg="#e8e8e8",
                  about_line="#555555", about_link="#7fb2ee", about_small="#8a8a8a",
                  pixel="#4d7fb3", peso="#4f9560", salva="#b8844f"),
}
THEME = {"mode": "chiaro"}


def P(key):
    """Colore della palette del tema in uso."""
    return PALETTES[THEME["mode"]][key]


def canvas_rgb():
    c = P("canvas").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def windows_uses_dark():
    """True se Windows usa il tema scuro per le applicazioni (altrove: sempre False)."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:
        return False


def set_titlebar(win, dark):
    """Barra del titolo scura su Windows 10/11 (se non riesce, resta com'è)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


_orig_toplevel_init = tk.Toplevel.__init__


def _themed_toplevel_init(self, *a, **k):
    _orig_toplevel_init(self, *a, **k)
    try:
        self.configure(bg=P("bg"))
        if THEME["mode"] == "scuro":
            self.after(20, lambda: set_titlebar(self, True))
    except Exception:
        pass


tk.Toplevel.__init__ = _themed_toplevel_init


def configure_styles(style, orig_theme):
    """Imposta gli stili ttk del tema in uso (per quello scuro serve il tema 'clam', colorabile)."""
    dark = THEME["mode"] == "scuro"
    style.theme_use("clam" if dark else orig_theme)
    if dark:
        bg, fg, field, border = P("bg"), P("fg"), P("field"), P("border")
        btn, hover, dis = "#35383c", "#41454a", "#7a7a7a"
        style.configure(".", background=bg, foreground=fg, fieldbackground=field, bordercolor=border,
                        lightcolor=bg, darkcolor=bg, troughcolor=field, focuscolor=bg, insertcolor=fg,
                        selectbackground="#3d5a80", selectforeground="#ffffff")
        style.map(".", foreground=[("disabled", dis)], background=[("disabled", bg), ("active", bg)])
        style.configure("TButton", background=btn, foreground=fg, bordercolor=border, lightcolor=btn, darkcolor=btn,
                        padding=(8, 3))
        style.map("TButton", background=[("disabled", bg), ("pressed", "#2c2f33"), ("active", hover)],
                  foreground=[("disabled", dis)], bordercolor=[("focus", P("info"))])
        for w in ("TEntry", "TSpinbox", "TCombobox"):
            style.configure(w, fieldbackground=field, foreground=fg, background=btn, arrowcolor=fg,
                            bordercolor=border, lightcolor=field, darkcolor=field, insertcolor=fg)
            style.map(w, fieldbackground=[("disabled", bg), ("readonly", field)], foreground=[("disabled", dis)],
                      arrowcolor=[("disabled", dis)], background=[("active", hover)])
        for w in ("TCheckbutton", "TRadiobutton"):
            style.configure(w, background=bg, foreground=fg, indicatorbackground=field, indicatorforeground=fg,
                            bordercolor=border, lightcolor=field, darkcolor=field)
            style.map(w, background=[("active", bg)], foreground=[("disabled", dis)],
                      indicatorbackground=[("disabled", bg), ("selected", "#3d6fb0"), ("!selected", field)],
                      indicatorforeground=[("disabled", dis)])
        style.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg)
        style.configure("TLabelframe.Label", background=bg, foreground=fg)
        style.configure("TScrollbar", background=btn, troughcolor=bg, bordercolor=bg, arrowcolor=fg,
                        lightcolor=btn, darkcolor=btn)
        style.map("TScrollbar", background=[("active", hover)])
        style.configure("TProgressbar", background="#3d6fb0", troughcolor=field, bordercolor=border,
                        lightcolor="#3d6fb0", darkcolor="#3d6fb0")
        style.configure("Treeview", background=field, fieldbackground=field, foreground=fg, bordercolor=border)
        style.map("Treeview", background=[("selected", "#3d5a80")], foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background=btn, foreground=fg, bordercolor=border)
        style.configure("TSeparator", background=border)
    style.configure("Summary.TLabel", font=("Segoe UI", 10, "bold"), foreground=P("info"))
    style.configure("Muted.TLabel", foreground=P("muted"))
    style.configure("Info.TLabel", foreground=P("info"))
    style.configure("Err.TLabel", foreground=P("err"))
    style.configure("Adv.TLabel", foreground=P("adv"))


def recolor_tree(w):
    """Applica la palette in uso ai controlli 'tk' (quelli 'ttk' seguono gli stili)."""
    try:
        cls = w.winfo_class()
        role = getattr(w, "_role", None)
        if cls in ("Toplevel", "Tk"):
            w.configure(bg=P("bg"))
        elif cls == "Frame" and not isinstance(w, ttk.Frame):
            if role == "bar":
                w.configure(bg=P(w._key))
            elif role == "box":
                w.configure(bg=P("box"), highlightbackground=P("border"))
            else:
                w.configure(bg=P("bg"))
        elif cls == "Canvas":
            if role == "canvas":
                w.configure(bg=P("canvas"))
            elif role is None:
                w.configure(bg=P("bg"))
        elif cls == "Listbox":
            w.configure(bg=P("field"), fg=P("fg"), selectbackground="#3d5a80" if THEME["mode"] == "scuro" else "#0078d7",
                        selectforeground="#ffffff")
        elif cls == "Text":
            w.configure(bg=P("field"), fg=P("fg"), insertbackground=P("fg"))
            for tag, key in (("h", "info"), ("sub", "info"), ("small", "muted")):
                w.tag_configure(tag, foreground=P(key))
        elif cls == "Label" and not isinstance(w, ttk.Label):
            if role == "box":
                w.configure(bg=P("box"), fg=P("fg") if not getattr(w, "_fgkey", None) else P(w._fgkey))
            elif role in ("hdr_o", "hdr_r"):
                w.configure(bg=P(role), fg=P("fg"))
        elif cls == "Treeview":
            w.tag_configure("sample", background=P("sample"), foreground=P("fg"))
            w.tag_configure("low", foreground=P("low"))
        elif cls == "Menu":
            if THEME["mode"] == "scuro":
                w.configure(bg=P("field"), fg=P("fg"), activebackground="#3d5a80", activeforeground="#ffffff")
            else:
                w.configure(bg=P("bg"), fg=P("fg"), activebackground="#0078d7", activeforeground="#ffffff")
    except Exception:
        pass
    for c in w.winfo_children():
        recolor_tree(c)


# Colore pastello della barra laterale di ciascuna sezione
SECTION_COLORS = {
    "pixel": "#8DB3DE",   # azzurro
    "peso": "#86C394",    # verde salvia
    "salva": "#E2AA78",   # pesca
}

# --------------------------------------------------------------------------- formati

Image.init()
# Estensioni che Pillow registra ma che non sono immagini utilizzabili qui
# (dati scientifici, video, formati vettoriali che richiedono programmi esterni).
_EXCLUDED_EXT = {".bufr", ".grib", ".h5", ".hdf", ".emf", ".wmf", ".eps", ".ps", ".mpeg", ".mpg"}
IMAGE_EXT = sorted(e.lower() for e, f in Image.registered_extensions().items()
                   if f in Image.OPEN and e.lower() not in _EXCLUDED_EXT)
IMAGE_EXT_SET = set(IMAGE_EXT)


def _can_save(fmt):
    if fmt not in Image.SAVE:
        return False
    if fmt == "AVIF":
        try:
            return features.check("avif")
        except Exception:
            return False
    return True


# (etichetta, formato Pillow, estensione, usa la qualità, mantiene la trasparenza)
_ALL_OUT = [
    ("JPEG", "JPEG", ".jpg", True, False),
    ("PNG", "PNG", ".png", False, True),
    ("WebP", "WEBP", ".webp", True, True),
    ("AVIF", "AVIF", ".avif", True, True),
    ("HEIC", "HEIF", ".heic", True, True),
    ("TIFF", "TIFF", ".tif", False, True),
    ("BMP", "BMP", ".bmp", False, False),
    ("GIF", "GIF", ".gif", False, True),
    ("JPEG 2000", "JPEG2000", ".jp2", False, True),
    ("TGA", "TGA", ".tga", False, True),
]
OUT_FORMATS = [f for f in _ALL_OUT if _can_save(f[1])]
OUT_BY_FMT = {f[1]: f for f in OUT_FORMATS}
LOSSY_FORMATS = [f for f in OUT_FORMATS if f[3]]          # usabili con i limiti di peso
ORIGINAL = "Come l'originale"
_ALIASES = {"MPO": "JPEG"}  # foto JPEG "multi-immagine" di alcune fotocamere

# --------------------------------------------------------------------------- guida

# Righe che iniziano con "# " = titolo, "## " = sottotitolo, "- " = punto elenco, il resto = testo normale
HELP_TEXT = """# A cosa serve
Ridimensiona Immagini crea, a partire da un gruppo di immagini, delle nuove copie con le dimensioni (in pixel) o il peso (in KB o MB) che scegli tu. Gli originali non vengono mai modificati né sovrascritti.

# 1. Scegli le immagini e le cartelle
In alto c'è un solo elenco: ci puoi mettere singole immagini, intere cartelle o tutte e due insieme. Il programma elabora tutto ciò che c'è nell'elenco nel momento in cui premi "Ridimensiona".
- "Aggiungi immagini..." apre una finestra in cui selezionarne una o più (tieni premuto Ctrl o Maiusc per selezionarne più di una).
- "Aggiungi cartella..." aggiunge una cartella intera: nell'elenco compare una riga evidenziata con il numero di immagini che contiene.
- Puoi anche trascinare immagini e cartelle da Esplora risorse direttamente nell'elenco, anche mescolate.
- "Rimuovi selezionate" toglie dall'elenco le righe selezionate; "Svuota elenco" le toglie tutte. I file sul disco non vengono toccati.
- Le immagini e le cartelle già presenti nell'elenco non vengono aggiunte una seconda volta; se un'immagine si trova anche in una cartella dell'elenco, viene elaborata una volta sola.
- "Includi le sottocartelle" (vale per le cartelle dell'elenco): elabora anche le immagini contenute nelle cartelle interne, a qualsiasi livello.
- "Mantieni la struttura delle sottocartelle": nella destinazione vengono ricreate le stesse sottocartelle dell'originale. Se la disattivi, tutte le nuove immagini finiscono nella stessa cartella (i nomi uguali vengono numerati automaticamente).
- Sotto l'elenco viene indicato quante cartelle e immagini contiene, quante immagini sono in tutto e il loro peso complessivo attuale.
Se non indichi una cartella di destinazione, per ogni cartella il programma crea accanto a essa una nuova cartella con lo stesso nome seguito da "_ridimensionate" (es. "Vacanze" diventa "Vacanze_ridimensionate"); le immagini singole vengono salvate nella sottocartella "ridimensionate", creata accanto a ciascuna immagine originale.

# 2. Dimensioni in pixel
Qui decidi se cambiare le dimensioni in pixel (larghezza × altezza) delle immagini.
- Mantieni le dimensioni originali: i pixel restano quelli dell'originale. È la scelta giusta se ti interessa solo ridurre il peso dei file (sezione 3) o cambiare formato.
- Ridimensiona a: indica la larghezza e l'altezza desiderate e scegli una modalità.
Le modalità di ridimensionamento sono tre:
- Adatta entro le dimensioni: l'immagine viene rimpicciolita finché non sta tutta dentro il riquadro indicato, senza essere deformata. Esempio: con 1920 × 1080, una foto orizzontale 4000 × 3000 diventa 1440 × 1080, una verticale 3000 × 4000 diventa 810 × 1080.
- Riempi e ritaglia al centro: l'immagine copre tutto il riquadro e la parte in eccesso viene tagliata ai bordi, mantenendo il centro. Il risultato ha esattamente le misure indicate. È utile per miniature quadrate o formati fissi.
- Deforma alle dimensioni esatte: l'immagine viene stirata o schiacciata fino alle misure indicate. Le proporzioni possono cambiare.
Nella modalità "Adatta" puoi mettere 0 in uno dei due campi: quel lato viene calcolato in automatico. Esempio: larghezza 800 e altezza 0 porta tutte le immagini a 800 pixel di larghezza.
L'opzione "Non ingrandire le immagini piccole" (nelle Opzioni avanzate, solo in modalità Adatta) lascia invariate le immagini già più piccole del riquadro, per non perdere nitidezza.
- Correggi la rotazione delle foto (Opzioni avanzate): raddrizza le foto scattate col telefono secondo l'orientamento registrato dalla fotocamera (attiva di base). Toglila solo se un'immagine risulta girata male.
- Rendi più nitide quelle rimpicciolite (Opzioni avanzate): dopo la riduzione dei pixel le immagini perdono un po' di definizione; questo passaggio la recupera. Scegli il livello Leggera (consigliato), Media o Forte. Agisce solo sulle immagini che diventano più piccole, e anche nell'anteprima e con i limiti di peso.
- Se il risultato supera i 150 megapixel (per esempio 20000 × 10000 px), quell'immagine viene saltata con un avviso: sarebbe troppo grande per il computer.

# Profili
Dal menu Profili, "Salva come..." memorizza con un nome tutte le impostazioni (dimensioni, peso, formato, qualità, opzioni avanzate: non l'elenco né la cartella di destinazione). Un clic sul nome di un profilo lo applica subito, senza riavviare; "Elimina un profilo" lo cancella. Le ultime impostazioni usate vengono ricordate da sole alla riapertura.

# Tema chiaro e scuro
Dal menu Opzioni > Tema scegli "Automatico (come Windows)", "Chiaro" o "Scuro". Con Automatico il programma usa il tema scuro se Windows è impostato sul tema scuro per le applicazioni, e lo segue anche se lo cambi mentre il programma è aperto. La scelta si applica subito a tutte le finestre aperte ed è ricordata. Restano chiari i messaggi di sistema (quelli con i pulsanti Sì/No) e le finestre "Apri" e "Salva con nome", che sono di Windows, e la riga dei menu File, Opzioni, Profili in alto.

# Opzioni avanzate
Le impostazioni che non servono sempre stanno nel menu Opzioni, "Opzioni avanzate..." (scorciatoia Ctrl+O): non ingrandire le immagini piccole, correzione della rotazione, nitidezza, nome dei file (suffisso, nuovo nome + numero, data di scatto), dati della foto e GPS, salto delle immagini già a posto. "Valori di base" le riporta tutte alla situazione iniziale. Sopra la barra di avanzamento una riga ricorda a parole le opzioni avanzate che hai cambiato.

# 3. Peso dei file
Qui decidi se le nuove immagini devono rispettare un peso massimo. Le due caselle si possono usare da sole o insieme, e si combinano con qualsiasi scelta della sezione 2.

## Peso massimo per ogni immagine
Nessuna immagine supererà i KB indicati (1 MB = 1024 KB). Per ciascuna il programma cerca la qualità più alta che rispetta il limite. Esempio: un sito che accetta foto fino a 500 KB l'una.

## Peso massimo totale di tutte le immagini
La somma dei pesi di tutte le nuove immagini non supererà i MB indicati. Puoi usare i decimali (es. 9,5). Esempio: un allegato email da 20 MB o una piattaforma che accetta al massimo 50 MB in tutto.
Il programma applica a tutte le immagini lo stesso livello di compressione, il migliore possibile che rispetta il totale: così le foto hanno una qualità uniforme. Il totale riguarda tutte le immagini elaborate: quelle dell'elenco nella scheda "per immagine", oppure tutte quelle trovate nella scheda "per cartella" (sottocartelle comprese, se incluse).
- Il programma fa alcuni tentativi per trovare il livello giusto, quindi con molte immagini impiega un po' più tempo: la barra mostra l'avanzamento di ciascun tentativo.
- Per sicurezza, con gli allegati email lascia un piccolo margine (es. 18 MB per un limite di 20 MB): durante l'invio la codifica dell'email ne aumenta leggermente il peso.

## Entrambi i limiti insieme
Se attivi tutte e due le caselle, valgono entrambe le condizioni. Esempio: nessuna foto sopra 2 MB e, in tutto, non più di 20 MB.

## Se la qualità non basta
Normalmente il programma rispetta il peso abbassando solo la qualità, fino a un minimo di 30, senza toccare i pixel. Se nemmeno così il limite si può rispettare, avvisa e non salva quelle immagini.
- Attivando "Se la qualità non basta, consenti di ridurre i pixel", la qualità scende al massimo fino a 40 e poi, se serve, vengono ridotti anche i pixel, un poco alla volta. In genere il risultato è più gradevole di una qualità molto bassa.
- Se alcune immagini vengono salvate con qualità inferiore a 40 (succede solo senza riduzione dei pixel), al termine compare un avviso: potrebbero apparire visibilmente rovinate.
- Al termine, la riga di stato indica il peso ottenuto, le qualità usate e, se sono stati ridotti, di quanto sono stati ridotti i pixel.

## Esempi di combinazioni
- Solo pixel: "Ridimensiona a" 1920 × 1080, nessun limite di peso. Tutte le immagini vengono portate a quelle dimensioni.
- Solo peso: "Mantieni le dimensioni originali" e "Peso massimo per ogni immagine" 1000 KB. I pixel restano invariati, cambia solo la compressione.
- Pixel e peso: "Ridimensiona a" 1920 × 1080 e "Peso massimo totale" 20 MB. Prima si riducono i pixel, poi la compressione viene regolata per stare nei 20 MB.
- Solo conversione: "Mantieni le dimensioni originali", nessun limite e formato JPEG. Utile per esempio per trasformare le foto HEIC dell'iPhone in JPEG.

# 4. Salvataggio
- Formato: senza limiti di peso puoi mantenere il formato di ciascuna immagine ("Come l'originale") oppure convertirle tutte in un unico formato. Con "Come l'originale", le immagini in un formato che il programma non sa scrivere (per esempio PSD o ICO) vengono salvate in PNG.
- Con i limiti di peso si può scegliere solo fra i formati compressi: JPEG, WebP, AVIF e HEIC.
- Qualità: da 1 a 100; stabilisce quanto vengono compressi i file JPEG, WebP, AVIF e HEIC. Tra 80 e 90 si ottiene un buon compromesso fra qualità e peso. La casella compare solo quando serve: con i limiti di peso la qualità viene scelta in automatico, mentre i formati senza perdita (PNG, TIFF, BMP, GIF, JPEG 2000, TGA) non la usano.
- Cartella: dove salvare le nuove immagini. Se la lasci vuota, vale quanto descritto al punto 1.
- Nome dei file, tre possibilità (Opzioni avanzate):
  - Originale + suffisso: testo aggiunto al nome (es. "vacanze.jpg" diventa "vacanze_ridimensionata.jpg"). Puoi lasciarlo vuoto: se la destinazione è la stessa cartella dell'originale, l'originale non viene mai sovrascritto.
  - Nuovo nome + numero: tutte le immagini prendono un nome nuovo con numero progressivo di almeno tre cifre, nell'ordine dell'elenco (es. "viaggio_001.jpg", "viaggio_002.jpg").
  - Data di scatto + numero: il nome è la data in cui è stata scattata la foto, con un numero per ogni giorno (es. "2026-08-14_001.jpg"). Se la foto non ha la data, si usa quella dell'ultima modifica del file.
  Sotto i tre modi una riga di esempio mostra il risultato con la prima immagine dell'elenco. I caratteri \\ / : * ? " < > | non si possono usare nei nomi: la riga diventa rossa e il programma avvisa prima di iniziare.
- Dati della foto e GPS (Opzioni avanzate): le caselle "Elimina i dati della foto (data di scatto, fotocamera)" ed "Elimina i dati GPS" sono indipendenti e spuntate di base, quindi nelle nuove immagini non resta nulla. Togliendo una spunta quei dati restano (in JPEG, PNG e WebP): per esempio solo "Elimina i dati GPS" spuntata conserva data e fotocamera ma toglie la posizione; solo "Elimina i dati della foto" spuntata conserva soltanto la posizione. Se stai per condividere le foto online, di solito conviene lasciare tutto tolto, e almeno il GPS.
- File già esistenti: se nella destinazione c'è già un file con lo stesso nome, il programma si ferma e chiede una volta sola, per tutto il lavoro: "Sostituisci tutti", "Tieni entrambi" (il nuovo file prende _1, _2... dopo il nome) o "Annulla".

## Quale formato scegliere?
- JPEG: il più diffuso, adatto alle foto e accettato ovunque. Non conserva la trasparenza.
- PNG: senza perdita di qualità, adatto a grafica, loghi, schermate e immagini trasparenti. I file sono più pesanti.
- WebP: a parità di qualità pesa circa un terzo in meno del JPEG; è accettato da tutti i browser e dalla maggior parte dei programmi recenti.
- AVIF e HEIC: i più efficienti (file molto leggeri), ma non tutti i programmi e i siti li accettano. AVIF è anche più lento da creare.
- TIFF: usato in tipografia e in archivio, senza perdita di qualità (file pesanti).
- BMP, GIF, JPEG 2000, TGA: per esigenze particolari. GIF è limitato a 256 colori, quindi non è adatto alle foto.
Nel dubbio, usa JPEG.

# Salta le immagini già a posto
Nelle Opzioni avanzate, la casella "Salta le immagini che rispettano già dimensioni, formato e peso scelti" (spenta di base) evita di rielaborare ciò che è già come lo vuoi. Un'immagine viene saltata se: non cambierebbe di dimensioni, è già nel formato di uscita, rispetta il peso massimo per immagine e non ha dati da eliminare secondo le due caselle "Elimina" (le foto di fotocamere e telefoni di solito ne hanno, quindi non vengono saltate a meno che tu scelga di conservarli). Con il peso massimo totale si salta solo se tutte le immagini insieme lo rispettano già. Le immagini saltate non vengono copiate né rinominate; al termine il riepilogo indica quante erano già a posto. La casella è sempre selezionabile; se non hai chiesto nessuna modifica (dimensioni originali, nessun limite, formato originale, nessun dato da eliminare) tutte le immagini risultano già a posto e il lavoro lo dice senza creare copie.

# 5. Avvia e Ferma
Premi "Ridimensiona". La barra mostra l'avanzamento; al termine viene indicato quante immagini sono state salvate. Con "Apri cartella di uscita" vedi subito i risultati.
Con le cartelle grandi la ricerca delle immagini avviene in secondo piano: la finestra resta libera e compare "scansione in corso…".
Durante il lavoro la riga di stato indica anche il tempo rimasto (stimato dopo le prime immagini). Alla fine, se la finestra non è in primo piano, senti un suono e il programma lampeggia sulla barra delle applicazioni.
Dopo il lavoro il comando File > "Salva il rapporto dell'ultimo lavoro..." crea un file di testo con le impostazioni usate, il peso prima e dopo, l'elenco delle immagini salvate, di quelle saltate e degli errori. Il nome proposto è "rapporto_" seguito da data e ora, nella cartella di uscita.
Per interrompere premi "Ferma" (rosso): il lavoro si ferma subito, le immagini già salvate restano e nessuna viene lasciata a metà. Durante il lavoro l'elenco è bloccato; si sblocca alla fine o con "Ferma".
Se qualche immagine non può essere elaborata (file danneggiato, formato non supportato, cartella protetta, peso impossibile da rispettare) il programma prosegue con le altre e alla fine mostra l'elenco degli errori.

# La finestra su schermi bassi
Se lo schermo non è abbastanza alto, la parte centrale (elenco, dimensioni, peso e salvataggio) si può far scorrere con la rotella del mouse o con la barra a destra; profili, barra di avanzamento e pulsanti restano sempre visibili. La finestra si può allungare o accorciare trascinando il bordo in basso.

# 6. Anteprima della qualità
Prima di elaborare puoi vedere come verranno le immagini. Premi "Anteprima della qualità..." (accanto a "Ridimensiona", oppure dal menu File): si apre una finestra con le immagini della scheda aperta e le impostazioni attuali. Non viene salvato nulla.
- Il risultato mostrato è quello vero: viene calcolato con lo stesso procedimento del ridimensionamento (pixel, peso per immagine, peso totale, formato).
- L'elenco a sinistra indica, per ogni immagine, il peso prima, il peso dopo e la qualità usata (se i pixel sono ridotti, anche la percentuale). Il segno ~ indica una stima. Clicca sulle intestazioni per ordinare, per esempio per qualità: la più bassa è scritta in rosso.
- "Calcola tutte" calcola l'intero gruppo, con barra di avanzamento e possibilità di annullare; poi pesi e totale sono quelli esatti. Con il peso massimo totale, prima di questo calcolo ogni immagine ha una stima proporzionale al suo peso.
- "Controlla a campione" calcola solo cinque immagini distribuite nell'elenco (in giallo): una verifica rapida con molte immagini.
- Cornice di controllo: sulla miniatura trascina la cornice per spostarla, i bordi e gli angoli per ridimensionarla, oppure scrivi larghezza e altezza in pixel. Ctrl + rotella cambia la dimensione, le frecce spostano di un pixel (con Maiusc di dieci). "Pieno" la estende a tutta l'immagine, "Centro" la riporta al centro, "Riporta al 100%" la rende grande quanto i riquadri (pulsante attivo solo dopo aver cambiato la cornice). Passando da un'immagine all'altra la cornice resta nello stesso punto.
- I due riquadri mostrano la porzione dentro la cornice: a sinistra l'originale, a destra il risultato. Se la porzione sta nei riquadri, è al 100% (un pixel dell'originale = un pixel dello schermo); se la cornice è più grande, l'immagine viene ridotta per starci tutta e sotto ogni riquadro compare lo zoom. Per vedere i singoli pixel al 100% basta rimpicciolire la cornice o allargare la finestra.
- I due riquadri mostrano sempre la stessa porzione: se il risultato ha meno pixel dell'originale, viene ingrandito per corrispondere, così i dettagli si confrontano facilmente.
- Con "Riempi e ritaglia", una linea tratteggiata sulla miniatura indica la parte che resta nel risultato.
- Se cambi le impostazioni nella finestra principale, l'anteprima si aggiorna da sola quando ci torni. Se aggiungi o togli immagini, riapri l'anteprima.

# 7. Aggiornamenti e novità
All'avvio il programma controlla su GitHub, in pochi secondi e senza bloccare il lavoro, se è disponibile una versione più recente. Se c'è, mostra una finestra con le novità e tre scelte:
- Aggiorna ora: il programma scarica il Setup della nuova versione, controlla che il file sia integro, poi si chiude, si aggiorna (compare una breve barra di avanzamento) e si riapre da solo, confermando l'aggiornamento. Non serve essere amministratore.
- Se usi ancora il file .exe singolo (versioni fino alla 0.10 o il file portatile), la prima volta il programma ti propone di installarlo sul computer: si apre più in fretta, compare nel menu Start e da quel momento si aggiorna con il Setup. Il vecchio file .exe puoi eliminarlo. Se rispondi "No" non lo chiede più; dal menu "?" > "Controlla aggiornamenti" puoi sempre farlo.
- Salta questa versione: non verrà più proposta all'avvio (resta disponibile con "Controlla aggiornamenti").
- Più tardi: la proposta ricompare alla prossima apertura.
Dal menu "Aiuto" puoi anche:
- Novità delle versioni: l'elenco delle novità di tutte le versioni.
- Controlla aggiornamenti: controlla subito, in qualsiasi momento.
- Crea pacchetto di installazione: crea uno zip con il programma, INSTALLA.bat e le istruzioni, per installarlo su un altro PC anche senza internet (vedi sotto).
- Controlla gli aggiornamenti all'avvio: togli la spunta per disattivare il controllo automatico.
Per il controllo serve la connessione a Internet, ma non serve un account GitHub. Senza connessione il programma funziona normalmente e semplicemente non controlla.
Se con "Controlla aggiornamenti" il controllo non riesce, il messaggio spiega il motivo: nessuna connessione, limite di controlli di GitHub (60 all'ora per ogni indirizzo Internet, condiviso da tutti i computer di un ufficio), antivirus o rete aziendale che bloccano il collegamento, proxy, tempo scaduto. In ogni caso puoi aprire la pagina delle versioni nel browser e scaricare a mano la versione più recente. Non viene inviato nessun dato personale né alcuna informazione sui tuoi file.
Pacchetto per un altro PC (Aiuto > Crea pacchetto di installazione):
- Scegli dove salvare lo zip (di solito il Desktop): dentro ci sono la cartella del programma, INSTALLA.bat e "ISTRUZIONI - LEGGIMI PRIMA.txt". Il pacchetto contiene solo il programma: profili e impostazioni restano sul tuo PC.
- Sul nuovo PC estrai lo zip e fai doppio clic su INSTALLA.bat: copia il programma in C:\\Portable\\Ridimensiona Immagini e crea l'icona sul Desktop e nel menu Start. Non serve installare nient'altro e non servono i permessi di amministratore.
- Se il programma c'è già in C:\\Portable lo aggiorna; se è installato con il Setup, chiede se sostituirlo e lo disinstalla da solo (impostazioni e profili restano).
- Se Windows mostra "Windows ha protetto il PC", scegli "Ulteriori informazioni" e "Esegui comunque": il programma non è firmato.
- La voce funziona dal programma installato; se lo avvii da sorgente, te lo dice.
Il programma installato si trova nella cartella personale (AppData\\Local\\Programs\\Ridimensiona Immagini): si disinstalla da "Impostazioni > App > App installate".

# Formati supportati
- In lettura: JPEG, PNG, HEIC/HEIF (le foto degli iPhone), WebP, AVIF, TIFF, BMP, GIF, JPEG 2000, PSD (Photoshop: viene letta l'immagine unita), TGA, ICO, PCX, DDS, QOI, PPM/PGM/PBM e altri formati meno diffusi. L'elenco delle estensioni riconosciute si trova in fondo alla guida.
- In scrittura: JPEG, PNG, WebP, AVIF, HEIC, TIFF, BMP, GIF, JPEG 2000 e TGA.
- Non sono supportati i file RAW delle fotocamere (CR2, NEF, ARW...), i formati vettoriali (SVG, EPS, AI) e i PDF.

# Buono a sapersi
- Le foto scattate col telefono vengono raddrizzate in automatico secondo l'orientamento registrato dalla fotocamera.
- La trasparenza viene mantenuta in PNG, WebP, AVIF, HEIC, TIFF, GIF, JPEG 2000 e TGA; in JPEG e BMP le parti trasparenti diventano bianche.
- Delle immagini animate (GIF, WebP, APNG) viene salvato solo il primo fotogramma; dei file con più pagine (TIFF) solo la prima pagina.
- Il profilo colore delle immagini viene conservato, quando il formato di destinazione lo permette.
- I dati EXIF (data di scatto, fotocamera, posizione GPS) di base non vengono copiati nelle nuove immagini: vedi "Elimina i dati della foto" ed "Elimina i dati GPS" nelle Opzioni avanzate.
- Le immagini a 16 bit per canale vengono salvate a 8 bit.
"""

# --------------------------------------------------------------------------- logica immagini


def compute_geometry(sw, sh, tw, th, mode, no_upscale):
    """Restituisce (larghezza, altezza, box_sorgente) per il ridimensionamento."""
    if mode == "fit":
        if tw == 0 and th == 0:
            r = 1.0
        elif tw == 0:
            r = th / sh
        elif th == 0:
            r = tw / sw
        else:
            r = min(tw / sw, th / sh)
        if no_upscale and r > 1:
            r = 1.0
        return max(1, round(sw * r)), max(1, round(sh * r)), (0, 0, sw, sh)
    if mode == "crop":
        r = max(tw / sw, th / sh)
        cw, ch = min(sw, tw / r), min(sh, th / r)
        left, top = (sw - cw) / 2, (sh - ch) / 2
        return tw, th, (left, top, left + cw, top + ch)
    return tw, th, (0, 0, sw, sh)  # deforma


def has_alpha(img):
    return "A" in img.getbands() or "transparency" in img.info


def normalize(img):
    """Porta l'immagine in modalità RGB, RGBA o L (8 bit), adatte al ricampionamento di qualità."""
    if img.mode in ("RGB", "RGBA", "L"):
        return img
    if img.mode.startswith("I"):                      # 16/32 bit in scala di grigi
        return img.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if img.mode == "F":
        return img.convert("L")
    if img.mode == "1":
        return img.convert("L")
    return img.convert("RGBA" if has_alpha(img) else "RGB")


def flatten_on_white(img):
    """La trasparenza diventa sfondo bianco (per i formati che non la supportano)."""
    if img.mode in ("RGB", "L"):
        return img
    rgba = img.convert("RGBA")
    bg = Image.new("RGB", rgba.size, (255, 255, 255))
    bg.paste(rgba, mask=rgba.split()[3])
    return bg


def icc_matches(icc, mode):
    """Il profilo colore va allegato solo se corrisponde allo spazio colore finale."""
    if not icc or len(icc) < 20:
        return False
    space = icc[16:20]
    return (space == b"RGB " and mode in ("RGB", "RGBA")) or (space == b"GRAY" and mode in ("L", "LA"))


SHARPEN_LEVELS = {"Leggera": (0.7, 45), "Media": (0.9, 85), "Forte": (1.1, 140)}   # (raggio, percentuale)
MAX_RESULT_PIXELS = 150_000_000   # oltre circa 150 megapixel l'immagine risultante viene saltata


def sharpen_img(im, level):
    """Leggera nitidezza (maschera di contrasto): ridà un po' di definizione dopo il rimpicciolimento."""
    if level not in SHARPEN_LEVELS or min(im.size) < 8:
        return im
    radius, percent = SHARPEN_LEVELS[level]
    flt = ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=2)
    if im.mode == "RGBA":
        r_, g_, b_, a_ = im.split()
        out = Image.merge("RGB", (r_, g_, b_)).filter(flt)
        out.putalpha(a_)
        return out
    return im.filter(flt) if im.mode in ("RGB", "L") else im


def photo_exif(im, rotated, strip_data, strip_gps):
    """Dati della foto da conservare, secondo le due scelte indipendenti: togliere i dati della foto (data,
    fotocamera, ecc.) e/o la posizione GPS. L'orientamento è già applicato ai pixel.
    Restituisce None se non resta nulla da scrivere."""
    try:
        ex = im.getexif()
        if not len(ex):
            return None
        gps = ex.get_ifd(0x8825)
        if strip_data:
            if strip_gps or not len(gps):
                return None
            solo_gps = Image.Exif()      # restano soltanto i dati GPS
            solo_gps.get_ifd(0x8825).update(dict(gps))
            return solo_gps
        ex.get_ifd(0x8769).pop(0x927C, None)   # note del costruttore (MakerNote): grandi e inutili
        if strip_gps:
            gps.clear()
            ex.pop(0x8825, None)
        if rotated:
            ex[0x0112] = 1
        ex.pop(0x02BC, None)
        return ex
    except Exception:
        return None


def photo_date(path):
    """Data di scatto (aaaa-mm-gg) dai dati della foto; se manca, la data di modifica del file."""
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            d = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)
        m = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})", str(d or ""))
        if m and m.group(1) != "0000":
            return "%s-%s-%s" % m.groups()
    except Exception:
        pass
    try:
        return time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path)))
    except OSError:
        return "senza-data"


INVALID_NAME_CHARS = '\\/:*?"<>|'


def invalid_name_text(text):
    """Restituisce il primo carattere non valido in un nome di file, oppure None."""
    for ch in text:
        if ch in INVALID_NAME_CHARS or ord(ch) < 32:
            return ch
    if text.endswith((" ", ".")):
        return text[-1]
    return None


def encode(img, fmt, quality, icc=None):
    """Codifica l'immagine nel formato richiesto e restituisce i byte."""
    exif = img.info.get("exif_out")
    if not OUT_BY_FMT[fmt][4]:
        img = flatten_on_white(img)
    kw = {}
    if fmt == "JPEG":
        kw = {"quality": quality, "optimize": True, "progressive": True}
    elif fmt == "WEBP":
        kw = {"quality": quality, "method": 4}
    elif fmt in ("AVIF", "HEIF"):
        kw = {"quality": quality}
    elif fmt == "PNG":
        kw = {"optimize": True}
    elif fmt == "TIFF":
        kw = {"compression": "tiff_lzw"}
    elif fmt == "GIF":
        img = img.convert("RGBA") if img.mode == "RGBA" else img.convert("RGB")
    if fmt in ("JPEG", "PNG", "WEBP", "TIFF", "AVIF", "HEIF", "JPEG2000") and icc_matches(icc, img.mode):
        kw["icc_profile"] = icc
    if exif is not None and fmt in ("JPEG", "PNG", "WEBP"):
        kw["exif"] = exif.tobytes() if (fmt == "PNG" and isinstance(exif, Image.Exif)) else exif   # PNG ignora un Exif "vuoto" al primo livello
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def friendly_error(e):
    """Messaggio d'errore comprensibile, in italiano."""
    from PIL import UnidentifiedImageError
    if isinstance(e, UnidentifiedImageError):
        return "file danneggiato o non riconosciuto come immagine"
    if isinstance(e, FileNotFoundError):
        return "file o cartella non trovati"
    if isinstance(e, PermissionError):
        return "accesso negato (file in uso o cartella protetta)"
    if isinstance(e, MemoryError):
        return "memoria insufficiente per un'immagine così grande"
    if isinstance(e, Image.DecompressionBombError):
        return "immagine troppo grande per essere elaborata in sicurezza"
    if isinstance(e, OSError) and getattr(e, "errno", None) == 28:
        return "spazio su disco esaurito"
    return str(e) or e.__class__.__name__


def output_path(src, out_dir, suffix, ext, used=None, name=None, conflict=None):
    """Percorso del nuovo file. name: nome completo già deciso (nuovo nome o data), senza suffisso.
    conflict: funzione chiamata se nella destinazione esiste già un file con lo stesso nome; restituisce
    "replace" (sostituisci) oppure "both" (tieni entrambi, aggiungendo _1, _2...)."""
    base = (name if name is not None else os.path.splitext(os.path.basename(src))[0] + suffix)
    out = os.path.join(out_dir, base + ext)
    k = 1

    def taken(path):
        key = os.path.normcase(os.path.abspath(path))
        return key == os.path.normcase(os.path.abspath(src)) or (used is not None and key in used)

    # mai sovrascrivere l'originale né un altro file creato nella stessa elaborazione
    while taken(out):
        out = os.path.join(out_dir, "%s_%d%s" % (base, k, ext))
        k += 1
    if conflict is not None and os.path.exists(out):
        if conflict(out) == "both":
            while taken(out) or os.path.exists(out):
                out = os.path.join(out_dir, "%s_%d%s" % (base, k, ext))
                k += 1
    if used is not None:
        used.add(os.path.normcase(os.path.abspath(out)))
    return out


def common_dir(dirs):
    """Cartella che contiene tutte le destinazioni (se è una sola, è quella)."""
    dirs = [d for d in dirs if d]
    if not dirs:
        return ""
    try:
        return os.path.commonpath(dirs) if len(dirs) > 1 else dirs[0]
    except ValueError:  # dischi diversi: si indica l'ultima
        return dirs[-1]


def make_names(jobs, s):
    """Nuovi nomi (senza estensione) per le modalità "nuovo nome + numero" e "data di scatto + numero".
    Con "originale + suffisso" restituisce un dizionario vuoto. La numerazione segue l'ordine dell'elenco."""
    mode = s.get("name_mode", "suffix")
    names = {}
    if mode == "new":
        digits = max(3, len(str(len(jobs))))
        for i, (path, _) in enumerate(jobs, 1):
            names[path] = "%s%s" % (s.get("new_name", ""), str(i).zfill(digits))
    elif mode == "date":
        count = {}
        digits = max(3, len(str(len(jobs))))
        for path, _ in jobs:
            d = photo_date(path)
            count[d] = count.get(d, 0) + 1
            names[path] = "%s_%s" % (d, str(count[d]).zfill(digits))
    return names


def write_file(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".parte"  # si scrive in un file provvisorio: uno stop non lascia mai un'immagine a metà
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def short_name(name, n=45):
    """Accorcia un nome troppo lungo al centro (resta visibile la fine, con l'estensione): inizio…fine."""
    if len(name) <= n:
        return name
    tail = min(14, n // 3)
    return name[:n - 1 - tail] + "…" + name[len(name) - tail:]


def fmt_size(n):
    if n >= 1024 * 1024:
        return ("%.2f MB" % (n / 1024 / 1024)).replace(".", ",")
    return "%d KB" % max(1, round(n / 1024))


# --- livelli di compressione per i limiti di peso
# Ogni livello è (scala dei pixel, qualità), dal migliore al più leggero.

QUALITY_STEPS = (95, 92, 90, 88, 86, 84, 82, 80, 78, 76, 74, 72, 70, 67, 64, 60)
QUALITY_LOW = (56, 52, 48, 44, 40, 36, 33, 30)   # usate solo se i pixel non si possono ridurre
MIN_QUALITY_SHRINK = 40                          # con riduzione dei pixel: qualità minima prima di ridurli
LOW_QUALITY_WARNING = 40                         # sotto questa qualità si avvisa l'utente
CACHE_LIMIT = 1_200_000_000   # byte di immagini tenute in memoria per accelerare i tentativi
PREVIEW_PIXELS = 1_500_000    # dimensione dell'anteprima usata per stimare i pesi
PROBE_QUALITIES = (95, 86, 76, 60, 45, 30)
SAFETY = 0.97                 # margine sulla prima stima
PLAUSIBLE = 0.03              # dopo la calibrazione si prova un livello migliore solo se la stima sfora al massimo del 3%


def make_ladder(allow_shrink):
    if allow_shrink:
        # prima si abbassa la qualità fino a 40, poi si riducono i pixel del 5% alla volta
        qs = QUALITY_STEPS + tuple(q for q in QUALITY_LOW if q >= MIN_QUALITY_SHRINK)
        return [(1.0, q) for q in qs] + [(0.95 ** k, MIN_QUALITY_SHRINK) for k in range(1, 90)]
    return [(1.0, q) for q in QUALITY_STEPS + QUALITY_LOW]


def _plan_dims(W, H, s):
    """Dimensioni finali (alla scala 1) e riquadro sorgente per un'immagine raddrizzata W × H."""
    if s["resize"]:
        return compute_geometry(W, H, s["tw"], s["th"], s["mode"], s["no_upscale"])
    return W, H, (0, 0, W, H)


def _oriented_size(im, rotate=True):
    """Dimensioni dell'immagine dopo la correzione della rotazione indicata nell'EXIF."""
    raw_w, raw_h = im.size
    if not rotate:
        return raw_w, raw_h
    try:
        orient = im.getexif().get(0x0112, 1)
    except Exception:
        orient = 1
    return (raw_h, raw_w) if orient in (5, 6, 7, 8) else (raw_w, raw_h)


def target_size(path, s):
    """Dimensioni finali in pixel (alla scala 1), leggendo solo l'intestazione del file."""
    with Image.open(path) as im:
        w, h, _ = _plan_dims(*_oriented_size(im, s.get("rotate", True)), s)
    return w, h


def load_base(path, s, scale=1.0):
    """Apre l'immagine già alla dimensione richiesta (dimensioni finali × scala).
    Per i JPEG grandi usa la decodifica ridotta (1/2, 1/4, 1/8), molto più veloce.
    Restituisce (immagine, profilo colore, formato originale, scala)."""
    with Image.open(path) as im:
        fmt = _ALIASES.get(im.format, im.format)
        icc = im.info.get("icc_profile")
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        raw_w, raw_h = im.size
        rot = s.get("rotate", True)
        W, H = _oriented_size(im, rot)
        w, h, box = _plan_dims(W, H, s)
        if w * h > MAX_RESULT_PIXELS:
            raise ValueError("il risultato sarebbe troppo grande (%d megapixel): immagine saltata" % round(w * h / 1e6))
        tw, th = max(1, round(w * scale)), max(1, round(h * scale))
        f = max(tw / (box[2] - box[0]), th / (box[3] - box[1]))  # pixel finali per pixel sorgente
        sd, sg = s.get("strip_data", True), s.get("strip_gps", True)
        exif_out = photo_exif(im, rot, sd, sg) if not (sd and sg) else None
        if f <= 0.5 and im.format in ("JPEG", "MPO"):
            im.draft(None, (math.ceil(raw_w * f), math.ceil(raw_h * f)))
        dec_w, dec_h = im.size  # dimensioni effettivamente decodificate (prima della rotazione)
        if rot:
            im = ImageOps.exif_transpose(im)  # corregge la rotazione delle foto
        im.load()
    im = normalize(im)

    # Dimensioni piene reali dopo la rotazione effettiva (che può differire da quanto letto nell'EXIF)
    swapped = rot and im.size == (dec_h, dec_w) and dec_w != dec_h
    full = (raw_h, raw_w) if swapped else (raw_w, raw_h)
    if full != (W, H):
        w, h, box = _plan_dims(full[0], full[1], s)
        tw, th = max(1, round(w * scale)), max(1, round(h * scale))
    # Scala separata per larghezza e altezza: la decodifica ridotta arrotonda per eccesso
    kx, ky = full[0] / im.width, full[1] / im.height
    f = max(tw / max(1.0, box[2] - box[0]), th / max(1.0, box[3] - box[1]))
    box = (max(0.0, box[0] / kx), max(0.0, box[1] / ky),
           min(float(im.width), box[2] / kx), min(float(im.height), box[3] / ky))
    if (tw, th) != im.size or box != (0, 0, im.width, im.height):
        im = im.resize((tw, th), LANCZOS, box=box)
    if s.get("sharpen") and f < 0.999:  # nitidezza solo quando l'immagine diventa più piccola
        im = sharpen_img(im, s["sharpen"])
    if exif_out is not None:
        im.info["exif_out"] = exif_out
    return im, icc, fmt, scale


def encode_level(base, scale, quality, fmt, sharpen=None):
    img, icc, _, s0 = base
    if scale < s0 * 0.999:
        r = scale / s0
        ex = img.info.get("exif_out")
        img = img.resize((max(1, round(img.width * r)), max(1, round(img.height * r))), LANCZOS)
        if sharpen:
            img = sharpen_img(img, sharpen)
        if ex is not None:
            img.info["exif_out"] = ex
    return encode(img, fmt, quality, icc)


def find_best(fits, start, last):
    """Indice più basso (= risultato migliore) per cui fits(indice) è vero, partendo da una stima.
    Si allarga a passi crescenti (1, 2, 4...) e poi si restringe: pochi tentativi se la stima è buona.
    Restituisce None se nemmeno l'ultimo livello va bene."""
    start = min(max(start, 0), last)
    if fits(start):
        good, bad, step = start, -1, 1
        while good > 0:
            cand = max(good - step, 0)
            if fits(cand):
                good = cand
                step *= 2
            else:
                bad = cand
                break
    else:
        bad, step, good = start, 1, None
        while True:
            idx = min(bad + step, last)
            if fits(idx):
                good = idx
                break
            if idx == last:
                return None
            bad = idx
            step *= 2
    lo, hi = bad + 1, good
    while lo < hi:
        mid = (lo + hi) // 2
        if fits(mid):
            hi = mid
        else:
            lo = mid + 1
    return hi


def find_near(fits, start, last, plausible):
    """Come find_best, ma per una stima già calibrata: si sposta di un livello alla volta.
    Verso la qualità migliore prova solo i livelli che la stima considera plausibili."""
    start = min(max(start, 0), last)
    if fits(start):
        L = start
        while L > 0 and plausible(L - 1) and fits(L - 1):
            L -= 1
        return L
    L = start
    for _ in range(2):  # troppo pesante: un livello alla volta, poi una ricerca più ampia
        if L >= last:
            return None
        L += 1
        if fits(L):
            return L
    return find_best(fits, L, last)


def describe_levels(levels):
    """Testo riassuntivo delle qualità e delle dimensioni usate."""
    qs = [q for _, q in levels]
    ss = [sc for sc, _ in levels]
    q_txt = "qualità %d" % qs[0] if min(qs) == max(qs) else "qualità da %d a %d" % (min(qs), max(qs))
    if min(ss) < 1:
        lo, hi = round(min(ss) * 100), round(max(ss) * 100)
        q_txt += ", pixel ridotti al %d%%" % lo if lo == hi else ", pixel ridotti fino al %d%%" % lo
    return q_txt


def describe_settings(s):
    """Le impostazioni usate, in righe di testo leggibili (per il rapporto)."""
    mode_names = {"fit": "adatta entro le dimensioni", "crop": "riempi e ritaglia al centro",
                  "stretch": "deforma alle dimensioni esatte"}
    lines = []
    if s["resize"]:
        lines.append("Dimensioni: %s × %s px (%s%s)" % (s["tw"] or "auto", s["th"] or "auto",
                     mode_names.get(s["mode"], s["mode"]), ", senza ingrandire" if s.get("no_upscale") else ""))
    else:
        lines.append("Dimensioni: originali")
    lim = []
    if s["per_file"]:
        lim.append("massimo %d KB per immagine" % s["max_kb"])
    if s["total"]:
        lim.append("massimo %s in tutto" % fmt_size(s["total_bytes"]))
    if lim:
        lines.append("Peso: " + ", ".join(lim) + (" (consentito ridurre i pixel)" if s.get("allow_shrink") else ""))
        lines.append("Formato: %s" % s["weight_fmt"])
    else:
        lines.append("Formato: %s, qualità %s" % ("come l'originale" if s["out_fmt"] == ORIGINAL else s["out_fmt"],
                                                  s["quality"]))
    nm = s.get("name_mode", "suffix")
    lines.append("Nome dei file: " + ({"suffix": "originale + suffisso \"%s\"" % s.get("suffix", ""),
                                       "new": "nuovo nome \"%s\" + numero" % s.get("new_name", ""),
                                       "date": "data di scatto + numero"}.get(nm, nm)))
    lines.append("Rotazione corretta: %s" % ("sì" if s.get("rotate", True) else "no"))
    lines.append("Nitidezza dopo la riduzione: %s" % (s.get("sharpen") or "no"))
    lines.append("Dati della foto: %s" % ("tolti" if s.get("strip_data", True) else "conservati"))
    lines.append("Dati GPS: %s" % ("tolti" if s.get("strip_gps", True) else "conservati"))
    if s.get("skip_ok"):
        lines.append("Immagini già a posto: saltate")
    return lines


def make_report(settings, log, errors, status, started):
    """Testo del rapporto finale."""
    oks = [e for e in log if e[0] == "ok"]
    skips = [e for e in log if e[0] == "skip"]
    before = sum(e[3] for e in oks)
    after = sum(e[4] for e in oks)
    out = ["%s %s - rapporto" % (APP_NAME, APP_VERSION),
           "Lavoro iniziato il %s" % time.strftime("%d/%m/%Y alle %H:%M", time.localtime(started)),
           "", "RISULTATO", status, "", "IMPOSTAZIONI USATE"] + describe_settings(settings)
    out += ["", "PESO"]
    if oks:
        saving = (100.0 * (before - after) / before) if before else 0.0
        out.append("Prima: %s   Dopo: %s   Differenza: %s (%+.0f%%)" % (
            fmt_size(before), fmt_size(after), ("-" if after <= before else "+") + fmt_size(abs(before - after)),
            -saving if after <= before else abs(saving)))
    else:
        out.append("Nessuna immagine salvata.")
    out += ["", "IMMAGINI SALVATE (%d)" % len(oks)]
    for _, src, dest, b, a in oks:
        out.append("%s  ->  %s    %s -> %s" % (os.path.basename(src), dest, fmt_size(b), fmt_size(a)))
    if skips:
        out += ["", "IMMAGINI SALTATE PERCHÉ GIÀ A POSTO (%d)" % len(skips)]
        out += [os.path.basename(e[1]) for e in skips]
    out += ["", "ERRORI (%d)" % len(errors)]
    out += errors if errors else ["Nessuno."]
    return "\n".join(out) + "\n"


def already_ok(path, s):
    """Motivo per cui l'immagine è già a posto (dimensioni, formato, peso, nessun dato da togliere), oppure None.
    Non tiene conto del peso totale: lo controlla chi chiama sull'insieme delle immagini."""
    try:
        with Image.open(path) as im:
            fmt = _ALIASES.get(im.format, im.format)
            W, H = _oriented_size(im, s.get("rotate", True))
            try:
                ex = im.getexif()
                orient = ex.get(0x0112, 1)
                has_gps = bool(len(ex.get_ifd(0x8825)))
                has_data = any(k != 0x8825 for k in ex.keys())
            except Exception:
                orient, has_gps, has_data = 1, False, False
            if getattr(im, "n_frames", 1) > 1:
                return None  # animazioni e file con più pagine: si elaborano sempre
        if s.get("rotate", True) and orient not in (1, None, 0):
            return None
        if s.get("resize"):
            w, h, box = compute_geometry(W, H, s["tw"], s["th"], s["mode"], s["no_upscale"])
            if (w, h) != (W, H) or tuple(box) != (0, 0, W, H):
                return None
        if (s["per_file"] or s["total"]):
            want = s["weight_fmt"]
        else:
            want = s["out_fmt"]
        if want != ORIGINAL and want != fmt:
            return None
        if (has_data and s.get("strip_data", True)) or (has_gps and s.get("strip_gps", True)):
            return None  # ci sono dati da togliere: serve riscrivere il file
        if s["per_file"] and os.path.getsize(path) > s["max_kb"] * 1024:
            return None
        return "dimensioni, formato e peso già adatti"
    except Exception:
        return None


def split_already_ok(jobs, s, report=lambda kind, val: None):
    """Divide le immagini in (da elaborare, già a posto)."""
    todo, skipped = [], []
    report("max", len(jobs))
    for i, job in enumerate(jobs, 1):
        report("status", "Controllo delle immagini già a posto: %d di %d" % (i, len(jobs)))
        (skipped if already_ok(job[0], s) else todo).append(job)
        report("progress", i)
    if s["total"] and skipped:  # il peso totale vale solo se la somma già lo rispetta
        try:
            if sum(os.path.getsize(j[0]) for j in jobs) > s["total_bytes"]:
                return list(jobs), []
        except OSError:
            return list(jobs), []
    return todo, skipped


def process_all(jobs, s, report=lambda kind, val: None, plan=None, prog=None):
    """
    Elabora tutte le immagini.
    jobs: elenco di (immagine, cartella di destinazione).
    s: impostazioni (resize, tw, th, mode, no_upscale, per_file, max_kb, total, total_bytes,
       allow_shrink, out_fmt, weight_fmt, quality, suffix).
    plan: se è un dizionario, l'elaborazione è "a secco": non viene salvato nulla e per ogni immagine
       si annota (peso in byte, scala dei pixel, qualità, formato). Serve all'anteprima.
    Restituisce (immagini salvate, errori, riepilogo, qualità minima usata o None).
    """
    errors = []
    used = set()
    n = len(jobs)
    written = 0
    prog = prog if prog is not None else [0]  # prog[0]: immagini già salvate (serve se si ferma l'elaborazione)
    stop = s.get("_stop")
    if stop:  # ogni segnalazione di avanzamento è anche un punto in cui ci si può fermare
        _report = report

        def report(kind, val):
            if stop():
                raise Cancelled()
            _report(kind, val)
    log = s.get("_log") if plan is None else None   # registro per il rapporto finale
    skipped = []
    if plan is None and s.get("skip_ok"):
        no_criteria = (not s["resize"] and not (s["per_file"] or s["total"]) and s["out_fmt"] == ORIGINAL
                       and not s.get("strip_data", True) and not s.get("strip_gps", True))
        jobs, skipped = split_already_ok(jobs, s, report)
        n = len(jobs)
        if log is not None:
            for j in skipped:
                log.append(("skip", j[0], "già a posto"))
        if not jobs:
            if no_criteria and skipped:
                return written, errors, "nessuna modifica richiesta: tutte già a posto (%d)" % len(skipped), None
            return written, errors, ("già a posto: %d" % len(skipped)) if skipped else "", None
    names = make_names(jobs, s) if plan is None else {}
    conflict = s.get("_conflict") if plan is None else None
    out_dirs = set()
    stato = ["Elaborazione"]

    def out_for(path, out_dir, ext):
        out_dirs.add(out_dir)
        return output_path(path, out_dir, s["suffix"], ext, used, names.get(path), conflict)

    def save(path, out_dir, ext, data):
        dest = out_for(path, out_dir, ext)
        write_file(dest, data)
        if log is not None:
            try:
                before = os.path.getsize(path)
            except OSError:
                before = 0
            log.append(("ok", path, dest, before, len(data)))

    def with_skipped(info):
        if skipped:
            return ("%s, già a posto: %d" % (info, len(skipped))) if info else "già a posto: %d" % len(skipped)
        return info

    def fail(path, e):
        errors.append("%s: %s" % (os.path.basename(path), friendly_error(e)))

    # --- nessun limite di peso: dimensioni (o originali) + formato e qualità scelti
    if not (s["per_file"] or s["total"]):
        report("max", n)
        for i, (path, out_dir) in enumerate(jobs, 1):
            stato[0] = "Elaborazione %d di %d (%s)" % (i, n, short_name(os.path.basename(path)))
            report("status", "Elaborazione %d di %d: %s" % (i, n, short_name(os.path.basename(path))))
            try:
                im, icc, src_fmt, _ = load_base(path, s)
                fmt = s["out_fmt"]
                if fmt == ORIGINAL:
                    fmt = src_fmt if src_fmt in OUT_BY_FMT else "PNG"
                data = encode(im, fmt, s["quality"], icc)
                if plan is not None:
                    plan[path] = (len(data), 1.0, s["quality"], fmt)
                else:
                    save(path, out_dir, OUT_BY_FMT[fmt][2], data)
                written += 1
                prog[0] = written
                report("out", common_dir(out_dirs))
            except Exception as e:
                fail(path, e)
            report("progress", i)
        return written, errors, with_skipped(""), None

    # --- con limiti di peso
    fmt = s["weight_fmt"]
    ext = OUT_BY_FMT[fmt][2]
    ladder = make_ladder(s["allow_shrink"])
    last = len(ladder) - 1
    no_shrink_hint = "" if s["allow_shrink"] else \
        " senza ridurre i pixel (attiva \"consenti di ridurre i pixel\" o aumenta il limite)"
    cache, cached = {}, [0]
    valid = list(jobs)

    def base_of(path, need):
        """Immagine di lavoro con risoluzione almeno pari alla scala richiesta (tenuta in memoria se possibile)."""
        b = cache.get(path)
        if b is not None and b[3] >= need * 0.999:
            return b
        if b is not None:
            cached[0] -= b[0].width * b[0].height * len(b[0].getbands())
            del cache[path]
        b = load_base(path, s, min(1.0, need * 1.25))  # un po' di margine per i tentativi successivi
        size = b[0].width * b[0].height * len(b[0].getbands())
        if cached[0] + size <= CACHE_LIMIT:
            cache[path] = b
            cached[0] += size
        return b

    def enc(path, idx):
        sc, q = ladder[idx]
        return encode_level(base_of(path, sc), sc, q, fmt, s.get("sharpen"))

    # 1) analisi rapida: su un'anteprima ridotta si misura quanto pesa ogni immagine alle varie qualità
    est = {}
    report("max", n)
    for i, job in enumerate(jobs, 1):
        path = job[0]
        report("status", "Analisi delle immagini: %d di %d: %s" % (i, n, short_name(os.path.basename(path))))
        try:
            w, h = target_size(path, s)
            ps = min(1.0, math.sqrt(PREVIEW_PIXELS / (w * h)))
            prev, icc, _, _ = load_base(path, s, ps)
            prev.info.pop("exif_out", None)  # i dati della foto non entrano nelle stime
            small = prev.resize((max(1, prev.width // 2), max(1, prev.height // 2)), LANCZOS)
            pix, pix_s = prev.width * prev.height, small.width * small.height
            probes = []
            for q in PROBE_QUALITIES:
                b = len(encode(prev, fmt, q, icc)) / pix
                b_s = len(encode(small, fmt, q, icc)) / pix_s
                # come cambia il peso per pixel al variare della risoluzione (le foto grandi si comprimono meglio)
                alpha = math.log(b / b_s) / math.log(pix / pix_s) if pix > pix_s and b_s > 0 else 0.0
                probes.append((q, b, min(0.05, max(-0.6, alpha))))
            est[path] = (w * h, pix, probes)
        except Exception as e:
            fail(path, e)
            valid.remove(job)
        report("progress", i)

    def predict(path, idx):
        """Peso stimato dell'immagine al livello idx."""
        sc, q = ladder[idx]
        full, pix, probes = est[path]
        for (q1, b1, a1), (q2, b2, a2) in zip(probes, probes[1:]):  # interpolazione fra le qualità misurate
            if q2 <= q <= q1:
                t = (q1 - q) / (q1 - q2) if q1 != q2 else 0
                bpp, alpha = b1 * (b2 / b1) ** t, a1 + (a2 - a1) * t
                break
        else:
            _, bpp, alpha = probes[0] if q > probes[0][0] else probes[-1]
        target = full * sc * sc
        return bpp * (target / pix) ** alpha * target

    def first_predicted(test):
        return next((i for i in range(last + 1) if test(i)), last)

    # 2) peso massimo per ogni immagine
    pf = {}
    if s["per_file"]:
        cap = s["max_kb"] * 1024
        report("max", len(valid))
        levels = []
        for i, job in enumerate(list(valid), 1):
            path, out_dir = job
            report("status", "Peso per immagine: %d di %d: %s" % (i, len(est), short_name(os.path.basename(path))))
            try:
                memo = {}

                def fits(idx, path=path, memo=memo):
                    if idx not in memo:
                        d = enc(path, idx)
                        memo[idx] = (len(d) <= cap, d)
                    return memo[idx][0]

                start = first_predicted(lambda k: predict(path, k) <= cap * SAFETY)
                ratio = 1.0
                for _ in range(2):  # correzione della stima con il peso reale
                    fits(start)
                    ratio = len(memo[start][1]) / predict(path, start)
                    new_start = first_predicted(lambda k: ratio * predict(path, k) <= cap)
                    if new_start == start:
                        break
                    start = new_start
                best = find_near(fits, start, last,
                                 lambda k: ratio * predict(path, k) <= cap * (1 + PLAUSIBLE))
                if best is None:
                    raise RuntimeError("impossibile scendere sotto %d KB%s" % (s["max_kb"], no_shrink_hint))
                pf[path] = best
                if not s["total"]:
                    if plan is not None:
                        plan[path] = (len(memo[best][1]), ladder[best][0], ladder[best][1], fmt)
                    else:
                        save(path, out_dir, ext, memo[best][1])
                    written += 1
                    prog[0] = written
                    levels.append(ladder[best])
                    report("out", common_dir(out_dirs))
            except Exception as e:
                fail(path, e)
                valid.remove(job)
            if not s["total"]:
                b = cache.pop(path, None)  # non serve più: libera memoria
                if b is not None:
                    cached[0] -= b[0].width * b[0].height * len(b[0].getbands())
            report("progress", i)
        if not s["total"]:
            cache.clear()
            if not levels:
                return written, errors, with_skipped(""), None
            return written, errors, with_skipped(describe_levels(levels)), min(q for _, q in levels)

    # 3) peso massimo totale: stesso livello per tutte (mai migliore di quello imposto dal peso per file)
    limit = s["total_bytes"]
    if not valid:
        return written, errors, "", None
    # le immagini più pesanti per prime: se un tentativo sfora, ce ne si accorge subito
    valid.sort(key=lambda j: -predict(j[0], 0))
    attempt = [0]
    results = {}
    calib = {}  # livello -> rapporto fra peso reale e peso stimato

    def try_global(L):
        attempt[0] += 1
        out, total, pred = [], 0, 0.0
        todo = list(valid)
        report("max", len(todo))
        for i, job in enumerate(todo, 1):
            path = job[0]
            report("status", "Compressione, tentativo %d: immagine %d di %d" % (attempt[0], i, len(todo)))
            idx = max(L, pf.get(path, 0))
            try:
                data = enc(path, idx)
            except Exception as e:
                fail(path, e)
                valid.remove(job)
                cache.pop(path, None)
                continue
            out.append((job, data, idx))
            total += len(data)
            pred += predict(path, idx)
            report("progress", i)
            if total > limit:
                calib[L] = total / pred
                return None  # già troppo: inutile proseguire con questo livello
        if pred:
            calib[L] = total / pred
        return out if out else None

    def fits_global(L):
        if L not in results:
            results[L] = try_global(L)
        return results[L] is not None

    def total_pred(L):
        return sum(predict(j[0], max(L, pf.get(j[0], 0))) for j in valid)

    # primo tentativo sulla stima, poi la stima viene corretta con il peso reale (due volte al massimo)
    start = first_predicted(lambda L: total_pred(L) <= limit * SAFETY)
    ratio = 1.0
    for _ in range(2):
        if not valid:
            break
        fits_global(start)
        ratio = calib.get(start, ratio)
        new_start = first_predicted(lambda L: ratio * total_pred(L) <= limit)
        if new_start == start:
            break
        start = new_start
    best_L = find_near(fits_global, start, last,
                       lambda L: ratio * total_pred(L) <= limit * (1 + PLAUSIBLE)) if valid else None
    best = results.get(best_L) if best_L is not None else None
    results.clear()
    cache.clear()

    if best is None:
        if valid:
            raise RuntimeError("Il peso totale di %s non si può raggiungere%s." % (fmt_size(limit), no_shrink_hint))
        return written, errors, "", None

    best = [r for r in best if r[0] in valid]  # esclude eventuali immagini fallite in tentativi successivi
    report("max", len(best))
    total = 0
    for i, ((path, out_dir), data, idx) in enumerate(best, 1):
        report("status", "Salvataggio %d di %d: %s" % (i, len(best), short_name(os.path.basename(path))))
        try:
            if plan is not None:
                plan[path] = (len(data), ladder[idx][0], ladder[idx][1], fmt)
            else:
                save(path, out_dir, ext, data)
            total += len(data)
            written += 1
            prog[0] = written
            report("out", common_dir(out_dirs))
        except Exception as e:
            fail(path, e)
        report("progress", i)

    levels = [ladder[idx] for _, _, idx in best]
    info = "totale %s su %s, %s" % (fmt_size(total), fmt_size(limit), describe_levels(levels))
    return written, errors, with_skipped(info), min(q for _, q in levels)


# --- anteprima della qualità

class Cancelled(BaseException):
    """Interrompe un calcolo lungo (viene lanciata dalla funzione di avanzamento)."""


PREVIEW_MAX_AREA = 36_000_000   # pixel massimi della cornice di controllo
LOSSY_SET = {f[1] for f in LOSSY_FORMATS}


def subset_settings(s, subset, sizes):
    """Impostazioni per elaborare solo alcune immagini: il peso totale viene ridotto in proporzione."""
    if not s["total"] or not subset:
        return s
    everything = sum(sizes.values()) or 1
    part = sum(sizes.get(p, 0) for p in subset)
    return dict(s, total_bytes=max(1024, int(s["total_bytes"] * part / everything)))


def compute_plan(paths, s, sizes, report=lambda kind, val: None):
    """Prova a secco: livello di compressione e peso di ogni immagine, senza salvare nulla.
    Restituisce (piano, errori)."""
    plan = {}
    _, errors, _, _ = process_all([(p, "") for p in paths], subset_settings(s, paths, sizes), report, plan)
    return plan, errors


def load_full(path, rotate=True):
    """Immagine originale a piena risoluzione, già raddrizzata, in RGB."""
    with Image.open(path) as im:
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        if rotate:
            im = ImageOps.exif_transpose(im)
        im.load()
    return flatten_on_white(normalize(im)).convert("RGB")


def render_result(path, s, entry):
    """Rifà il risultato di un'immagine al livello indicato dal piano: (immagine RGB, peso in byte)."""
    _, scale, quality, fmt = entry
    if s["per_file"] or s["total"]:
        base = load_base(path, s, min(1.0, scale * 1.25))
    else:
        base = load_base(path, s)
    data = encode_level(base, scale, quality, fmt, s.get("sharpen"))
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        res = flatten_on_white(normalize(im)).convert("RGB")
    return res, len(data)


def build_view(path, s, entry):
    """Originale, risultato e riquadro dell'originale che resta nel risultato."""
    orig = load_full(path, s.get("rotate", True))
    res, size = render_result(path, s, entry)
    box = _plan_dims(orig.width, orig.height, s)[2]
    return orig, res, box, size


def render_region(img, ox, oy, kx, ky, region, zx, zy, bg=None):
    """Disegna una porzione dell'originale (coordinate X0, Y0, X1, Y1 dell'originale) alla scala (zx, zy)
    schermo per pixel originale. img è l'immagine da mostrare: un suo pixel x corrisponde al punto
    ox + x / kx dell'originale. Le parti non coperte da img restano grigie."""
    X0, Y0, X1, Y1 = region
    bg = bg or canvas_rgb()
    out_w, out_h = max(1, round((X1 - X0) * zx)), max(1, round((Y1 - Y0) * zy))
    out = Image.new("RGB", (out_w, out_h), bg)
    ix0, iy0 = max(X0, ox), max(Y0, oy)
    ix1, iy1 = min(X1, ox + img.width / kx), min(Y1, oy + img.height / ky)
    if ix1 <= ix0 or iy1 <= iy0:
        return out
    box = ((ix0 - ox) * kx, (iy0 - oy) * ky, min(float(img.width), (ix1 - ox) * kx), min(float(img.height), (iy1 - oy) * ky))
    dx, dy = round((ix0 - X0) * zx), round((iy0 - Y0) * zy)
    dw, dh = max(1, round((ix1 - ix0) * zx)), max(1, round((iy1 - iy0) * zy))
    if all(abs(v - round(v)) < 1e-6 for v in box) and (round(box[2] - box[0]), round(box[3] - box[1])) == (dw, dh):
        piece = img.crop(tuple(round(v) for v in box))
    else:
        piece = img.resize((dw, dh), Image.BICUBIC, box=box)
    out.paste(piece, (dx, dy))
    return out


# --- ricerca delle immagini

def is_image(path):
    return os.path.splitext(path)[1].lower() in IMAGE_EXT_SET


def scan_folder(folder, recursive, exclude=None, stop=None):
    """Elenca le immagini di una cartella (ed eventualmente delle sottocartelle).
    exclude: cartella da saltare (di solito quella di destinazione)."""
    found = []
    for root, dirs, files in os.walk(folder):
        if stop and stop():
            raise Cancelled()
        dirs[:] = sorted(d for d in dirs
                         if not (exclude and os.path.normcase(os.path.abspath(os.path.join(root, d))) == exclude))
        found += [os.path.join(root, f) for f in sorted(files, key=str.lower) if is_image(f)]
        if not recursive:
            break
    return found


def default_folder_output(folder):
    folder = os.path.abspath(folder)
    return folder.rstrip("\\/") + "_ridimensionate"


def make_jobs(items, user_out, recursive, keep_tree, stop=None):
    """Dall'elenco (file e cartelle) ricava le coppie (immagine, cartella di destinazione), senza doppioni."""
    jobs, seen = [], set()

    def add(f, dest):
        key = os.path.normcase(os.path.abspath(f))
        if key not in seen:
            seen.add(key)
            jobs.append((f, dest))

    for it in items:
        if it["kind"] == "file":
            f = it["path"]
            add(f, user_out or os.path.join(os.path.dirname(f), "ridimensionate"))
            continue
        folder = os.path.abspath(it["path"])
        base = os.path.abspath(user_out) if user_out else default_folder_output(folder)
        keep = recursive and keep_tree
        for f in scan_folder(folder, recursive, os.path.normcase(base), stop):
            rel = os.path.relpath(os.path.dirname(f), folder)
            add(f, os.path.join(base, rel) if keep and rel != "." else base)
    return jobs


# --------------------------------------------------------------------------- interfaccia

def set_window_icon(root):
    """Icona dell'uccellino per la finestra principale e per tutte le altre finestre del programma."""
    try:
        if sys.platform == "win32":
            root.iconbitmap(default=resource_path("RidimensionaImmagini.ico"))
        else:
            root._icon_img = ImageTk.PhotoImage(Image.open(resource_path("icona.png")))
            root.iconphoto(True, root._icon_img)
    except Exception:
        pass


class App:
    def __init__(self, root):
        self.root = root
        set_window_icon(root)
        self.items = []  # elenco unico: ogni voce è un file ("file") o una cartella ("folder")
        self.last_out = None
        self.queue = queue.Queue()
        self.running = False
        self.busy = False                 # preparazione dell'elenco per l'anteprima
        self.locked = False               # elenco bloccato mentre il programma lavora
        self.stop_ev = threading.Event()
        self.bgq = queue.Queue()
        self.stopped_n = None
        self.conflict_choice = None
        self.run_log, self.run_errors, self.run_status, self.run_settings, self.run_started = [], [], "", {}, 0.0
        self.eta_on, self.eta_t0, self.eta_done, self.eta_max = False, 0.0, 0, 1
        self.list_buttons = []
        self.help_win = None
        self.changelog_win = None
        self.preview = None
        self._checking = False
        self.cfg = load_config()
        self.check_on_start = tk.BooleanVar(value=self.cfg.get("check_on_start", True))

        root.title("%s %s" % (APP_NAME, APP_VERSION))
        root.resizable(False, True)
        pad = {"padx": 10, "pady": 4}
        self.style = ttk.Style(root)
        self.orig_theme = self.style.theme_use()
        PALETTES["chiaro"]["bg"] = root.cget("bg")   # il tema chiaro resta quello di sistema, com'era prima
        self.theme_mode = tk.StringVar(value=self.cfg.get("tema", "auto") if self.cfg.get("tema") in ("auto", "chiaro", "scuro") else "auto")
        THEME["mode"] = self.resolved_theme()
        configure_styles(self.style, self.orig_theme)
        root.configure(bg=P("bg"))
        self.about_win = None
        self.stats = (0, 0)  # (numero immagini, peso complessivo) di tutto l'elenco

        # --- menu
        menubar = tk.Menu(root)
        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="Aggiungi immagini...", command=self.add_files)
        m_file.add_command(label="Aggiungi una cartella...", command=self.browse_folder)
        m_file.add_separator()
        m_file.add_command(label="Anteprima della qualità...", command=self.open_preview)
        m_file.add_command(label="Salva il rapporto dell'ultimo lavoro...", command=self.save_report)
        m_file.add_separator()
        m_file.add_command(label="Esci", command=self.on_close)
        menubar.add_cascade(label="File", menu=m_file)
        m_opt = tk.Menu(menubar, tearoff=0)
        m_opt.add_command(label="Opzioni avanzate...", command=self.show_advanced, accelerator="Ctrl+O")
        m_tema = tk.Menu(m_opt, tearoff=0)
        for label, val in (("Automatico (come Windows)", "auto"), ("Chiaro", "chiaro"), ("Scuro", "scuro")):
            m_tema.add_radiobutton(label=label, variable=self.theme_mode, value=val, command=self.apply_theme)
        m_opt.add_cascade(label="Tema", menu=m_tema)
        menubar.add_cascade(label="Opzioni", menu=m_opt)
        self.m_prof = tk.Menu(menubar, tearoff=0, postcommand=self.build_profile_menu)
        menubar.add_cascade(label="Profili", menu=self.m_prof)
        root.bind("<Control-o>", lambda e: self.show_advanced())
        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="Guida", accelerator="F1", command=self.show_help)
        m_help.add_command(label="Novità delle versioni...", command=self.show_changelog)
        m_help.add_separator()
        m_help.add_command(label="Crea pacchetto di installazione...", command=self.show_package)
        m_help.add_command(label="Controlla aggiornamenti...", command=lambda: self.check_updates(manual=True))
        m_help.add_checkbutton(label="Controlla gli aggiornamenti all'avvio", variable=self.check_on_start,
                               command=self.toggle_check_on_start)
        m_help.add_separator()
        m_help.add_command(label="Informazioni su %s" % APP_NAME, command=self.show_about)
        menubar.add_cascade(label="Aiuto", menu=m_help)
        root.config(menu=menubar)
        root.bind("<F1>", lambda e: self.show_help())

        self.profile = tk.StringVar()

        self.build_scroll_area()
        top = ttk.Frame(self.body, padding=(10, 6))
        top.grid(row=1, column=0, sticky="ew", padx=10, pady=(4, 4))
        hint = "trascinale qui o usa i pulsanti" if HAS_DND else "usa i pulsanti a destra"
        ttk.Label(top, text="Immagini e cartelle da elaborare (%s):" % hint).grid(row=0, column=0, columnspan=2, sticky="w")
        lf = ttk.Frame(top)
        lf.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        self.listbox = tk.Listbox(lf, width=72, height=5, selectmode=tk.EXTENDED, activestyle="none")
        sy = ttk.Scrollbar(lf, orient="vertical", command=self.listbox.yview)
        sx = ttk.Scrollbar(lf, orient="horizontal", command=self.listbox.xview)
        self.listbox.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.listbox.bind("<Delete>", lambda e: self.remove_selected())
        bf = ttk.Frame(top)
        bf.grid(row=1, column=1, sticky="n", padx=(10, 0), pady=(4, 0))
        for text, cmd in (("Aggiungi immagini...", self.add_files),
                          ("Aggiungi cartella...", self.browse_folder),
                          ("Rimuovi selezionate", self.remove_selected),
                          ("Svuota elenco", self.clear)):
            b = ttk.Button(bf, text=text, width=20, command=cmd)
            b.pack(pady=2, fill="x")
            self.list_buttons.append(b)
        of = ttk.Frame(top)
        of.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.recursive = tk.BooleanVar(value=True)
        self.chk_rec = ttk.Checkbutton(of, text="Includi le sottocartelle", variable=self.recursive,
                                       command=self.refresh_folders)
        self.chk_rec.pack(side="left")
        self.keep_tree = tk.BooleanVar(value=True)
        self.chk_tree = ttk.Checkbutton(of, text="Mantieni la struttura delle sottocartelle nella destinazione",
                                        variable=self.keep_tree)
        self.chk_tree.pack(side="left", padx=(20, 0))
        self.files_info = tk.StringVar(value="Nessuna immagine o cartella nell'elenco.")
        ttk.Label(top, textvariable=self.files_info, style="Summary.TLabel").grid(row=3, column=0, columnspan=2,
                                                                                  sticky="w", pady=(6, 0))
        if HAS_DND:
            self.listbox.drop_target_register(DND_FILES)
            self.listbox.dnd_bind("<<Drop>>", lambda e: self.add_paths(root.tk.splitlist(e.data)))

        # --- dimensioni in pixel
        gp = self.make_section(2, "Dimensioni in pixel", "pixel")
        self.resize = tk.BooleanVar(value=False)
        ttk.Radiobutton(gp, text="Mantieni le dimensioni originali", variable=self.resize, value=False,
                        command=self.update_state).grid(row=0, column=0, columnspan=6, sticky="w", **pad)
        ttk.Radiobutton(gp, text="Ridimensiona a:", variable=self.resize, value=True,
                        command=self.update_state).grid(row=1, column=0, sticky="w", **pad)

        self.width = tk.IntVar(value=1920)
        self.height = tk.IntVar(value=1080)
        self.px_widgets = []
        lbl = ttk.Label(gp, text="Larghezza:")
        lbl.grid(row=1, column=1, sticky="e", padx=(10, 4))
        sp_w = ttk.Spinbox(gp, from_=0, to=30000, increment=10, textvariable=self.width, width=7)
        sp_w.grid(row=1, column=2, sticky="w")
        lbl2 = ttk.Label(gp, text="Altezza:")
        lbl2.grid(row=1, column=3, sticky="e", padx=(14, 4))
        sp_h = ttk.Spinbox(gp, from_=0, to=30000, increment=10, textvariable=self.height, width=7)
        sp_h.grid(row=1, column=4, sticky="w")
        lbl3 = ttk.Label(gp, text="px  (0 = calcolata in automatico)")
        lbl3.grid(row=1, column=5, sticky="w", padx=8)

        self.modes = ["Adatta entro le dimensioni (mantiene le proporzioni)",
                      "Riempi e ritaglia al centro (dimensioni esatte)",
                      "Deforma alle dimensioni esatte"]
        self.mode = tk.StringVar(value=self.modes[0])
        lbl4 = ttk.Label(gp, text="Modalità:")
        lbl4.grid(row=2, column=1, sticky="e", padx=(10, 4), pady=(4, 8))
        self.cmb_mode = ttk.Combobox(gp, textvariable=self.mode, values=self.modes, state="readonly", width=46)
        self.cmb_mode.grid(row=2, column=2, columnspan=4, sticky="w", pady=(4, 8))
        self.cmb_mode.bind("<<ComboboxSelected>>", lambda e: self.update_state())
        self.no_upscale = tk.BooleanVar(value=True)
        self.px_widgets = [lbl, sp_w, lbl2, sp_h, lbl3, lbl4]
        self.rotate = tk.BooleanVar(value=True)
        self.sharpen_on = tk.BooleanVar(value=True)
        self.sharpen_level = tk.StringVar(value="Leggera")

        # --- peso dei file
        gw = self.make_section(3, "Peso dei file", "peso")
        gwi = ttk.Frame(gw)
        gwi.pack(anchor="w")
        self.per_file = tk.BooleanVar(value=False)
        self.total = tk.BooleanVar(value=False)
        self.allow_shrink = tk.BooleanVar(value=False)
        self.max_kb = tk.IntVar(value=500)
        self.total_mb = tk.StringVar(value="20")

        ttk.Checkbutton(gwi, text="Peso massimo per ogni immagine:", variable=self.per_file,
                        command=self.update_state).grid(row=0, column=0, sticky="w", **pad)
        self.spin_kb = ttk.Spinbox(gwi, from_=5, to=1000000, increment=50, textvariable=self.max_kb, width=8)
        self.spin_kb.grid(row=0, column=1, sticky="w")
        self.clamp_spin(self.spin_kb, self.max_kb, 5, 1000000, integer=True)
        ttk.Label(gwi, text="KB").grid(row=0, column=2, sticky="w", padx=6)

        ttk.Checkbutton(gwi, text="Peso massimo totale di tutte le immagini:", variable=self.total,
                        command=self.update_state).grid(row=1, column=0, sticky="w", **pad)
        self.spin_mb = ttk.Spinbox(gwi, from_=1, to=100000, increment=1, textvariable=self.total_mb, width=8)
        self.spin_mb.grid(row=1, column=1, sticky="w")
        self.clamp_spin(self.spin_mb, self.total_mb, 0.1, 100000)
        self.mb_hint = tk.StringVar(value="MB  (somma di tutte le nuove immagini)")
        ttk.Label(gwi, textvariable=self.mb_hint).grid(row=1, column=2, sticky="w", padx=6)

        self.chk_shrink = ttk.Checkbutton(gwi, text="Se la qualità non basta, consenti di ridurre i pixel",
                                          variable=self.allow_shrink, command=self.update_state)
        self.chk_shrink.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
        self.weight_hint = tk.StringVar()
        ttk.Label(gw, textvariable=self.weight_hint, style="Muted.TLabel", wraplength=760, justify="left").pack(
            anchor="w", padx=10, pady=(0, 8))

        # --- salvataggio
        go = self.make_section(4, "Salvataggio", "salva")
        self.fmt_pixel_values = [ORIGINAL] + [f[0] for f in OUT_FORMATS]
        self.fmt_weight_values = [f[0] for f in LOSSY_FORMATS]
        self.fmt_pixel = ORIGINAL
        self.fmt_weight = self.fmt_weight_values[0]
        self.format = tk.StringVar(value=ORIGINAL)
        ttk.Label(go, text="Formato:").grid(row=0, column=0, sticky="w", **pad)
        self.cmb_format = ttk.Combobox(go, textvariable=self.format, state="readonly", width=18)
        self.cmb_format.grid(row=0, column=1, sticky="w")
        self.cmb_format.bind("<<ComboboxSelected>>", lambda e: self.remember_format())
        self.quality = tk.IntVar(value=90)
        self.lbl_q = ttk.Label(go, text="Qualità:")
        self.lbl_q.grid(row=0, column=2, sticky="e", **pad)
        self.spin_q = ttk.Spinbox(go, from_=1, to=100, textvariable=self.quality, width=5)
        self.spin_q.grid(row=0, column=3, sticky="w")
        self.clamp_spin(self.spin_q, self.quality, 1, 100, integer=True)
        self.q_hint = tk.StringVar()
        self.lbl_qhint = ttk.Label(go, textvariable=self.q_hint, style="Muted.TLabel")
        self.lbl_qhint.grid(row=0, column=4, sticky="w", **pad)

        self.out_dir = tk.StringVar()
        ttk.Label(go, text="Cartella:").grid(row=1, column=0, sticky="w", **pad)
        of = ttk.Frame(go)
        of.grid(row=1, column=1, columnspan=5, sticky="w")
        ttk.Entry(of, textvariable=self.out_dir, width=62).pack(side="left")
        ttk.Button(of, text="Sfoglia...", command=self.browse_out).pack(side="left", padx=10)
        self.out_hint = tk.StringVar()
        ttk.Label(go, textvariable=self.out_hint, style="Muted.TLabel", wraplength=700, justify="left").grid(
            row=2, column=1, columnspan=5, sticky="w")

        self.suffix = tk.StringVar(value="_ridimensionata")
        self.name_mode = tk.StringVar(value="suffix")
        self.new_name = tk.StringVar(value="foto_")
        self.name_example = tk.StringVar()
        self._ex_cache = {}
        self.strip_data = tk.BooleanVar(value=True)
        self.strip_gps = tk.BooleanVar(value=True)
        self.skip_ok = tk.BooleanVar(value=False)
        self.build_advanced()

        # --- avanzamento e comandi
        self.adv_text = tk.StringVar()
        self.lbl_adv = ttk.Label(root, textvariable=self.adv_text, anchor="w", width=1)
        self.lbl_adv.grid(row=4, column=0, sticky="ew", padx=12, pady=(6, 0))
        self.progress = ttk.Progressbar(root, mode="determinate")
        self.progress.grid(row=5, column=0, sticky="ew", padx=10, pady=(10, 2))
        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(root, textvariable=self.status, width=1, anchor="w").grid(row=6, column=0, sticky="ew", padx=10)  # width=1: il testo non allarga mai la finestra

        cf = ttk.Frame(root)
        cf.grid(row=7, column=0, sticky="w", padx=10, pady=(6, 12))
        self.btn_start = ttk.Button(cf, text="Ridimensiona", width=22, command=self.start)
        self.btn_start.pack(side="left")
        self.btn_preview = ttk.Button(cf, text="Anteprima della qualità...", width=26, command=self.open_preview)
        self.btn_preview.pack(side="left", padx=8)
        self.btn_open = ttk.Button(cf, text="Apri cartella di uscita", width=24, command=self.open_out, state="disabled")
        self.btn_open.pack(side="left")
        self.btn_stop = tk.Button(cf, text="Ferma", width=14, relief="flat", bd=1, font=("Segoe UI", 9, "bold"),
                                  command=self.stop, cursor="hand2")
        self.btn_stop.pack(side="left", padx=(8, 0), ipady=2)
        self.set_stop_button(False)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.bg_poll)

        self.suffix.trace_add("write", lambda *a: self.update_name_example())
        self.new_name.trace_add("write", lambda *a: self.update_state())
        recolor_tree(root)
        if THEME["mode"] == "scuro":
            root.after(50, lambda: set_titlebar(root, True))
        root.after(3000, self.theme_poll)
        self.refresh_profiles()
        self.apply_prefs(load_config().get("ultime"))
        self.update_state()
        self.out_hint.set("Se vuota: accanto a ogni cartella ne nasce una nuova (nome + '_ridimensionate'); "
                          "le immagini singole vanno nella sottocartella 'ridimensionate'.")
        self.update_info()
        if SKIP_STARTUP_CHECK:
            pass
        elif self.cfg.get("updated_from"):
            root.after(600, self.confirm_update)
        elif self.check_on_start.get():
            root.after(2000, lambda: self.check_updates(manual=False))

    def confirm_update(self):
        """Alla prima apertura dopo un aggiornamento conferma che la sostituzione è riuscita."""
        old = self.cfg.pop("updated_from", "")
        save_config(self.cfg)
        if not old:
            return
        if parse_version(old) < parse_version(APP_VERSION):
            self.status.set("Aggiornato alla versione %s." % APP_VERSION)
            if messagebox.askyesno(APP_NAME, "Aggiornamento completato: dalla versione %s alla %s.\n\n"
                                             "Vuoi vedere le novità?" % (old, APP_VERSION)):
                self.show_changelog()
        else:
            messagebox.showwarning(APP_NAME, "L'aggiornamento non sembra riuscito: è ancora aperta la versione %s.\n\n"
                                             "Puoi scaricare la versione più recente dalla pagina che si aprirà ora "
                                             "e sostituire a mano il file." % APP_VERSION)
            webbrowser.open(RELEASES_URL + "/latest")

    # --- sezioni con barra laterale colorata
    def resolved_theme(self):
        m = self.theme_mode.get()
        if m == "auto":
            return "scuro" if windows_uses_dark() else "chiaro"
        return m

    def apply_theme(self, save=True):
        """Applica il tema scelto a tutte le finestre aperte, senza riavviare."""
        THEME["mode"] = self.resolved_theme()
        if save:
            self.cfg["tema"] = self.theme_mode.get()
            save_config(self.cfg)
        if self.about_win is not None:
            try:
                self.about_win.destroy()
            except Exception:
                pass
            self.about_win = None
        configure_styles(self.style, self.orig_theme)
        recolor_tree(self.root)
        self.update_info()
        self.set_stop_button(self.running or self.busy)
        self.update_name_example()
        self.update_state()
        dark = THEME["mode"] == "scuro"
        set_titlebar(self.root, dark)
        for w in self.root.winfo_children():
            if isinstance(w, tk.Toplevel):
                set_titlebar(w, dark)

    def theme_poll(self):
        """Con "Automatico" segue il cambio di tema di Windows mentre il programma è aperto."""
        try:
            if self.theme_mode.get() == "auto" and self.resolved_theme() != THEME["mode"]:
                self.apply_theme(save=False)
        except Exception:
            pass
        self.root.after(3000, self.theme_poll)

    def build_scroll_area(self):
        """La parte centrale (elenco e sezioni) sta in un'area scorrevole: se lo schermo è basso compare la barra."""
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self.sc = tk.Canvas(root, highlightthickness=0, bd=0, width=10, height=10)
        self.sc.grid(row=1, column=0, sticky="nsew")
        self.sbar = ttk.Scrollbar(root, orient="vertical", command=self.sc.yview)
        self.sbar.grid(row=1, column=1, sticky="ns")
        self.sc.configure(yscrollcommand=self.sbar.set)
        self.body = ttk.Frame(self.sc)
        self.sc_win = self.sc.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self.fit_body)
        self.sc.bind("<Configure>", self.fit_body)
        root.bind_all("<MouseWheel>", self.wheel_scroll, add="+")
        root.bind_all("<Button-4>", self.wheel_scroll, add="+")
        root.bind_all("<Button-5>", self.wheel_scroll, add="+")
        self.scroll_needed = False

    def fit_body(self, e=None):
        bw, bh = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        self.sc.itemconfigure(self.sc_win, width=max(bw, self.sc.winfo_width()))
        self.sc.configure(scrollregion=(0, 0, bw, bh))
        if self.sc.winfo_width() != bw:
            self.sc.configure(width=bw)
        # altezza voluta: quella del contenuto, ma lasciando posto a barra dei titoli, comandi e barra delle applicazioni
        room = max(240, self.root.winfo_screenheight() - 240)
        want = min(bh, room)
        if not getattr(self, "_h_user", False) and abs(self.sc.winfo_reqheight() - want) > 1:
            self.sc.configure(height=want)
        self.scroll_needed = bh > self.sc.winfo_height() + 1
        if self.scroll_needed:
            self.sbar.grid()
        else:
            self.sbar.grid_remove()
            self.sc.yview_moveto(0)

    def wheel_scroll(self, e):
        if not self.scroll_needed:
            return
        try:
            w = e.widget
            if w.winfo_toplevel() is not self.root or isinstance(w, (tk.Listbox, tk.Text, ttk.Combobox)):
                return
        except Exception:
            return
        d = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.sc.yview_scroll(d * 2, "units")

    def make_section(self, row, title, key):
        """Crea una sezione con la barra colorata a sinistra e restituisce il contenitore dei controlli."""
        outer = ttk.Frame(self.body)
        outer.grid(row=row, column=0, sticky="ew", padx=10, pady=2)
        bar = tk.Frame(outer, bg=P(key), width=7)
        bar._role, bar._key = "bar", key
        bar.pack(side="left", fill="y", pady=(8, 0))
        lf = ttk.LabelFrame(outer, text=title)
        lf.pack(side="left", fill="both", expand=True)
        return lf

    # --- guida e informazioni
    def show_help(self):
        if self.help_win is not None and self.help_win.winfo_exists():
            self.help_win.deiconify()
            self.help_win.lift()
            return
        win, txt, buttons = make_text_window(self.root, "Guida - %s %s" % (APP_NAME, APP_VERSION), "720x620")
        self.help_win = win
        txt.insert("end", "%s %s\n" % (APP_NAME, APP_VERSION), "title")
        insert_markup(txt, HELP_TEXT + "\n# Estensioni riconosciute in questa versione")
        txt.insert("end", "  ".join(IMAGE_EXT) + "\n", "small")
        txt.configure(state="disabled")
        ttk.Button(buttons, text="Chiudi", command=win.destroy).pack(side="right")
        txt.focus_set()

    def show_package(self, source=None):
        """Aiuto > Crea pacchetto di installazione: uno zip con il programma, INSTALLA.bat e le istruzioni, per
        installarlo su un altro PC. Solo i file del programma: i dati personali stanno altrove e non vengono presi."""
        source = source or package_source()
        if source is None:
            messagebox.showinfo("Crea pacchetto di installazione",
                                "Questa funzione è disponibile nel programma installato (RidimensionaImmagini.exe).",
                                parent=self.root)
            return
        if getattr(self, "pkg_busy", False):
            return
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        folder = desk if os.path.isdir(desk) else os.path.expanduser("~")
        dest = filedialog.asksaveasfilename(parent=self.root, title="Salva il pacchetto di installazione",
                                            defaultextension=".zip", filetypes=[("Archivio ZIP", "*.zip")],
                                            initialdir=folder, initialfile=package_default_name())
        if not dest:
            return
        self.make_package(os.path.normpath(dest), source)

    def make_package(self, dest, source):
        """Crea lo zip in secondo piano (il programma resta utilizzabile); alla fine dice dov'è e che cosa contiene."""
        if not dest.lower().endswith(".zip"):
            dest += ".zip"
        if not os.path.isdir(os.path.dirname(dest) or "."):
            messagebox.showerror("Crea pacchetto di installazione", "La cartella di destinazione non esiste.",
                                 parent=self.root)
            return
        self.pkg_busy = True
        self.pkg_dest = dest
        q = queue.Queue()
        updates_on = bool(self.cfg.get("check_on_start", True))
        shown = self.status.get() if not self.running else None
        if shown is not None:
            self.status.set("Creo il pacchetto di installazione...")

        def work():
            try:
                make_install_package(dest, source, updates_on, progress=lambda f: q.put(("p", f)))
                q.put(("ok", None))
            except Exception as e:
                q.put(("err", e))
        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                while True:
                    kind, val = q.get_nowait()
                    if kind == "p":
                        if shown is not None:
                            self.status.set("Creo il pacchetto di installazione... %d%%" % int(val * 100))
                        continue
                    self.pkg_busy = False
                    if shown is not None and not self.running:
                        self.status.set(shown)
                    if kind == "ok":
                        mb = os.path.getsize(dest) / (1024.0 * 1024.0)
                        self.pkg_result = ("ok", dest)
                        if getattr(self, "pkg_quiet", False):
                            return
                        if messagebox.askyesno(
                                "Crea pacchetto di installazione",
                                "Pacchetto creato (%.1f MB):\n%s\n\nDentro ci sono la cartella del programma, INSTALLA.bat e "
                                "\"%s\".\nCopia lo ZIP sull'altro PC, estrailo e fai doppio clic su INSTALLA.bat.\n\n"
                                "Vuoi aprire la cartella?" % (mb, dest, PKG_ZIP_INSTRUCTIONS), parent=self.root):
                            try:
                                if os.name == "nt":
                                    subprocess.Popen(["explorer", "/select,", os.path.normpath(dest)])
                                else:
                                    webbrowser.open(os.path.dirname(dest))
                            except Exception:
                                pass
                    else:
                        self.pkg_result = ("err", str(val))
                        if not getattr(self, "pkg_quiet", False):
                            messagebox.showerror("Crea pacchetto di installazione",
                                                 "Non sono riuscito a creare il pacchetto: %s" % val, parent=self.root)
                    return
            except queue.Empty:
                pass
            self.root.after(100, poll)
        poll()

    def show_changelog(self):
        if self.changelog_win is not None and self.changelog_win.winfo_exists():
            self.changelog_win.deiconify()
            self.changelog_win.lift()
            return
        win, txt, buttons = make_text_window(self.root, "Novità delle versioni - %s" % APP_NAME, "680x560")
        self.changelog_win = win
        txt.insert("end", "Novità delle versioni\n", "title")
        txt.insert("end", "Versione in uso: %s\n" % APP_VERSION, "small")
        insert_markup(txt, CHANGELOG)
        txt.configure(state="disabled")
        ttk.Button(buttons, text="Controlla aggiornamenti",
                   command=lambda: self.check_updates(manual=True)).pack(side="left")
        ttk.Button(buttons, text="Tutte le versioni su GitHub",
                   command=lambda: webbrowser.open(RELEASES_URL)).pack(side="left", padx=8)
        ttk.Button(buttons, text="Chiudi", command=win.destroy).pack(side="right")

    # --- aggiornamenti
    def toggle_check_on_start(self):
        self.cfg["check_on_start"] = bool(self.check_on_start.get())
        save_config(self.cfg)

    def clamp_spin(self, spin, var, lo, hi, integer=False):
        """Impedisce che il valore scenda sotto il minimo (mai 0) o superi il massimo:
        controlla dopo ogni clic sulle frecce, a fine digitazione e quando si esce dal campo."""
        def fix(event=None):
            try:
                v = float(str(var.get()).strip().replace(",", "."))
            except ValueError:
                return
            w = min(max(v, lo), hi)
            if w != v:
                var.set(str(int(w)) if integer or w == int(w) else str(w))
        spin.configure(command=fix)
        for ev in ("<FocusOut>", "<Return>", "<ButtonRelease-1>"):
            spin.bind(ev, fix, add="+")

    def check_updates(self, manual=True):
        """Controlla su GitHub se c'è una versione più recente (in un thread separato)."""
        if self._checking:
            return
        self._checking = True
        state = {}

        def work():
            try:
                state["newer"] = newer_releases()
                state["latest"] = latest_release()
            except Exception as e:
                state["error"] = e

        threading.Thread(target=work, daemon=True).start()
        if manual and not self.running:
            self.status.set("Controllo degli aggiornamenti in corso...")

        def wait():
            if "newer" not in state and "error" not in state:
                self.root.after(200, wait)
                return
            self._checking = False
            if manual and not self.running:
                self.status.set("Pronto.")
            if "error" in state:
                if manual:
                    if isinstance(state["error"], NoReleases):
                        messagebox.showinfo(APP_NAME, "Su GitHub non è ancora stata pubblicata nessuna versione.")
                    elif messagebox.askyesno(APP_NAME, "Non è stato possibile controllare gli aggiornamenti.\n\n%s\n\n"
                                                       "Vuoi aprire la pagina delle versioni nel browser per "
                                                       "controllare a mano?" % describe_net_error(state["error"])):
                        webbrowser.open(RELEASES_URL)
                return
            newer = state["newer"]
            if not newer:
                latest = state.get("latest")
                if (IS_PACKAGED and sys.platform == "win32" and latest and latest.get("setup") and not is_installed()
                        and (manual or not self.cfg.get("install_declined"))):
                    if manual:
                        self.cfg.pop("install_declined", None)
                    self.offer_installation(latest)
                elif manual:
                    messagebox.showinfo(APP_NAME, "Hai già la versione più recente (%s)." % APP_VERSION)
                return
            if not manual and parse_version(self.cfg.get("skip_version", "")) >= newer[0]["version"]:
                return  # l'utente ha scelto di saltare questa versione
            self.show_update_dialog(newer)

        wait()

    def show_update_dialog(self, newer):
        latest = newer[0]
        win, txt, buttons = make_text_window(self.root, "Aggiornamento disponibile - %s" % APP_NAME, "640x480")
        win.transient(self.root)
        txt.insert("end", "È disponibile la versione %s\n" % latest["label"], "title")
        txt.insert("end", "Tu hai la versione %s. Ecco le novità:\n" % APP_VERSION, "small")
        for rel in newer:
            notes = rel["notes"].strip() or "Le novità di questa versione sono descritte nella sua pagina su GitHub."
            if not notes.lstrip().startswith("#"):
                notes = "## %s%s\n%s" % (rel["label"], " - " + rel["date"] if rel["date"] else "", notes)
            insert_markup(txt, notes)
        txt.configure(state="disabled")

        can_install = IS_PACKAGED and sys.platform == "win32" and (latest.get("setup") or latest["exe"])
        if can_install:
            ttk.Button(buttons, text="Aggiorna ora",
                       command=lambda: (win.destroy(), self.install_update(latest))).pack(side="left")
        else:
            ttk.Button(buttons, text="Apri la pagina di download",
                       command=lambda: (win.destroy(), webbrowser.open(latest["url"]))).pack(side="left")

        def skip():
            self.cfg["skip_version"] = latest["label"]
            save_config(self.cfg)
            win.destroy()

        ttk.Button(buttons, text="Più tardi", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Salta questa versione", command=skip).pack(side="right", padx=8)

    def install_update(self, rel):
        """Scarica il nuovo programma, controlla l'impronta e lo installa."""
        if self.running:
            messagebox.showinfo(APP_NAME, "Attendi la fine dell'elaborazione in corso, poi riprova "
                                          "da \"Aiuto\" > \"Controlla aggiornamenti\".")
            return
        if rel.get("setup"):
            self.install_via_setup(rel)
            return
        exe = program_path()
        folder = os.path.dirname(exe)
        in_place = can_write(folder)
        if not in_place:  # cartella protetta (es. Programmi): si scarica nella cartella Download
            folder = os.path.join(os.path.expanduser("~"), "Downloads")
            os.makedirs(folder, exist_ok=True)
        new_exe = os.path.join(folder, "RidimensionaImmagini_%s.exe" % rel["label"].replace(" ", "_"))
        part = new_exe + ".download"

        win = tk.Toplevel(self.root)
        win.title("Aggiornamento - %s" % APP_NAME)
        win.resizable(False, False)
        win.transient(self.root)
        body = ttk.Frame(win, padding=20)
        body.pack()
        msg = tk.StringVar(value="Download della versione %s in corso..." % rel["label"])
        ttk.Label(body, textvariable=msg, width=60).pack(anchor="w")
        bar = ttk.Progressbar(body, mode="determinate", length=420, maximum=max(1, rel["exe_size"]))
        bar.pack(pady=10)
        win.protocol("WM_DELETE_WINDOW", lambda: None)  # non si chiude durante il download
        state = {"done": 0}

        def work():
            try:
                digest = download_file(rel["exe"], part, lambda d, tot: state.update(done=d, total=tot))
                if rel["sha"]:
                    with _http_open(rel["sha"], accept="application/octet-stream") as r:
                        expected = r.read().decode("utf-8", "replace").split()[0].strip().lower()
                    if expected != digest:
                        raise RuntimeError("il file scaricato non corrisponde a quello pubblicato (impronta diversa)")
                os.replace(part, new_exe)
                state["ok"] = True
            except Exception as e:
                net = isinstance(e, (urllib.error.URLError, OSError)) and not isinstance(e, FileNotFoundError)
                state["error"] = describe_net_error(e).rstrip(".") if net else friendly_error(e)
                try:
                    os.remove(part)
                except OSError:
                    pass

        threading.Thread(target=work, daemon=True).start()

        def wait():
            bar.configure(maximum=max(1, state.get("total") or rel["exe_size"] or 1), value=state["done"])
            msg.set("Download della versione %s: %s" % (rel["label"], fmt_size(state["done"])))
            if "ok" not in state and "error" not in state:
                self.root.after(150, wait)
                return
            win.destroy()
            if "error" in state:
                messagebox.showwarning(APP_NAME, "Aggiornamento non riuscito: %s.\n\nPuoi scaricare la nuova "
                                                 "versione dalla pagina che si aprirà ora." % state["error"])
                webbrowser.open(rel["url"])
                return
            if not in_place:
                messagebox.showinfo(APP_NAME, "La nuova versione è stata scaricata nella cartella Download:\n%s\n\n"
                                              "La cartella in cui si trova il programma è protetta: chiudi il "
                                              "programma e sostituisci a mano il vecchio file con quello nuovo."
                                    % new_exe)
                subprocess.Popen(["explorer", "/select,", new_exe])
                return
            if messagebox.askokcancel(APP_NAME, "Versione %s scaricata.\n\nIl programma ora si chiude, si "
                                                "aggiorna e si riapre da solo." % rel["label"]):
                self.cfg["updated_from"] = APP_VERSION  # per confermare l'aggiornamento alla riapertura
                save_config(self.cfg)
                launch_replacement(new_exe, exe)
                self.root.destroy()

        wait()

    def install_via_setup(self, rel):
        """Scarica il Setup della nuova versione, ne controlla l'impronta e lo avvia: il programma si chiude,
        i file vengono sostituiti e il programma si riapre da solo."""
        setup = os.path.join(tempfile.gettempdir(), "RidimensionaImmagini_Setup_%s.exe" % rel["label"].replace(" ", "_"))
        part = setup + ".download"
        migrating = not is_installed()
        win = tk.Toplevel(self.root)
        win.title("Aggiornamento - %s" % APP_NAME)
        win.resizable(False, False)
        win.transient(self.root)
        body = ttk.Frame(win, padding=20)
        body.pack()
        msg = tk.StringVar(value="Download della versione %s in corso..." % rel["label"])
        ttk.Label(body, textvariable=msg, width=60).pack(anchor="w")
        bar = ttk.Progressbar(body, mode="determinate", length=420, maximum=max(1, rel.get("setup_size", 0)))
        bar.pack(pady=10)
        win.protocol("WM_DELETE_WINDOW", lambda: None)
        state = {"done": 0}

        def work():
            try:
                digest = download_file(rel["setup"], part, lambda d, tot: state.update(done=d, total=tot))
                if rel.get("setup_sha"):
                    with _http_open(rel["setup_sha"], accept="application/octet-stream") as r:
                        expected = r.read().decode("utf-8", "replace").split()[0].strip().lower()
                    if expected != digest:
                        raise RuntimeError("il file scaricato non corrisponde a quello pubblicato (impronta diversa)")
                os.replace(part, setup)
                state["ok"] = True
            except Exception as e:
                net = isinstance(e, (urllib.error.URLError, OSError)) and not isinstance(e, FileNotFoundError)
                state["error"] = describe_net_error(e).rstrip(".") if net else friendly_error(e)
                try:
                    os.remove(part)
                except OSError:
                    pass

        threading.Thread(target=work, daemon=True).start()

        def wait():
            bar.configure(maximum=max(1, state.get("total") or rel.get("setup_size") or 1), value=state["done"])
            msg.set("Download della versione %s: %s" % (rel["label"], fmt_size(state["done"])))
            if "ok" not in state and "error" not in state:
                self.root.after(150, wait)
                return
            win.destroy()
            if "error" in state:
                messagebox.showwarning(APP_NAME, "Aggiornamento non riuscito: %s.\n\nPuoi scaricare la nuova "
                                                 "versione dalla pagina che si aprirà ora." % state["error"])
                webbrowser.open(rel["url"])
                return
            text = ("Versione %s scaricata.\n\nIl programma ora si chiude, viene installato e si riapre da solo." %
                    rel["label"])
            if migrating:
                text += ("\n\nÈ la nuova versione con installazione: parte più in fretta e compare nel menu Start. "
                         "Il file .exe che usi adesso non serve più e puoi eliminarlo.")
            if messagebox.askokcancel(APP_NAME, text):
                self.cfg["updated_from"] = APP_VERSION
                save_config(self.cfg)
                try:
                    launch_setup(setup)
                except OSError as e:
                    messagebox.showwarning(APP_NAME, "Non è stato possibile avviare l'installazione: %s" % e)
                    return
                self.root.destroy()

        wait()

    def offer_installation(self, latest):
        """Una sola volta, a chi usa ancora l'exe singolo: propone il passaggio alla versione installata."""
        if self.cfg.get("install_declined"):
            return
        if messagebox.askyesno(APP_NAME, "Ora il programma si può installare sul computer: si apre più in fretta, "
                                         "compare nel menu Start e si aggiorna da solo come adesso.\n\n"
                                         "Vuoi installare la versione %s?\n\nSe rispondi No non lo chiederò più "
                                         "(puoi sempre farlo da \"Aiuto\" > \"Controlla aggiornamenti\")." % latest["label"]):
            self.install_update(latest)
        else:
            self.cfg["install_declined"] = True
            save_config(self.cfg)

    def show_about(self):
        win = tk.Toplevel(self.root)
        self.about_win = win
        win.title("Informazioni su %s" % APP_NAME)
        win.resizable(False, False)
        win.transient(self.root)
        win.configure(bg=info_rgb_hex(INFO_PAPER))
        sc = info_scale(win)
        art = build_info_art(sc)
        ib = InfoBird(sc)
        W, H = art["size"]
        cv = tk.Canvas(win, width=W, height=H, bg=info_rgb_hex(INFO_PAPER), highlightthickness=0, bd=0)
        cv.pack()
        keep = {}                              # le immagini restano vive finché la finestra è aperta
        keep["base"] = ImageTk.PhotoImage(art["base"], master=win)
        cv.create_image(0, 0, image=keep["base"], anchor="nw")
        patch = cv.create_image(0, 0, anchor="nw")
        rest_feet = (INFO_REST_CENTER[0] + (INFO_FEET[0] - 110) * INFO_S_REST,
                     INFO_REST_CENTER[1] + (INFO_FEET[1] - 110) * INFO_S_REST)
        # i posatoi: le zampe stanno sul bordo superiore delle lettere
        drop = 9 * INFO_S_FLY * sc
        bird = Bird(None, [(x0, x1, y - drop) for x0, x1, y in art["perches"]], (W, H), scale=sc)
        st = {"mode": "asleep", "u": 0.0, "last": time.perf_counter(), "clicks": [], "jolt": -9.0, "lead": 1.0,
              "rect": None, "phase": 0.0, "dirty": True, "pose": None, "from": None}
        self.about_state = st                  # per l'autoprova
        self.about_bird = bird
        self.about_art = ib

        def rest_pose():
            return dict(ax=INFO_REST_CENTER[0] * sc, ay=INFO_REST_CENTER[1] * sc, pivot=INFO_PIVOT, S=INFO_S_REST,
                        rot=0.0, fx=1.0, squash=1.0, o=0.0, flap=0.0, retr=0.0, blink=0, w=0.0)

        def line_weight(S):
            return max(0.0, min(1.0, (INFO_S_REST - S) / (INFO_S_REST - INFO_S_FLY)))

        def bird_pose():
            """Il passero mosso da Bird: i piedi sono nel punto (x, y), il disegno è più piccolo."""
            o = max(0.0, min(1.0, 1.0 - bird.fold))
            return dict(ax=bird.x, ay=bird.y + bird.bob, pivot=INFO_FEET, S=INFO_S_FLY, rot=0.75 * math.degrees(bird.pitch),
                        fx=-bird.face, squash=bird.squash, o=o, flap=9 + 36 * math.sin(bird.phase),
                        retr=max(0.0, min(1.0, 1.0 - bird.legs)), blink=bird.blink, w=1.0)

        def center_of(pose):
            """Il centro del disegno (perno 110, 110) di una posa di Bird, in pixel dello schermo."""
            fxv = pose["fx"]
            return (pose["ax"] + (110 - INFO_FEET[0]) * fxv * INFO_S_FLY * sc, pose["ay"] + (110 - INFO_FEET[1]) * INFO_S_FLY * sc)

        def morph_pose(u, kind):
            """Risveglio (kind='wake') o ritorno (kind='back') alla tavola: il passero si muove 'a copione'."""
            rc = (INFO_REST_CENTER[0] * sc, INFO_REST_CENTER[1] * sc)
            if kind == "wake":
                g = info_smooth((u - 0.45) / 1.35)
                tx, ty = INFO_WAKE_TO[0] * sc, INFO_WAKE_TO[1] * sc
                cx, cy = rc[0] + (tx - rc[0]) * g, rc[1] + (ty - rc[1]) * g - 44 * math.sin(math.pi * g) * sc
                S = INFO_S_REST + (INFO_S_FLY - INFO_S_REST) * g
                rot = 14.0 * math.sin(math.pi * g)
                o = retr = info_smooth((u - 0.55) / 1.0)
                f = 1.2 + 3.6 * info_smooth((u - 0.4) / 1.2)
                st["phase"] += 2 * math.pi * f * st["dt"]
                lead = 1.0 - info_smooth((u - 0.4) / 0.6)
                fx = 1.0
                damp = 1.0
            else:
                f0 = st["from"]
                g = info_smooth(u / 1.7)
                cx = f0["c"][0] + (rc[0] - f0["c"][0]) * g
                cy = f0["c"][1] + (rc[1] - f0["c"][1]) * g - 40 * math.sin(math.pi * g) * sc
                S = INFO_S_FLY + (INFO_S_REST - INFO_S_FLY) * g
                rot = f0["rot"] * (1.0 - info_smooth(u / 1.5))
                fx = f0["fx"] + (1.0 - f0["fx"]) * info_smooth(u / 0.5)
                o = f0["o"] * (1.0 - info_smooth((u - 0.35) / 1.25))
                retr = f0["retr"] * (1.0 - info_smooth((u - 0.8) / 0.9))
                damp = 1.0 - info_smooth((u - 0.9) / 0.6)
                st["phase"] += 2 * math.pi * f0["hz"] * damp * st["dt"]
                lead = info_smooth((u - 1.25) / 0.45)
            return dict(ax=cx, ay=cy, pivot=INFO_PIVOT, S=S, rot=rot, fx=fx, squash=1.0, o=o, retr=retr, blink=0,
                        flap=(9 + 36 * math.sin(st["phase"])) * damp, w=line_weight(S)), lead

        def jolt(pose, now):
            """Il sussulto a ogni clic: un piccolo salto e un attimo di schiacciamento."""
            q = (now - st["jolt"]) / 0.28
            if 0 <= q < 1:
                pose = dict(pose)
                pose["ay"] -= 4.0 * sc * math.sin(math.pi * q) * (INFO_S_REST if pose["S"] > 0.5 else 1.0)
                pose["squash"] = pose.get("squash", 1.0) * (1.0 - 0.05 * math.sin(2 * math.pi * q))
            return pose

        def show(pose, lead):
            """Ridisegna la zona che cambia: dove era il passero prima e dove è ora (più le linee di richiamo)."""
            sprite = ib.render(pose if st["mode"] == "asleep" else dict(pose, K=1.25))
            r = (sprite[1][0], sprite[1][1], sprite[1][0] + sprite[0].width, sprite[1][1] + sprite[0].height)
            if lead > 0.003 or st["lead"] > 0.003:
                lx, ly = art["leaders_pos"]
                r = (min(r[0], lx), min(r[1], ly), max(r[2], lx + art["leaders"].width), max(r[3], ly + art["leaders"].height))
            if st["rect"] is not None:
                r = (min(r[0], st["rect"][0]), min(r[1], st["rect"][1]), max(r[2], st["rect"][2]), max(r[3], st["rect"][3]))
            r = (max(0, r[0]), max(0, r[1]), min(W, r[2]), min(H, r[3]))
            keep["patch"] = ImageTk.PhotoImage(info_patch(art, r, sprite, lead), master=win)
            cv.itemconfigure(patch, image=keep["patch"])
            cv.coords(patch, r[0], r[1])
            st["rect"] = (sprite[1][0], sprite[1][1], sprite[1][0] + sprite[0].width, sprite[1][1] + sprite[0].height)
            st["lead"] = lead

        def release():
            st["clicks"] = []
            bird.hold = False

        def tick():
            if not win.winfo_exists():
                return
            now = time.perf_counter()
            dt = min(now - st["last"], 0.05)
            st["last"] = now
            st["dt"] = dt
            if st["clicks"] and now - st["clicks"][0] > INFO_CLICK_SECS:
                release()                         # i 5 clic non sono arrivati in tempo: si riparte da zero
            mode = st["mode"]
            if mode == "asleep":
                if now - st["jolt"] < 0.32 or st["dirty"]:
                    show(jolt(rest_pose(), now), 1.0)
                    st["dirty"] = False
            elif mode in ("waking", "returning"):
                st["u"] += dt
                total = INFO_WAKE_SECS if mode == "waking" else INFO_BACK_SECS
                u = min(st["u"], total)
                pose, lead = morph_pose(u, "wake" if mode == "waking" else "back")
                show(pose, lead)
                if st["u"] >= total:
                    if mode == "waking":
                        # il centro arriva a (470, 205): da qui in poi muove Bird, che usa la posizione dei piedi
                        fxv = 1.0
                        feet = (pose["ax"] - (110 - INFO_FEET[0]) * fxv * INFO_S_FLY * sc, pose["ay"] - (110 - INFO_FEET[1]) * INFO_S_FLY * sc)
                        bird.launch(feet[0], feet[1], st["phase"])
                        st["mode"] = "awake"
                    else:
                        st["mode"], st["dirty"] = "asleep", True
                        st["rect"] = None
                        show(rest_pose(), 1.0)
                        st["dirty"] = False
            else:
                bird.update(dt)
                show(jolt(bird_pose(), now), 0.0)
            win.after(max(1, 16 - int((time.perf_counter() - now) * 1000)), tick)

        def on_click(e):
            x, y = e.x, e.y
            mode = st["mode"]
            if mode in ("waking", "returning"):
                if inside(art["buttons"]["update"], x, y):
                    self.check_updates(True)
                elif inside(art["buttons"]["ok"], x, y):
                    win.destroy()
                return
            on_bird = ib.hit(x, y)
            if not on_bird:
                if inside(art["buttons"]["update"], x, y):
                    self.check_updates(True)
                    return
                if inside(art["buttons"]["ok"], x, y):
                    win.destroy()
                    return
                for box, url in art["links"]:
                    if inside(box, x, y):
                        webbrowser.open(url)      # un collegamento non muove il passero e non conta
                        return
                if mode == "awake":               # un clic altrove: il passero lo raggiunge
                    release()
                    bird.call_to(x, y)
                return
            now = time.perf_counter()
            if not st["clicks"] or now - st["clicks"][0] > INFO_CLICK_SECS:
                st["clicks"] = [now]
            else:
                st["clicks"].append(now)
            st["jolt"] = now
            if mode == "awake":
                bird.hold = True                  # si ferma in volo mentre si contano i clic
            if len(st["clicks"]) >= INFO_CLICKS:
                release()
                if mode == "asleep":
                    st["mode"], st["u"], st["phase"] = "waking", 0.0, 0.0
                else:
                    pose = bird_pose()
                    c = center_of(pose)
                    st["from"] = {"c": c, "rot": pose["rot"], "fx": pose["fx"], "o": pose["o"], "retr": pose["retr"],
                                  "hz": max(2.5, 4.8)}
                    st["phase"] = bird.phase
                    st["mode"], st["u"] = "returning", 0.0

        def inside(box, x, y):
            return box[0] <= x <= box[2] and box[1] <= y <= box[3]

        def on_move(e):
            hand = any(inside(b, e.x, e.y) for b in art["buttons"].values()) or any(inside(b, e.x, e.y) for b, _ in art["links"])
            cv.configure(cursor="hand2" if hand else "")
        cv.bind("<Button-1>", on_click)
        cv.bind("<Motion>", on_move)
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - W) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - H) // 3
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        win.grab_set()
        win.focus_set()
        st["dt"] = 0.0
        show(rest_pose(), 1.0)
        tick()

    # --- elenco unico
    def update_summary_hint(self):
        """Ricorda il peso attuale accanto al campo del peso totale."""
        n, size = self.stats
        if n:
            self.mb_hint.set("MB  (somma di tutte le nuove immagini; oggi pesano %s)" % fmt_size(size))
        else:
            self.mb_hint.set("MB  (somma di tutte le nuove immagini)")

    def folder_exclude(self, folder):
        dest = self.out_dir.get().strip() or default_folder_output(folder)
        return os.path.normcase(os.path.abspath(dest))

    def scan_item(self, it):
        """Aggiorna numero e peso delle immagini di una voce dell'elenco."""
        if it["kind"] == "file":
            try:
                size = os.path.getsize(it["path"])
            except OSError:
                size = 0
            it["n"], it["size"] = 1, size
            return
        if not os.path.isdir(it["path"]):
            it["n"], it["size"], it["missing"] = 0, 0, True
            return
        it["missing"] = False
        files = scan_folder(it["path"], self.recursive.get(), self.folder_exclude(it["path"]))
        size = 0
        for f in files:
            try:
                size += os.path.getsize(f)
            except OSError:
                pass
        it["n"], it["size"] = len(files), size

    # --- profili e ultime impostazioni
    def prefs_vars(self):
        return {"resize": self.resize, "width": self.width, "height": self.height, "mode": self.mode,
                "no_upscale": self.no_upscale, "rotate": self.rotate, "sharpen_on": self.sharpen_on,
                "sharpen_level": self.sharpen_level, "per_file": self.per_file, "max_kb": self.max_kb,
                "total": self.total, "total_mb": self.total_mb, "allow_shrink": self.allow_shrink,
                "quality": self.quality, "suffix": self.suffix, "name_mode": self.name_mode,
                "new_name": self.new_name, "strip_data": self.strip_data, "strip_gps": self.strip_gps,
                "skip_ok": self.skip_ok}

    def get_prefs(self):
        d = {}
        for k, v in self.prefs_vars().items():
            try:
                d[k] = v.get()
            except tk.TclError:
                pass
        d["format_pixel"], d["format_weight"] = self.fmt_pixel, self.fmt_weight
        return d

    def apply_prefs(self, d):
        """Applica impostazioni salvate: i valori mancanti o non validi restano come sono."""
        if not isinstance(d, dict):
            return
        for k, v in self.prefs_vars().items():
            if k in d:
                try:
                    v.set(d[k])
                except (tk.TclError, ValueError, TypeError):
                    pass
        if "strip_data" not in d and "keep_meta" in d:    # profili salvati prima della 0.22.1
            self.strip_data.set(not d["keep_meta"])
            self.strip_gps.set(not (d["keep_meta"] and d.get("keep_gps")))
        if d.get("mode") not in self.modes:
            self.mode.set(self.modes[0])
        if self.sharpen_level.get() not in SHARPEN_LEVELS:
            self.sharpen_level.set("Leggera")
        if self.name_mode.get() not in ("suffix", "new", "date"):
            self.name_mode.set("suffix")
        if d.get("format_pixel") in self.fmt_pixel_values:
            self.fmt_pixel = d["format_pixel"]
        if d.get("format_weight") in self.fmt_weight_values:
            self.fmt_weight = d["format_weight"]
        self.update_state()

    def save_last_prefs(self):
        cfg = load_config()
        cfg["ultime"] = self.get_prefs()
        save_config(cfg)

    def refresh_profiles(self, select=None):
        names = sorted((load_config().get("profili") or {}), key=str.lower)
        self.profile.set(select if select in names else "")

    def save_profile(self):
        from tkinter import simpledialog
        name = simpledialog.askstring(APP_NAME, "Nome del profilo (per esempio \"Web 1920\" o \"Email 500 KB\"):",
                                      parent=self.root, initialvalue=self.profile.get())
        name = (name or "").strip()
        if not name:
            return
        cfg = load_config()
        profili = cfg.get("profili") if isinstance(cfg.get("profili"), dict) else {}
        if name in profili and not messagebox.askyesno(APP_NAME, "Esiste già un profilo chiamato \"%s\".\n\nVuoi sostituirlo?" % name):
            return
        profili[name] = self.get_prefs()
        cfg["profili"] = profili
        save_config(cfg)
        self.refresh_profiles(name)
        self.status.set("Profilo \"%s\" salvato." % name)

    def build_profile_menu(self):
        m = self.m_prof
        m.delete(0, "end")
        names = sorted((load_config().get("profili") or {}), key=str.lower)
        for n in names:
            m.add_radiobutton(label=n, variable=self.profile, value=n, command=self.load_profile)
        if not names:
            m.add_command(label="(nessun profilo salvato)", state="disabled")
        m.add_separator()
        m.add_command(label="Salva come...", command=self.save_profile)
        dm = tk.Menu(m, tearoff=0)
        for n in names:
            dm.add_command(label=n, command=lambda n=n: self.delete_profile(n))
        m.add_cascade(label="Elimina un profilo", menu=dm, state="normal" if names else "disabled")

    def load_profile(self):
        d = (load_config().get("profili") or {}).get(self.profile.get())
        if d is None:
            return
        name = self.profile.get()
        self.apply_prefs(d)
        self.status.set("Profilo \"%s\" applicato." % name)

    def delete_profile(self, name):
        if not messagebox.askyesno(APP_NAME, "Vuoi eliminare il profilo \"%s\"?" % name):
            return
        cfg = load_config()
        if isinstance(cfg.get("profili"), dict):
            cfg["profili"].pop(name, None)
            save_config(cfg)
        self.refresh_profiles()
        self.status.set("Profilo \"%s\" eliminato." % name)

    # --- file già presenti nella destinazione
    def ask_conflict(self, example):
        """Chiamata dal lavoro in secondo piano: chiede (una volta sola) cosa fare dei file già esistenti."""
        if self.conflict_choice in ("replace", "both"):
            return self.conflict_choice
        box = {"ev": threading.Event(), "choice": None}
        self.queue.put(("conflict", (example, box)))
        while not box["ev"].wait(0.2):
            if self.stop_ev.is_set():
                raise Cancelled()
        if box["choice"] in ("replace", "both"):
            self.conflict_choice = box["choice"]
            return self.conflict_choice
        self.stop_ev.set()
        raise Cancelled()

    def show_conflict(self, example, box):
        win = tk.Toplevel(self.root)
        win.title(APP_NAME)
        win.transient(self.root)
        win.resizable(False, False)
        ttk.Label(win, text="Alcuni file esistono già nella cartella di destinazione", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=16, pady=(14, 4))
        ttk.Label(win, text="Per esempio \"%s\".\n\nCosa vuoi fare per tutti i file nella stessa situazione?"
                  % short_name(os.path.basename(example), 50), justify="left", wraplength=460).pack(anchor="w", padx=16)
        bf = ttk.Frame(win)
        bf.pack(anchor="e", padx=16, pady=14)

        def choose(c):
            box["choice"] = c
            win.destroy()

        for text, c in (("Sostituisci tutti", "replace"), ("Tieni entrambi (aggiungi _1)", "both"), ("Annulla", None)):
            ttk.Button(bf, text=text, command=lambda c=c: choose(c)).pack(side="left", padx=4)
        win.protocol("WM_DELETE_WINDOW", lambda: choose(None))
        win.bind("<Escape>", lambda e: choose(None))
        win.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
        y = self.root.winfo_rooty() + 120
        win.geometry("+%d+%d" % (x, y))
        win.grab_set()
        win.focus_set()
        self.root.wait_window(win)
        box["ev"].set()

    def save_report(self):
        if not getattr(self, "run_log", None) and not getattr(self, "run_errors", None):
            messagebox.showinfo(APP_NAME, "Il rapporto è disponibile dopo un lavoro di ridimensionamento.")
            return
        text = make_report(self.run_settings, self.run_log, self.run_errors, self.run_status or self.status.get(),
                           self.run_started)
        name = "rapporto_%s.txt" % time.strftime("%Y-%m-%d_%H%M", time.localtime(self.run_started))
        init = self.last_out if self.last_out and os.path.isdir(self.last_out) else None
        path = filedialog.asksaveasfilename(parent=self.root, title="Salva il rapporto", defaultextension=".txt",
                                            initialfile=name, initialdir=init, filetypes=[("File di testo", "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            self.status.set("Rapporto salvato: %s" % short_name(os.path.basename(path), 40))
        except OSError as e:
            messagebox.showwarning(APP_NAME, "Non è stato possibile salvare il rapporto: %s" % e)

    def notify_done(self):
        """A fine lavoro, se la finestra non è in primo piano: suono di Windows e lampeggio sulla barra."""
        try:
            if self.root.focus_displayof() is not None or sys.platform != "win32":
                return
            import ctypes
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                            ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x0000000F, 5, 0)  # tutto, fino al ritorno in primo piano
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
        except Exception:
            pass

    def eta_text(self):
        """Tempo rimasto stimato per la fase in corso (solo senza limiti di peso, dove le fasi sono una sola)."""
        if not self.eta_on or self.eta_done < 3:
            return ""
        el = time.time() - self.eta_t0
        if el < 5:
            return ""
        rest = el * (self.eta_max - self.eta_done) / self.eta_done
        if rest < 45:
            return "  ·  meno di un minuto rimasto"
        if rest < 3600:
            m = max(1, round(rest / 60))
            return "  ·  circa %d %s rimasti" % (m, "minuto" if m == 1 else "minuti")
        h, m = int(rest // 3600), int(round(rest % 3600 / 60))
        return "  ·  circa %d h %d min rimasti" % (h, m)

    def start_scan(self, its):
        """Conta le immagini delle cartelle in secondo piano: la finestra resta libera anche con cartelle enormi."""
        todo = []
        for it in its:
            if it["kind"] != "folder":
                continue
            it["scan_id"] = it.get("scan_id", 0) + 1
            it["scanning"] = True
            todo.append((it, it["scan_id"], it["path"], self.folder_exclude(it["path"])))
        if not todo:
            return
        rec = self.recursive.get()

        def run():
            for it, sid, path, excl in todo:
                res = (0, 0, False)
                try:
                    if not os.path.isdir(path):
                        res = (0, 0, True)
                    elif it.get("scan_id") == sid:
                        files = scan_folder(path, rec, excl)
                        size = 0
                        for f in files:
                            if it.get("scan_id") != sid:  # voce tolta o ricalcolata: si smette
                                break
                            try:
                                size += os.path.getsize(f)
                            except OSError:
                                pass
                        res = (len(files), size, False)
                except Exception:
                    pass
                self.bgq.put(("scan", it, sid) + res)

        threading.Thread(target=run, daemon=True).start()

    def refresh_folders(self):
        """Ricalcola le cartelle (per esempio dopo aver cambiato 'Includi le sottocartelle')."""
        self.start_scan(self.items)
        self.update_info()

    def bg_poll(self):
        """Raccoglie i risultati dei lavori in secondo piano (scansione delle cartelle, preparazione dell'anteprima)."""
        changed = False
        try:
            while True:
                ev = self.bgq.get_nowait()
                if ev[0] == "scan":
                    _, it, sid, n, size, missing = ev
                    if it.get("scan_id") == sid:
                        it["n"], it["size"], it["missing"], it["scanning"] = n, size, missing, False
                        changed = True
                elif ev[0] == "preview":
                    self.on_preview_data(*ev[1:])
        except queue.Empty:
            pass
        if changed:
            self.update_info()
        self.root.after(100, self.bg_poll)

    def item_text(self, it):
        if it["kind"] == "file":
            return it["path"]
        if it.get("scanning"):
            return "Cartella:  %s   —  scansione in corso…" % it["path"]
        if it.get("missing"):
            return "Cartella:  %s   —  non trovata" % it["path"]
        n = it["n"]
        return "Cartella:  %s   —  %s" % (it["path"], "nessuna immagine" if n == 0 else
                                          "1 immagine" if n == 1 else "%d immagini" % n)

    def update_info(self):
        """Ridisegna l'elenco e aggiorna il riepilogo e le opzioni delle cartelle."""
        sel = set(self.listbox.curselection())
        self.listbox.delete(0, "end")
        for i, it in enumerate(self.items):
            self.listbox.insert("end", self.item_text(it))
            if it["kind"] == "folder":
                self.listbox.itemconfig(i, background=P("list_bg"), foreground=P("list_missing") if it.get("missing") else P("list_fg"))
            if i in sel:
                self.listbox.selection_set(i)
        nf = sum(1 for it in self.items if it["kind"] == "folder")
        ni = len(self.items) - nf
        n = sum(it["n"] for it in self.items)
        size = sum(it["size"] for it in self.items)
        self.stats = (n, size)
        if hasattr(self, "lbl_example"):
            self.update_name_example()
        free = not self.locked
        self.chk_rec.configure(state="normal" if nf and free else "disabled")
        self.chk_tree.configure(state="normal" if nf and free and self.recursive.get() else "disabled")
        if not self.items:
            self.files_info.set("Nessuna immagine o cartella nell'elenco.")
        else:
            parts = []
            if nf:
                parts.append("1 cartella" if nf == 1 else "%d cartelle" % nf)
            if ni:
                parts.append("1 immagine" if ni == 1 else "%d immagini" % ni)
            self.files_info.set("%s nell'elenco  ·  %s in tutto  ·  peso complessivo attuale: %s" % (
                " e ".join(parts), "1 immagine" if n == 1 else "%d immagini" % n, fmt_size(size)))
            if any(it.get("scanning") for it in self.items):
                self.files_info.set(self.files_info.get() + "  ·  scansione in corso…")
        self.update_summary_hint()

    def add_paths(self, paths):
        """Aggiunge all'elenco immagini e cartelle (anche mescolate, ad esempio trascinate da Esplora risorse)."""
        if self.locked:
            self.status.set("L'elenco è bloccato mentre il programma lavora: usa Ferma per modificarlo.")
            return
        known = {(it["kind"], os.path.normcase(it["path"])) for it in self.items}
        new_folders = []
        for p in paths:
            p = os.path.normpath(p)
            if os.path.isdir(p):
                kind = "folder"
            elif is_image(p):
                kind = "file"
            else:
                continue
            key = (kind, os.path.normcase(p))
            if key in known:
                continue
            known.add(key)
            it = {"kind": kind, "path": p, "n": 0, "size": 0}
            if kind == "file":
                self.scan_item(it)
            else:
                new_folders.append(it)
            self.items.append(it)
        self.start_scan(new_folders)
        self.update_info()

    def add_files(self):
        patterns = " ".join("*" + e for e in IMAGE_EXT)
        types = [("Tutte le immagini", patterns),
                 ("JPEG", "*.jpg *.jpeg *.jpe *.jfif"),
                 ("PNG", "*.png"),
                 ("HEIC/HEIF (iPhone)", "*.heic *.heif *.hif"),
                 ("WebP", "*.webp"),
                 ("AVIF", "*.avif"),
                 ("TIFF", "*.tif *.tiff"),
                 ("Tutti i file", "*.*")]
        names = filedialog.askopenfilenames(title="Scegli le immagini", filetypes=types)
        self.add_paths(names)

    def browse_folder(self):
        d = filedialog.askdirectory(title="Scegli la cartella con le immagini")
        if d:
            self.add_paths([d])

    def remove_selected(self):
        if self.locked:
            return
        for i in reversed(self.listbox.curselection()):
            self.items[i]["scan_id"] = -1
            del self.items[i]
        self.update_info()

    def clear(self):
        if self.locked:
            return
        for it in self.items:
            it["scan_id"] = -1
        self.items.clear()
        self.update_info()

    # --- impostazioni
    def browse_out(self):
        d = filedialog.askdirectory(title="Cartella in cui salvare le immagini ridimensionate")
        if d:
            self.out_dir.set(os.path.normpath(d))

    def open_out(self):
        if self.last_out and os.path.isdir(self.last_out):
            if sys.platform == "win32":
                os.startfile(self.last_out)
            else:
                subprocess.Popen(["xdg-open", self.last_out])

    def limited(self):
        return self.per_file.get() or self.total.get()

    def remember_format(self):
        if self.limited():
            self.fmt_weight = self.format.get()
        else:
            self.fmt_pixel = self.format.get()
        self.update_state()

    def update_state(self):
        resize = self.resize.get()
        for w in self.px_widgets:
            w.configure(state="normal" if resize else "disabled")
        self.cmb_mode.configure(state="readonly" if resize else "disabled")
        fit = self.mode.get() == self.modes[0]
        self.chk_noup.configure(state="normal" if resize and fit else "disabled")

        self.cmb_sharp.configure(state="readonly" if self.sharpen_on.get() else "disabled")
        mode = self.name_mode.get()
        self.ent_suffix.configure(state="normal" if mode == "suffix" else "disabled")
        self.ent_newname.configure(state="normal" if mode == "new" else "disabled")
        nm = (self.new_name.get() or "")[:20]
        self.new_hint.set("")
        self.update_name_example()
        adv = self.advanced_summary()
        self.adv_text.set("Opzioni avanzate: " + " · ".join(adv) if adv else
                          "Opzioni avanzate: valori di base  (menu Opzioni)")
        self.lbl_adv.configure(style="Adv.TLabel" if adv else "Muted.TLabel")
        per_file, total = self.per_file.get(), self.total.get()
        self.spin_kb.configure(state="normal" if per_file else "disabled")
        self.spin_mb.configure(state="normal" if total else "disabled")
        limited = per_file or total
        self.chk_skip.configure(state="normal")
        self.chk_shrink.configure(state="normal" if limited else "disabled")

        if not limited:
            hint = ("Nessun limite di peso: il peso dei file dipende dalle dimensioni e dal formato "
                    "(e dalla qualità) scelti nella sezione Salvataggio.")
        elif self.allow_shrink.get():
            hint = ("La qualità viene scelta in automatico e scende fino a %d; se non basta, "
                    "vengono ridotti anche i pixel." % MIN_QUALITY_SHRINK)
        else:
            hint = ("La qualità viene scelta in automatico (minimo %d) senza toccare i pixel. "
                    "Se il limite non si può rispettare, il programma avvisa." % QUALITY_LOW[-1])
        self.weight_hint.set(hint)

        # La qualità si mostra solo quando ha effetto: senza limiti di peso e con un formato compresso.
        if limited:
            self.cmb_format.configure(values=self.fmt_weight_values)
            self.format.set(self.fmt_weight)
            show_q = False
        else:
            self.cmb_format.configure(values=self.fmt_pixel_values)
            self.format.set(self.fmt_pixel)
            show_q = self.fmt_pixel == ORIGINAL or self.fmt_pixel in {f[0] for f in LOSSY_FORMATS}
            self.q_hint.set("(vale per le immagini JPEG, WebP, AVIF e HEIC)" if self.fmt_pixel == ORIGINAL
                            else "(da 1 a 100; consigliata tra 80 e 90)")
        for w in (self.lbl_q, self.spin_q, self.lbl_qhint):
            if show_q:
                w.grid()
            else:
                w.grid_remove()

    def build_advanced(self):
        """Finestra "Opzioni avanzate": creata subito ma nascosta; i controlli restano sempre collegati alle stesse variabili."""
        win = self.adv = tk.Toplevel(self.root)
        win.withdraw()
        win.title("Opzioni avanzate")
        win.transient(self.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.hide_advanced)
        win.bind("<Escape>", lambda e: self.hide_advanced())
        body = ttk.Frame(win, padding=12)
        body.pack(fill="both", expand=True)

        g1 = ttk.LabelFrame(body, text="Immagini", padding=(10, 6))
        g1.pack(fill="x")
        self.chk_noup = ttk.Checkbutton(g1, text="Non ingrandire le immagini piccole  (solo con \"Adatta entro le dimensioni\")",
                                        variable=self.no_upscale)
        self.chk_noup.pack(anchor="w", pady=2)
        ttk.Checkbutton(g1, text="Correggi la rotazione delle foto (secondo i dati della fotocamera)",
                        variable=self.rotate).pack(anchor="w", pady=2)
        sf = ttk.Frame(g1)
        sf.pack(anchor="w", pady=2)
        ttk.Checkbutton(sf, text="Rendi più nitide quelle rimpicciolite:", variable=self.sharpen_on,
                        command=self.update_state).pack(side="left")
        self.cmb_sharp = ttk.Combobox(sf, textvariable=self.sharpen_level, values=list(SHARPEN_LEVELS),
                                      state="readonly", width=9)
        self.cmb_sharp.pack(side="left", padx=6)

        g2 = ttk.LabelFrame(body, text="Nome dei file", padding=(10, 6))
        g2.pack(fill="x", pady=(10, 0))
        f1 = ttk.Frame(g2)
        f1.pack(anchor="w", pady=1)
        ttk.Radiobutton(f1, text="Originale + suffisso:", variable=self.name_mode, value="suffix",
                        command=self.update_state).pack(side="left")
        self.ent_suffix = ttk.Entry(f1, textvariable=self.suffix, width=18)
        self.ent_suffix.pack(side="left", padx=6)
        ttk.Label(f1, text="(può restare vuoto)", style="Muted.TLabel").pack(side="left")
        f2 = ttk.Frame(g2)
        f2.pack(anchor="w", pady=1)
        ttk.Radiobutton(f2, text="Nuovo nome + numero:", variable=self.name_mode, value="new",
                        command=self.update_state).pack(side="left")
        self.ent_newname = ttk.Entry(f2, textvariable=self.new_name, width=18)
        self.ent_newname.pack(side="left", padx=6)
        self.new_hint = tk.StringVar()
        ttk.Radiobutton(g2, text="Data di scatto + numero", variable=self.name_mode, value="date",
                        command=self.update_state).pack(anchor="w", pady=1)
        self.lbl_example = ttk.Label(g2, textvariable=self.name_example, style="Info.TLabel", wraplength=520, justify="left")
        self.lbl_example.pack(anchor="w", pady=(6, 0))

        g3 = ttk.LabelFrame(body, text="Altro", padding=(10, 6))
        g3.pack(fill="x", pady=(10, 0))
        mf = ttk.Frame(g3)
        mf.pack(anchor="w", pady=2)
        ttk.Checkbutton(mf, text="Elimina i dati della foto (data di scatto, fotocamera)",
                        variable=self.strip_data, command=self.update_state).pack(side="left")
        ttk.Checkbutton(mf, text="Elimina i dati GPS", variable=self.strip_gps,
                        command=self.update_state).pack(side="left", padx=(16, 0))
        self.chk_skip = ttk.Checkbutton(g3, text="Salta le immagini che rispettano già dimensioni, formato e peso scelti",
                                        variable=self.skip_ok, command=self.update_state)
        self.chk_skip.pack(anchor="w", pady=2)

        bf = ttk.Frame(body)
        bf.pack(fill="x", pady=(12, 0))
        ttk.Button(bf, text="Valori di base", command=self.reset_advanced).pack(side="left")
        ttk.Button(bf, text="Chiudi", command=self.hide_advanced).pack(side="right")

    def show_advanced(self):
        win = self.adv
        self.update_state()
        win.update_idletasks()
        x = self.root.winfo_rootx() + max(20, (self.root.winfo_width() - win.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + 60
        if not win.winfo_viewable():
            win.geometry("+%d+%d" % (x, y))
        win.deiconify()
        win.lift()
        win.focus_set()

    def hide_advanced(self):
        self.adv.withdraw()

    ADV_DEFAULTS = {"no_upscale": True, "rotate": True, "sharpen_on": True, "sharpen_level": "Leggera",
                    "name_mode": "suffix", "suffix": "_ridimensionata", "new_name": "foto_",
                    "strip_data": True, "strip_gps": True, "skip_ok": False}

    def reset_advanced(self):
        v = self.prefs_vars()
        for k, val in self.ADV_DEFAULTS.items():
            v[k].set(val)
        self.update_state()

    def advanced_summary(self):
        """Elenco delle opzioni avanzate diverse dai valori di base (vuoto se sono tutte di base)."""
        d, out = self.ADV_DEFAULTS, []
        if not self.no_upscale.get() and self.resize.get():
            out.append("ingrandisce le immagini piccole")
        if not self.rotate.get():
            out.append("senza correzione della rotazione")
        if not self.sharpen_on.get():
            out.append("nitidezza spenta")
        elif self.sharpen_level.get() != d["sharpen_level"]:
            out.append("nitidezza %s" % self.sharpen_level.get())
        mode = self.name_mode.get()
        if mode == "new":
            out.append("nuovo nome \"%s\"" % self.new_name.get())
        elif mode == "date":
            out.append("nome dalla data di scatto")
        elif self.suffix.get() != d["suffix"]:
            out.append("suffisso \"%s\"" % self.suffix.get() if self.suffix.get() else "senza suffisso")
        if not self.strip_data.get():
            out.append("dati della foto conservati")
        if not self.strip_gps.get():
            out.append("dati GPS conservati")
        if self.skip_ok.get():
            out.append("salta le immagini già a posto")
        return out

    def first_image(self):
        """Prima immagine dell'elenco (per l'esempio dei nomi), senza scandire le cartelle intere."""
        for it in self.items:
            if it["kind"] == "file":
                return it["path"]
            key = it["path"]
            if key not in self._ex_cache:
                found = None
                try:
                    with os.scandir(key) as sc:
                        for ent in sorted(sc, key=lambda x: x.name.lower()):
                            if ent.is_file() and is_image(ent.name):
                                found = ent.path
                                break
                except OSError:
                    pass
                self._ex_cache[key] = found
            if self._ex_cache[key]:
                return self._ex_cache[key]
        return None

    def update_name_example(self):
        mode = self.name_mode.get()
        bad = invalid_name_text(self.suffix.get() if mode == "suffix" else self.new_name.get() if mode == "new" else "")
        if bad is not None:
            self.name_example.set("Carattere non ammesso nei nomi dei file: \\ / : * ? \" < > |  (e niente punto o spazio alla fine)")
            self.lbl_example.configure(style="Err.TLabel")
            return
        self.lbl_example.configure(style="Info.TLabel")
        src = self.first_image()
        name, src_ext = (os.path.splitext(os.path.basename(src))) if src else ("foto", ".jpg")
        label_to_fmt = {f[0]: f[1] for f in OUT_FORMATS}
        try:
            if self.per_file.get() or self.total.get():
                ext = OUT_BY_FMT[label_to_fmt[self.fmt_weight]][2]
            elif self.fmt_pixel == ORIGINAL:
                ext = src_ext
            else:
                ext = OUT_BY_FMT[label_to_fmt[self.fmt_pixel]][2]
        except Exception:
            ext = src_ext
        ext = ext if ext.startswith(".") else "." + ext
        if mode == "suffix":
            new = name + self.suffix.get() + ext
        elif mode == "new":
            new = "%s001%s" % (self.new_name.get(), ext)
        else:
            new = "%s_001%s" % (photo_date(src) if src else "2026-08-14", ext)
        self.name_example.set("Esempio:  %s  →  %s" % (short_name(name + src_ext, 32), short_name(new, 40)))

    # --- elaborazione
    def check_items(self):
        """Controlla che l'elenco non sia vuoto e che le cartelle esistano ancora (senza scandirle)."""
        if not self.items:
            messagebox.showinfo(APP_NAME, "Aggiungi almeno un'immagine o una cartella all'elenco.")
            return False
        missing = [it["path"] for it in self.items if it["kind"] == "folder" and not os.path.isdir(it["path"])]
        if missing:
            messagebox.showinfo(APP_NAME, "Questa cartella non esiste più:\n%s\n\nRimuovila dall'elenco." % missing[0])
            return False
        return True

    # --- lavoro in corso: Ferma, blocco dell'elenco, chiusura
    def set_stop_button(self, on):
        if on:
            self.btn_stop.configure(state="normal", bg="#b3261e", fg="#ffffff", activebackground="#8c1c15",
                                    activeforeground="#ffffff")
        else:
            self.btn_stop.configure(state="disabled", bg=P("stop_off_bg"), disabledforeground=P("stop_off_fg"))

    def begin_work(self, running):
        """Inizia un lavoro lungo: elenco bloccato, Ferma attivo."""
        self.stop_ev.clear()
        self.stopped_n = None
        self.conflict_choice = None
        if running:
            self.running = True
        else:
            self.busy = True
        self.locked = True
        for b in self.list_buttons:
            b.configure(state="disabled")
        self.btn_start.configure(state="disabled")
        self.btn_preview.configure(state="disabled")
        self.btn_open.configure(state="disabled")
        self.set_stop_button(True)
        self.update_info()

    def end_work(self):
        self.running = False
        self.busy = False
        self.locked = False
        for b in self.list_buttons:
            b.configure(state="normal")
        self.btn_start.configure(state="normal")
        self.btn_preview.configure(state="normal")
        self.set_stop_button(False)
        self.update_info()

    def stop(self):
        if not (self.running or self.busy):
            return
        self.stop_ev.set()
        self.btn_stop.configure(state="disabled")
        self.status.set("Interruzione in corso...")

    def on_close(self):
        if self.running or self.busy:
            if not messagebox.askyesno(APP_NAME, "C'è un'elaborazione in corso.\n\nVuoi fermarla e chiudere il programma?\n"
                                                 "Le immagini già salvate restano dove sono."):
                return
            self.stop_ev.set()
        self.save_last_prefs()
        self.root.destroy()

    def collect_settings(self, silent=False):
        """Legge le impostazioni dalla finestra. Restituisce None se mancano dati o sono sbagliati
        (con silent=True senza mostrare messaggi)."""
        def warn(text):
            if not silent:
                messagebox.showwarning(APP_NAME, text)
        try:
            tw, th = int(self.width.get()), int(self.height.get())
            max_kb, quality = int(self.max_kb.get()), int(self.quality.get())
            total_mb = float(self.total_mb.get().strip().replace(",", "."))
        except (tk.TclError, ValueError):
            warn("Controlla i valori numerici inseriti.")
            return None
        if min(tw, th) < 0 or max_kb < 1 or not 1 <= quality <= 100 or total_mb <= 0:
            warn("Controlla i valori numerici inseriti.")
            return None
        mode = ("fit", "crop", "stretch")[self.modes.index(self.mode.get())]
        if self.resize.get():
            if mode != "fit" and (tw == 0 or th == 0):
                warn("Con questa modalità servono sia la larghezza sia l'altezza.")
                return None
            if tw == 0 and th == 0:
                warn("Indica almeno la larghezza o l'altezza.")
                return None
        for what, text in (("Il suffisso", self.suffix.get() if self.name_mode.get() == "suffix" else ""),
                           ("Il nuovo nome", self.new_name.get() if self.name_mode.get() == "new" else "")):
            bad = invalid_name_text(text)
            if bad is not None:
                warn("%s contiene un carattere non valido nei nomi dei file: %s\n\nNon si possono usare  \\ / : * ? \" < > |  "
                     "e non può finire con un punto o uno spazio." % (what, repr(bad) if bad.strip() else "spazio finale"))
                return None
        label_to_fmt = {f[0]: f[1] for f in OUT_FORMATS}
        return {
            "rotate": self.rotate.get(), "sharpen": self.sharpen_level.get() if self.sharpen_on.get() else None,
            "strip_data": self.strip_data.get(), "strip_gps": self.strip_gps.get(),
            "name_mode": self.name_mode.get(), "new_name": self.new_name.get(), "skip_ok": self.skip_ok.get(),
            "resize": self.resize.get(), "tw": tw, "th": th, "mode": mode,
            "no_upscale": self.no_upscale.get(),
            "per_file": self.per_file.get(), "max_kb": max_kb,
            "total": self.total.get(), "total_bytes": int(total_mb * 1024 * 1024),
            "allow_shrink": self.allow_shrink.get(),
            "out_fmt": ORIGINAL if self.fmt_pixel == ORIGINAL else label_to_fmt[self.fmt_pixel],
            "weight_fmt": label_to_fmt[self.fmt_weight],
            "quality": quality, "suffix": self.suffix.get(),
        }

    def start(self):
        if self.running or self.busy:
            return
        settings = self.collect_settings()
        if settings is None:
            return
        if not self.check_items():
            return
        self.begin_work(True)
        self.run_log, self.run_started, self.run_settings = [], time.time(), dict(settings)
        self.run_errors, self.run_status = [], ""
        self.progress.configure(maximum=1, value=0)
        self.status.set("Ricerca delle immagini...")
        self.save_last_prefs()
        self.eta_on = not (settings["per_file"] or settings["total"])
        self.eta_t0, self.eta_done = time.time(), 0
        settings = dict(settings, _stop=self.stop_ev.is_set, _conflict=self.ask_conflict,
                        _log=self.run_log)
        items = [dict(it) for it in self.items]
        args = (items, self.out_dir.get().strip(), self.recursive.get(), self.keep_tree.get(), settings)
        threading.Thread(target=self.worker, args=args, daemon=True).start()
        self.root.after(100, self.poll)

    def open_preview(self):
        """Apre l'anteprima della qualità per le immagini dell'elenco (l'elenco si prepara in secondo piano)."""
        if self.running or self.busy:
            return
        settings = self.collect_settings()
        if settings is None:
            return
        if not self.check_items():
            return
        self.begin_work(False)
        self.status.set("Preparazione dell'anteprima...")
        items = [dict(it) for it in self.items]
        out, rec, keep = self.out_dir.get().strip(), self.recursive.get(), self.keep_tree.get()

        def run():
            try:
                jobs = make_jobs(items, out, rec, keep, self.stop_ev.is_set)
                sizes = {}
                for j in jobs:
                    if self.stop_ev.is_set():
                        raise Cancelled()
                    try:
                        sizes[j[0]] = os.path.getsize(j[0])
                    except OSError:
                        sizes[j[0]] = 0
                self.bgq.put(("preview", jobs, sizes, settings, None))
            except Cancelled:
                self.bgq.put(("preview", None, None, None, "stop"))
            except Exception as e:
                self.bgq.put(("preview", None, None, None, str(e)))

        threading.Thread(target=run, daemon=True).start()

    def on_preview_data(self, jobs, sizes, settings, err):
        self.end_work()
        if err == "stop":
            self.status.set("Preparazione dell'anteprima annullata.")
            return
        if err:
            self.status.set("Pronto.")
            messagebox.showwarning(APP_NAME, "Non è stato possibile preparare l'anteprima: %s" % err)
            return
        if not jobs:
            self.status.set("Pronto.")
            messagebox.showinfo(APP_NAME, "Nell'elenco non ci sono immagini da elaborare.")
            return
        self.status.set("Pronto.")
        if self.preview is not None:
            self.preview.close()
        self.preview = PreviewWindow(self, [j[0] for j in jobs], settings, sizes)

    def worker(self, items, user_out, recursive, keep_tree, settings):
        prog = [0]
        stopped = False
        try:
            jobs = make_jobs(items, user_out, recursive, keep_tree, self.stop_ev.is_set)
            if not jobs:
                result = (0, ["Nessuna immagine salvata. Nell'elenco non ci sono immagini da elaborare."], "", None)
            else:
                result = process_all(jobs, settings, lambda k, v: self.queue.put((k, v)), None, prog)
        except Cancelled:
            stopped = True
            result = (prog[0], [], "", None)
        except Exception as e:
            result = (0, ["Nessuna immagine salvata. %s" % e], "", None)
        if stopped:
            self.queue.put(("stopped", result[0]))
        self.queue.put(("done", result))

    def poll(self):
        try:
            while True:
                kind, val = self.queue.get_nowait()
                if kind == "status":
                    self.status.set(val + self.eta_text())
                elif kind == "progress":
                    self.progress.configure(value=val)
                    self.eta_done = val
                elif kind == "max":
                    self.progress.configure(maximum=max(1, val), value=0)
                    self.eta_max, self.eta_done, self.eta_t0 = max(1, val), 0, time.time()
                elif kind == "conflict":
                    self.show_conflict(*val)
                elif kind == "out":
                    self.last_out = val
                elif kind == "stopped":
                    self.stopped_n = val
                elif kind == "done":
                    self.finish(*val)
                    return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def finish(self, ok, errors, info="", min_quality=None, warnings=None):
        self.end_work()
        if self.last_out:
            self.btn_open.configure(state="normal")
        self.notify_done()
        self.run_errors = list(errors)
        if self.stopped_n is not None:
            n, self.stopped_n = self.stopped_n, None
            self.status.set("Fermato: %s." % ("nessuna immagine salvata" if n == 0 else
                                              "1 immagine salvata" if n == 1 else "%d immagini salvate" % n))
            self.run_status = self.status.get()
            return
        saved = "1 immagine salvata" if ok == 1 else "%d immagini salvate" % ok
        if info:
            saved += " (%s)" % info
        n_err = "1 errore" if len(errors) == 1 else "%d errori" % len(errors)
        self.status.set("Completato: %s, %s." % (saved, n_err))
        self.run_status = self.status.get()
        if errors and ok == 0 and len(errors) == 1 and errors[0].startswith("Nessuna immagine salvata"):
            self.status.set("Nessuna immagine salvata.")
            messagebox.showwarning(APP_NAME, errors[0])
        elif errors:
            msg = "Alcune immagini non sono state elaborate:\n\n" + "\n".join(errors[:15])
            if len(errors) > 15:
                msg += "\n... e altre %d" % (len(errors) - 15)
            messagebox.showwarning(APP_NAME, msg)
        if warnings:
            messagebox.showinfo(APP_NAME, "Da sapere:\n\n" + "\n\n".join(warnings[:10]))
        if ok and min_quality is not None and min_quality < LOW_QUALITY_WARNING:
            messagebox.showwarning(APP_NAME, (
                "Attenzione: per rispettare il peso indicato, alcune immagini sono state salvate con "
                "qualità %d, inferiore a %d, e potrebbero apparire visibilmente rovinate.\n\n"
                "Per un risultato migliore puoi aumentare il limite di peso, ridurre i pixel "
                "(\"Ridimensiona a\") oppure attivare \"consenti di ridurre i pixel\"."
            ) % (min_quality, LOW_QUALITY_WARNING))
        self.refresh_folders()


class Bird:
    """Il movimento del passero della finestra Informazioni: svolazza, si posa sulle scritte e, se si clicca in un
    punto, vola fin lì, resta in aria per 5 secondi e poi si posa su un'altra scritta. Qui c'è solo la fisica (posizione
    dei piedi, inclinazione, battito d'ali, zampe); il disegno lo compone InfoBird.
    Il movimento è calcolato a ogni fotogramma: la velocità cambia con gradualità (niente scatti), il volo
    ondeggia come quello dei passeri (battiti di ali alternati a planate), il corpo si inclina in salita e
    in discesa, in atterraggio frena battendo le ali e allungando le zampe."""

    AIR_TIME = 5.0             # secondi in volo dopo un clic
    SLOWER = 7.0               # colpi d'ala al secondo in meno rispetto al vecchio uccellino bruno

    def __init__(self, canvas, perches, size, rng=None, scale=1.0):
        self.hold = False                      # True: resta fermo in volo (mentre si contano i clic)
        self.perches = list(perches)           # (x sinistra, x destra, y del bordo superiore) di ogni scritta
        self.w, self.h = size
        self.rng = rng or random.Random()
        self.x, self.y = -40.0, 60.0
        self.vx = self.vy = 0.0
        self.face, self.face_to = 1.0, 1.0
        self.pitch = 0.0
        self.phase = 0.0
        self.fold = 1.0
        self.legs = 1.0
        self.squash = 1.0
        self.cyc = 0.0
        self.clock = 0.0
        self.bob = 0.0
        self.blink = 0.0
        self.next_blink = 2.0
        self.next_turn = self.rng.uniform(3, 7)
        self.dip = 0.0
        self.next_dip = self.rng.uniform(4, 9)
        self.tail_flick = 0.0
        self.last_perch = None
        self.route = []
        self.after = "perch"
        self.center = (self.w / 2, self.h / 2)
        self.timer = 0.0
        self.state = "fly"
        self.t = 0.0
        self._plan_perch()

    # ------------------------------------------------------------------ scelte
    def _perch_point(self, index):
        x0, x1, y = self.perches[index]
        x = (x0 + x1) / 2 if x1 - x0 < 40 else self.rng.uniform(x0 + 14, x1 - 14)
        return x, y

    def _pick_perch(self, avoid):
        options = [i for i in range(len(self.perches)) if i != avoid] or [0]
        return self.rng.choice(options)

    def _via(self, tx, ty):
        """Punto intermedio per far curvare il volo, invece di andare in linea retta."""
        mx, my = (self.x + tx) / 2, (self.y + ty) / 2
        d = math.hypot(tx - self.x, ty - self.y)
        nx, ny = -(ty - self.y) / (d + 1e-6), (tx - self.x) / (d + 1e-6)
        off = self.rng.uniform(-0.28, 0.28) * d - 12
        return (min(max(mx + nx * off, 24), self.w - 24), min(max(my + ny * off, 30), self.h - 60))

    def _plan_perch(self, avoid=None):
        i = self._pick_perch(avoid if avoid is not None else self.last_perch)
        self.target_perch = i
        p = self._perch_point(i)
        self.route = [self._via(*p), p]
        self.after = "perch"

    def launch(self, x, y, phase=0.0):
        """Parte in volo dal punto (x, y) (i piedi), con le ali aperte e le zampe ritratte, verso una scritta."""
        self.x, self.y, self.vx, self.vy = x, y, 0.0, 0.0
        self.face = self.face_to = -1.0
        self.legs, self.fold, self.squash, self.pitch, self.bob = 0.0, 0.0, 1.0, 0.0, 0.0
        self.phase = phase
        self.hold = False
        self.last_perch = None
        self._plan_perch()
        self.state, self.t = "fly", 0.0

    def call_to(self, x, y):
        """Un clic: l'uccellino vola in quel punto, ci resta in aria 5 secondi, poi si posa altrove."""
        x, y = min(max(x, 26), self.w - 26), min(max(y, 36), self.h - 40)
        self.center = (x, y)
        self.route = [self._via(x, y), (x, y)] if math.hypot(x - self.x, y - self.y) > 120 else [(x, y)]
        self.after = "air"
        if self.state in ("perched", "landing"):
            self._take_off()
        else:
            self.state, self.t = "fly", 0.0

    def _take_off(self):
        self.state, self.t = "takeoff", 0.0

    # ------------------------------------------------------------------ movimento
    def _steer(self, tx, ty, dt, vmax, arrive, amax):
        dx, dy = tx - self.x, ty - self.y
        d = math.hypot(dx, dy) + 1e-6
        speed = max(min(vmax, vmax * d / arrive), min(vmax, 26.0))
        ax, ay = dx / d * speed - self.vx, dy / d * speed - self.vy
        a = math.hypot(ax, ay)
        lim = amax * dt
        if a > lim:
            ax, ay = ax / a * lim, ay / a * lim
        self.vx += ax
        self.vy += ay
        self.x += self.vx * dt
        self.y += self.vy * dt
        return d

    def _turn(self, dt):
        """Si volta (la larghezza del disegno passa per lo zero, come in una vera giravolta)."""
        self.face += (self.face_to - self.face) * min(1.0, 12 * dt)
        if abs(self.face_to - self.face) < 0.03:
            self.face = self.face_to

    def _flap(self, dt, hz, amp_fold):
        if hz > 0:
            hz = max(2.5, hz - self.SLOWER)
        self.phase += 2 * math.pi * hz * dt
        self.fold += (amp_fold - self.fold) * min(1.0, 14 * dt)

    def _pitch_to(self, target, dt, rate=6.0):
        self.pitch += (target - self.pitch) * min(1.0, rate * dt)

    def _update_hover(self, dt):
        """Fermo in volo sul posto (si frena e batte le ali) finché dura il conteggio dei clic."""
        k = max(0.0, 1.0 - 9.0 * dt)
        self.vx *= k
        self.vy *= k
        self.x += self.vx * dt
        self.y += self.vy * dt
        self._flap(dt, 14.0, 0.0)
        self.bob += (-2.0 * math.sin(self.phase * 0.5) - self.bob) * min(1.0, 12 * dt)
        self._pitch_to(0.35, dt)
        self._turn(dt)
        self.legs += (0.0 - self.legs) * min(1.0, 8 * dt)
        self.squash += (1.0 - self.squash) * min(1.0, 14 * dt)

    def update(self, dt):
        dt = min(dt, 0.05)
        self.clock += dt
        if self.hold and self.state in ("takeoff", "fly", "air"):
            self._update_hover(dt)
            return
        self.t += dt
        st = self.state
        if st == "perched":
            self._update_perched(dt)
        elif st == "takeoff":
            self._update_takeoff(dt)
        elif st == "fly":
            self._update_fly(dt)
        elif st == "air":
            self._update_air(dt)
        elif st == "landing":
            self._update_landing(dt)
        if st != "perched" and abs(self.vx) > 28:
            self.face_to = 1.0 if self.vx > 0 else -1.0
        self._turn(dt)
        # le zampe si ritraggono in volo e si allungano per posarsi
        want = 1.0 if st in ("perched", "takeoff", "landing") else 0.0
        if st == "landing":
            want = 1.0 if self.t > 0.0 else 0.0
        self.legs += (want - self.legs) * min(1.0, 8 * dt)
        self.squash += (1.0 - self.squash) * min(1.0, 14 * dt)

    def _update_perched(self, dt):
        self.vx = self.vy = 0.0
        self.bob = 0.0
        self._flap(dt, 0.0, 1.0)
        self.phase = 0.0
        self._pitch_to(0.0, dt, 8.0)
        if self.blink > 0:
            self.blink -= dt
        self.next_blink -= dt
        if self.next_blink <= 0:
            self.blink, self.next_blink = 0.13, self.rng.uniform(1.8, 5.5)
        self.next_dip -= dt
        if self.next_dip <= 0:
            self.dip, self.next_dip = 1.0, self.rng.uniform(5, 11)
        if self.dip > 0:
            self.dip = max(0.0, self.dip - dt * 2.2)
        self.next_turn -= dt
        if self.next_turn <= 0:
            self.face_to = -self.face_to
            self.next_turn = self.rng.uniform(3.5, 8)
            self.tail_flick = 0.45
        if self.tail_flick > 0:
            self.tail_flick = max(0.0, self.tail_flick - dt)
        if self.t > self.stay:
            self._plan_perch()
            self._take_off()

    def _update_takeoff(self, dt):
        # si accuccia un attimo, poi salta e batte le ali
        d = 0.16
        self.bob = 0.0
        if self.t < d:
            self.squash = 1.0 - 0.14 * math.sin(math.pi * self.t / d)
            self._flap(dt, 0.0, 0.7)
            return
        tx, ty = self.route[0]
        dx, dy = tx - self.x, ty - self.y
        n = math.hypot(dx, dy) + 1e-6
        self.vx, self.vy = dx / n * 70, min(-95.0, dy / n * 70 - 70)
        self.state, self.t = "fly", 0.0
        self.cyc = 0.0

    def _cruise(self, dt, speed):
        """Battiti e planate alternati: il volo ondeggia come quello dei passeri."""
        period, flap_time = 0.62, 0.42
        self.cyc = (self.cyc + dt) % period
        flapping = self.cyc < flap_time or speed < 90
        if flapping:
            self._flap(dt, 11.0 + min(speed, 220) / 60.0, 0.0)
        else:
            self.fold += (1.0 - self.fold) * min(1.0, 16 * dt)
        target = -4.5 * math.sin(2 * math.pi * self.cyc / period - 0.5) * min(1.0, speed / 120.0)
        self.bob += (target - self.bob) * min(1.0, 18 * dt)

    def _update_fly(self, dt):
        tx, ty = self.route[0]
        final = len(self.route) == 1
        vmax = 250.0 if not final else 220.0
        d = self._steer(tx, ty, dt, vmax, 80.0 if final else 25.0, 620.0)
        speed = math.hypot(self.vx, self.vy)
        self._cruise(dt, speed)
        self._pitch_to(max(-0.36, min(0.55, -math.atan2(self.vy, abs(self.vx) + 60) * 0.8)), dt)
        if not final:
            if d < 40:
                self.route.pop(0)
            return
        if self.after == "perch" and d < 85:
            self.state, self.t = "landing", 0.0
        elif self.after == "air" and d < 14:
            self.state, self.t = "air", 0.0
            self.timer = self.AIR_TIME
            self.seed = self.rng.uniform(0, 6.28)

    def _update_air(self, dt):
        """Cinque secondi in volo attorno al punto cliccato, sempre in movimento e senza fermarsi."""
        self.timer -= dt
        tt = self.clock + self.seed
        cx, cy = self.center
        gx = cx + 46 * math.sin(0.85 * tt) + 14 * math.sin(2.1 * tt)
        gy = cy + 26 * math.sin(1.25 * tt + 0.8) + 8 * math.sin(2.7 * tt)
        gx, gy = min(max(gx, 24), self.w - 24), min(max(gy, 34), self.h - 36)
        self._steer(gx, gy, dt, 150.0, 30.0, 520.0)
        self._flap(dt, 14.0, 0.0)
        self.bob += (-2.2 * math.sin(self.phase * 0.5) - self.bob) * min(1.0, 12 * dt)
        self._pitch_to(0.45 + max(-0.2, min(0.2, -self.vy / 300.0)), dt)
        if self.timer <= 0:
            self._plan_perch(self.last_perch)
            self.state, self.t = "fly", 0.0

    def _update_landing(self, dt):
        i = self.target_perch
        px, py = self.route[-1]
        # frena avvicinandosi e batte le ali più forte, col petto in avanti
        d = self._steer(px, py, dt, 170.0, 85.0, 700.0)
        speed = math.hypot(self.vx, self.vy)
        self._flap(dt, 15.0 if d > 12 else 12.0, 0.0)
        self.bob += (-1.5 * math.sin(self.phase * 0.5) * min(1.0, d / 40) - self.bob) * min(1.0, 12 * dt)
        self._pitch_to(0.75 if d > 8 else 0.2, dt, 9.0)
        if d < 3.0 and speed < 38:
            self.x, self.y, self.vx, self.vy = px, py, 0.0, 0.0
            self.state, self.t = "perched", 0.0
            self.last_perch = i
            self.stay = self.rng.uniform(4.0, 9.0)
            self.face_to = 1.0 if self.rng.random() < 0.5 else -1.0
            self.squash = 0.9
        elif self.t > 5.0:  # sicurezza: se qualcosa non va, si posa comunque
            self.x, self.y = px, py
            self.vx = self.vy = 0.0
            self.state, self.t = "perched", 0.0
            self.last_perch = i
            self.stay = 5.0

    stay = 3.0


class PreviewWindow:
    """Anteprima della qualità: originale e risultato affiancati, al 100%, in una cornice che si sposta
    e si ridimensiona con il mouse. Il risultato è quello vero: stesso motore del ridimensionamento."""

    THUMB_W, THUMB_H = 320, 240

    def __init__(self, app, paths, settings, sizes):
        self.app, self.root = app, app.root
        self.paths = list(paths)
        self.index = {p: i for i, p in enumerate(self.paths)}
        self.sizes = dict(sizes)
        self.s = settings
        self.gen = 0                      # cambia quando cambiano le impostazioni: i vecchi calcoli si scartano
        self.plan, self.exact, self.sample = {}, set(), set()
        self.view = None
        self.cur = None
        self.token = 0
        self.fx = self.fy = 0
        self.fw, self.fh = 400, 320
        self.rel = (0.5, 0.5)
        self.base_o = self.base_r = ""
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.compact = sh < 900 or sw < 1600      # display piccoli: finestra ridotta e controlli più compatti
        if self.compact:
            self.THUMB_W, self.THUMB_H = 240, 180
        self.min_w = 930 if self.compact else 980
        self.main_pos = (0, 0)
        self.follow_id = None
        self.docked = False
        self.expected = (0, 0)
        self.autofit = True               # finché non la tocchi, la cornice è grande quanto i riquadri (100%)
        self.low_path = None
        self.sort_col, self.sort_rev = None, False
        self.t_scale, self.t_off = 1.0, (0, 0)
        self.drag = None
        self.photos = {}
        self.closed = False
        self._pending = False
        self.out = queue.Queue()
        self.tasks = queue.Queue()
        self.cancel = threading.Event()
        self.batch_running = False
        self.pending = None               # impostazioni cambiate nella finestra principale, in attesa di applicarle
        self.pending_since = 0.0
        self.build_ui()
        threading.Thread(target=self.view_worker, daemon=True).start()
        self.refresh_rows()
        self.update_totals()
        first = self.tree.get_children()
        if first:
            self.tree.selection_set(first[0])
        self.poll()

    # ------------------------------------------------------------------ interfaccia
    def build_ui(self):
        win = self.win = tk.Toplevel(self.root)
        win.title("Anteprima della qualità - %s" % APP_NAME)
        win.minsize(640, 400)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(1, weight=1)
        win.bind("<Escape>", lambda e: self.close())
        for key, dx, dy in (("<Left>", -1, 0), ("<Right>", 1, 0), ("<Up>", 0, -1), ("<Down>", 0, 1)):
            win.bind(key, lambda e, dx=dx, dy=dy: self.key_move(e, dx, dy))
            win.bind("<Shift-%s>" % key[1:-1], lambda e, dx=dx * 10, dy=dy * 10: self.key_move(e, dx, dy))

        # --- fascia alta: elenco, miniatura con cornice, controlli e totali
        top = ttk.Frame(win, padding=(12, 10, 12, 0))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(2, weight=1)
        left = ttk.Frame(top)
        left.grid(row=0, column=0, sticky="ns")
        left.rowconfigure(1, weight=1)
        ttk.Label(left, text="Immagini da elaborare (%d)" % len(self.paths), font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        tf = ttk.Frame(left)
        tf.grid(row=1, column=0, sticky="nsew")
        tf.rowconfigure(0, weight=1)
        cols = ((("nome", "Nome", 80, "w"), ("prima", "Prima", 64, "e"), ("dopo", "Dopo", 66, "e"), ("qual", "Qual.", 44, "e"))
                if self.compact else
                (("nome", "Nome", 110, "w"), ("prima", "Prima", 72, "e"), ("dopo", "Dopo", 76, "e"), ("qual", "Qualità", 62, "e")))
        self.tree = ttk.Treeview(tf, columns=[c[0] for c in cols], show="headings", selectmode="browse", height=5 if self.compact else 8)
        for key, title, width, anchor in cols:
            self.tree.heading(key, text=title, command=lambda k=key: self.sort_by(k))
            self.tree.column(key, width=width, anchor=anchor, stretch=(key == "nome"))
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.tag_configure("sample", background=P("sample"), foreground=P("fg"))
        self.tree.tag_configure("low", foreground=P("low"))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        for i, p in enumerate(self.paths):
            self.tree.insert("", "end", iid=str(i), values=(os.path.basename(p), "", "", ""))

        bf = ttk.Frame(left)
        bf.grid(row=2, column=0, sticky="ew", pady=(6, 2))
        bf.columnconfigure((0, 1), weight=1, uniform="b")
        self.btn_all = ttk.Button(bf, text="Calcola tutte", command=self.toggle_all)
        self.btn_all.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn_sample = ttk.Button(bf, text="Controlla a campione", command=self.do_sample)
        self.btn_sample.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self.bar = ttk.Progressbar(left, mode="determinate")
        self.bar.grid(row=3, column=0, sticky="ew", pady=(2, 2))
        self.status = tk.StringVar(value="")
        ttk.Label(left, textvariable=self.status, wraplength=330, justify="left", style="Muted.TLabel").grid(
            row=4, column=0, sticky="w")

        self.left_col, self.narrow = left, False
        win.bind("<Configure>", self.on_win_configure, add="+")
        self.thumb = tk.Canvas(top, width=self.THUMB_W, height=self.THUMB_H, bg="#262626", highlightthickness=1,
                               highlightbackground="#8a8a8a")
        self.thumb._role = "thumb"
        self.thumb.grid(row=0, column=1, sticky="nw", padx=(14, 0))
        self.thumb.bind("<ButtonPress-1>", self.t_press)
        self.thumb.bind("<B1-Motion>", self.t_drag)
        self.thumb.bind("<Motion>", self.t_motion)
        self.thumb.bind("<MouseWheel>", self.t_wheel)
        self.thumb.bind("<Button-4>", lambda e: self.t_wheel(e, 1))
        self.thumb.bind("<Button-5>", lambda e: self.t_wheel(e, -1))
        ctl = ttk.Frame(top, padding=(16, 0, 0, 0))
        ctl.grid(row=0, column=2, sticky="nsew")
        ttk.Label(ctl, text="Cornice di controllo", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, columnspan=8, sticky="w")
        self.wvar, self.hvar = tk.StringVar(), tk.StringVar()
        ttk.Label(ctl, text="Larghezza:").grid(row=1, column=0, sticky="w", pady=4)
        sw = ttk.Spinbox(ctl, from_=8, to=30000, increment=10, textvariable=self.wvar, width=6, command=self.apply_fields)
        sw.grid(row=1, column=1, padx=(4, 10))
        ttk.Label(ctl, text="Altezza:").grid(row=1, column=2, sticky="w")
        sh = ttk.Spinbox(ctl, from_=8, to=30000, increment=10, textvariable=self.hvar, width=6, command=self.apply_fields)
        sh.grid(row=1, column=3, padx=(4, 4))
        ttk.Label(ctl, text="px").grid(row=1, column=4, sticky="w")
        btns = ttk.Frame(ctl)
        btns.grid(row=2, column=0, columnspan=8, pady=(0, 2), sticky="w")
        ttk.Button(btns, text="Pieno", width=7, command=self.frame_full).pack(side="left")
        ttk.Button(btns, text="Centro", width=7, command=self.frame_center).pack(side="left", padx=4)
        self.btn_fit = ttk.Button(btns, text="Riporta al 100%", width=15, command=self.frame_fit)
        self.btn_fit.pack(side="left")
        for w in (sw, sh):
            w.bind("<Return>", lambda e: self.apply_fields())
            w.bind("<FocusOut>", lambda e: self.apply_fields())
        self.dims = tk.StringVar()
        ttk.Label(ctl, textvariable=self.dims, style="Muted.TLabel").grid(row=3, column=0, columnspan=8, sticky="w")
        help_lbl = ttk.Label(ctl, wraplength=330, justify="left", style="Muted.TLabel", text=(
            "Trascina la cornice sulla miniatura per spostarla, i bordi e gli angoli per ridimensionarla. "
            "Ctrl + rotella cambia la dimensione, le frecce la spostano (con Maiusc di dieci pixel). "
            "I riquadri mostrano sempre la porzione nella cornice; lo zoom è indicato sotto."))
        if not self.compact:
            help_lbl.grid(row=4, column=0, columnspan=8, sticky="w", pady=(4, 6))
        box = tk.Frame(ctl, bg=P("box"), highlightbackground=P("border"), highlightthickness=1)
        box._role = "box"
        box.grid(row=5, column=0, columnspan=8, sticky="ew")
        self.lbl_before = tk.Label(box, bg=P("box"), fg=P("fg"), anchor="w", justify="left")
        self.lbl_after = tk.Label(box, bg=P("box"), fg=P("fg"), anchor="w", justify="left", wraplength=330)
        self.lbl_low = tk.Label(box, bg=P("box"), anchor="w", justify="left", fg=P("low"), wraplength=330)
        self.lbl_low._fgkey = "low"
        self.lbl_after._fgkey = "muted"
        for w in (self.lbl_before, self.lbl_after, self.lbl_low):
            w._role = "box"
            w.pack(fill="x", padx=8, pady=1)
        # --- riquadri prima / dopo, a tutta larghezza
        panes = ttk.Frame(win, padding=(12, 8, 12, 0))
        panes.grid(row=1, column=0, sticky="nsew")
        panes.columnconfigure((0, 1), weight=1, uniform="p")
        panes.rowconfigure(1, weight=1)
        self.hdr_o = tk.Label(panes, text="Originale", bg=P("hdr_o"), fg=P("fg"), anchor="w", padx=10, font=("Segoe UI", 9, "bold"))
        self.hdr_o._role = "hdr_o"
        self.hdr_r = tk.Label(panes, text="Dopo l'elaborazione", bg=P("hdr_r"), fg=P("fg"), anchor="w", padx=10,
                              font=("Segoe UI", 9, "bold"))
        self.hdr_r._role = "hdr_r"
        self.cv_o = tk.Canvas(panes, bg=P("canvas"), highlightthickness=1, highlightbackground="#8a8a8a", cursor="arrow")
        self.cv_r = tk.Canvas(panes, bg=P("canvas"), highlightthickness=1, highlightbackground="#8a8a8a", cursor="arrow")
        self.cv_o._role = self.cv_r._role = "canvas"
        self.info_o, self.info_r = tk.StringVar(), tk.StringVar()
        self.lbl_info_o = ttk.Label(panes, textvariable=self.info_o)
        self.lbl_info_r = ttk.Label(panes, textvariable=self.info_r)
        self.hdr_o.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=3)
        self.hdr_r.grid(row=0, column=1, sticky="ew", padx=(6, 0), ipady=3)
        self.cv_o.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=4)
        self.cv_r.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=4)
        self.lbl_info_o.grid(row=2, column=0, sticky="w")
        self.lbl_info_r.grid(row=2, column=1, sticky="w", padx=(6, 0))
        for cv in (self.cv_o, self.cv_r):
            cv.bind("<Configure>", lambda e: self.schedule_panes())

        # --- barra in basso
        bottom = ttk.Frame(win, padding=(12, 6, 12, 10))
        bottom.grid(row=2, column=0, sticky="ew")
        ttk.Button(bottom, text="Precedente", command=lambda: self.step(-1)).pack(side="left")
        self.where = tk.StringVar()
        ttk.Label(bottom, textvariable=self.where).pack(side="left", padx=10)  # (testo già accorciato)
        ttk.Button(bottom, text="Successiva", command=lambda: self.step(1)).pack(side="left")
        ttk.Button(bottom, text="Chiudi", width=12, command=self.close).pack(side="right")
        ttk.Label(bottom, style="Muted.TLabel", text="Impostazioni della finestra principale, aggiornate in automatico.").pack(side="right", padx=14)
        self.show_message("Nessuna immagine")
        self.draw_thumb()
        self.place_right()

    def place_right(self):
        """All'apertura attacca la finestra al bordo destro della principale, esattamente alla stessa
        altezza. Finché non la sposti a mano, la segue (effetto magnete)."""
        root, win = self.root, self.win
        root.update_idletasks()
        # display piccolo: se a destra non c'è posto, si sposta la principale a sinistra per tenerle affiancate
        rx, ry = root.winfo_x(), root.winfo_y()
        border = max(0, root.winfo_rootx() - rx)
        need = root.winfo_width() + 2 * border + self.min_w - border
        sw_ = root.winfo_screenwidth()
        if rx + need > sw_:
            root.geometry("+%d+%d" % (max(0, sw_ - need), max(0, ry)))
            root.update()
        win.update()
        placed = False
        if sys.platform == "win32":
            try:
                placed = self.place_win32()
            except Exception:
                placed = False
        if not placed:
            rx, ry = root.winfo_x(), root.winfo_y()
            border = max(0, root.winfo_rootx() - rx)
            outer_h = root.winfo_height() + (root.winfo_rooty() - ry) + border
            sw = root.winfo_screenwidth()
            width = max(640, min(1240, sw - (rx + root.winfo_width()) - 4))
            deco = (win.winfo_rooty() - win.winfo_y()) + border
            height = max(300, min(outer_h - deco, root.winfo_screenheight() - 80))
            x = rx + root.winfo_width()
            if x + width > sw:
                x = max(0, sw - width)
            win.geometry("%dx%d+%d+%d" % (width, height, x, ry))
        win.update_idletasks()
        self.main_pos = (root.winfo_x(), root.winfo_y())
        self.expected = (win.winfo_x(), win.winfo_y())
        self.docked = True
        self.follow_id = root.bind("<Configure>", self.on_main_configure, add="+")

    def place_win32(self):
        """Su Windows usa i rettangoli reali delle due finestre, così bordi e altezza coincidono al pixel."""
        import ctypes
        from ctypes import wintypes
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi

        def rects(w):
            h = user32.GetParent(w.winfo_id())
            r, v = wintypes.RECT(), wintypes.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            if dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(v), ctypes.sizeof(v)) != 0:
                v = r
            return h, r, v
        _, rm, vm = rects(self.root)
        hp, rp, vp = rects(self.win)
        left = vm.right - (vp.left - rp.left)
        top = rm.top
        sw = user32.GetSystemMetrics(0)
        height = min(rm.bottom - rm.top, user32.GetSystemMetrics(1) - 40)
        width = max(650, min(1260, sw - left - 4))
        if left + width > sw:
            left = max(0, sw - width)
        return bool(user32.SetWindowPos(hp, 0, left, top, width, height, 0x0014))

    def on_win_configure(self, event):
        """Finestra molto stretta: si nasconde la colonna dell'elenco per lasciare spazio a miniatura e controlli."""
        if event.widget is not self.win:
            return
        narrow = event.width < 860
        if narrow != self.narrow:
            self.narrow = narrow
            if narrow:
                self.left_col.grid_remove()
            else:
                self.left_col.grid()

    def follow_main(self):
        """Magnete: finché la finestra non viene spostata a mano segue la principale; dopo, è libera."""
        if self.closed or not self.docked:
            return
        cx, cy = self.win.winfo_x(), self.win.winfo_y()
        if abs(cx - self.expected[0]) > 6 or abs(cy - self.expected[1]) > 6:
            self.docked = False
            return
        x, y = self.root.winfo_x(), self.root.winfo_y()
        if (x, y) != self.main_pos:
            dx, dy = x - self.main_pos[0], y - self.main_pos[1]
            self.main_pos = (x, y)
            self.expected = (cx + dx, cy + dy)
            self.win.geometry("+%d+%d" % self.expected)

    def on_main_configure(self, event):
        if event.widget is self.root:
            self.follow_main()

    # ------------------------------------------------------------------ elenco
    def row_values(self, path):
        e = self.plan.get(path)
        after, qual = "—", "—"
        if e:
            size, scale, q, fmt = e
            after = ("" if path in self.exact else "~") + fmt_size(size)
            if fmt in LOSSY_SET:
                qual = str(q)
            if scale < 0.999:
                qual = "%s · %d%%" % (qual if qual != "—" else "pixel", round(scale * 100))
        return (os.path.basename(path), fmt_size(self.sizes.get(path, 0)), after, qual)

    def row_tags(self, path):
        tags = []
        if path in self.sample:
            tags.append("sample")
        if path == self.low_path:
            tags.append("low")
        return tuple(tags)

    def update_row(self, path):
        iid = str(self.index[path])
        self.tree.item(iid, values=self.row_values(path), tags=self.row_tags(path))

    def refresh_rows(self):
        for p in self.paths:
            self.update_row(p)

    def sort_by(self, col):
        self.sort_rev = (not self.sort_rev) if self.sort_col == col else False
        self.sort_col = col
        big = float("inf")

        def key(path):
            e = self.plan.get(path)
            if col == "nome":
                return os.path.basename(path).lower()
            if col == "prima":
                return self.sizes.get(path, 0)
            if col == "dopo":
                return e[0] if e else big
            return e[2] if e and e[3] in LOSSY_SET else big
        order = sorted(self.paths, key=key, reverse=self.sort_rev)
        for pos, p in enumerate(order):
            self.tree.move(str(self.index[p]), "", pos)

    def step(self, delta):
        items = self.tree.get_children()
        sel = self.tree.selection()
        if not items:
            return
        pos = items.index(sel[0]) if sel else -1
        new = items[min(max(pos + delta, 0), len(items) - 1)]
        self.tree.selection_set(new)
        self.tree.see(new)

    def next_path(self):
        items = self.tree.get_children()
        sel = self.tree.selection()
        if sel and sel[0] in items:
            pos = items.index(sel[0])
            if pos + 1 < len(items):
                return self.paths[int(items[pos + 1])]
        return None

    def update_totals(self):
        before_all = sum(self.sizes.get(p, 0) for p in self.paths)
        self.lbl_before.configure(text="Peso totale prima: %s" % fmt_size(before_all))
        known = [p for p in self.paths if p in self.plan]
        if not known:
            self.lbl_after._fgkey = "muted"
            self.lbl_after.configure(text="Peso totale dopo: non ancora calcolato", fg=P("muted"))
            self.lbl_low.configure(text="")
            return
        after_known = sum(self.plan[p][0] for p in known)
        before_known = sum(self.sizes.get(p, 0) for p in known) or 1
        complete = len(known) == len(self.paths)
        after = after_known if complete else after_known + after_known / before_known * (before_all - before_known)
        txt = ("Totale dopo: %s" if complete else "Totale previsto (stima): %s") % fmt_size(after)
        ckey = "ok"
        if self.s["total"]:
            txt += "  ·  limite %s" % fmt_size(self.s["total_bytes"])
            if complete and after > self.s["total_bytes"]:
                ckey = "err"
        self.lbl_after._fgkey = ckey
        self.lbl_after.configure(text=txt, fg=P(ckey))
        lossy = [p for p in known if self.plan[p][3] in LOSSY_SET]
        old = self.low_path
        self.low_path = min(lossy, key=lambda p: (self.plan[p][2], -self.plan[p][1])) if lossy else None
        if self.low_path:
            self.lbl_low.configure(text="Qualità più bassa: %s (%d)" % (
                os.path.basename(self.low_path), self.plan[self.low_path][2]))
        else:
            self.lbl_low.configure(text="")
        for p in {old, self.low_path}:
            if p:
                self.update_row(p)

    # ------------------------------------------------------------------ calcolo
    def watch_settings(self):
        """Controlla di continuo le impostazioni della finestra principale: se cambiano, l'anteprima si
        aggiorna subito (dopo un attimo di calma, così non ricalcola a ogni cifra digitata)."""
        new = self.app.collect_settings(silent=True)
        if new is None or new == self.s:
            self.pending = None
            return
        now = time.perf_counter()
        if new != self.pending:
            self.pending, self.pending_since = new, now
            self.status.set("Impostazioni cambiate: aggiorno l'anteprima...")
        elif now - self.pending_since >= 0.35:
            self.pending = None
            self.apply_settings(new)

    def apply_settings(self, new):
        self.s = new
        self.gen += 1
        if self.batch_running:
            self.cancel.set()
        self.plan.clear()
        self.exact.clear()
        self.sample.clear()
        self.low_path = None
        self.refresh_rows()
        self.update_totals()
        self.status.set("Impostazioni aggiornate: i risultati sono stati ricalcolati.")
        self.reload()

    def on_select(self):
        sel = self.tree.selection()
        if not sel:
            return
        self.cur = self.paths[int(sel[0])]
        self.reload()

    def reload(self):
        if self.cur is None:
            return
        self.token += 1
        self.view = None
        self.show_message("Calcolo in corso...")
        items = self.tree.get_children()
        pos = items.index(str(self.index[self.cur])) + 1 if str(self.index[self.cur]) in items else 0
        self.where.set("Immagine %d di %d  -  %s" % (pos, len(self.paths), short_name(self.cur, 70)))
        self.tasks.put((self.token, self.gen, self.cur, self.next_path(), dict(self.s)))

    def view_worker(self):
        while True:
            task = self.tasks.get()
            if task is None:
                return
            token, gen, path, nxt, s = task
            if token != self.token or gen != self.gen:
                continue
            try:
                entry = self.plan.get(path)
                if entry is None:
                    plan, errors = compute_plan([path], s, self.sizes)
                    if path not in plan:
                        raise RuntimeError(errors[0].split(": ", 1)[-1] if errors else "nessun risultato")
                    entry = plan[path]
                    self.out.put(("plan", gen, plan, not s["total"]))
                payload = build_view(path, s, entry)
                self.out.put(("view", token, path, entry, payload))
            except Exception as e:
                self.out.put(("error", token, friendly_error(e)))
                continue
            if nxt and nxt not in self.plan and token == self.token and gen == self.gen:  # prepara la successiva
                try:
                    plan, _ = compute_plan([nxt], s, self.sizes)
                    self.out.put(("plan", gen, plan, not s["total"]))
                except Exception:
                    pass

    def toggle_all(self):
        if self.batch_running:
            self.cancel.set()
            self.status.set("Annullamento in corso...")
            return
        self.start_batch(self.paths, True)

    def do_sample(self):
        n = len(self.paths)
        k = min(5, n)
        idx = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)}) if k > 1 else [0]
        subset = [self.paths[i] for i in idx]
        self.sample = set(subset)
        for p in subset:
            self.update_row(p)
        self.start_batch(subset, not self.s["total"])
        self.tree.selection_set(str(idx[0]))
        self.tree.see(str(idx[0]))

    def start_batch(self, subset, exact):
        self.cancel.clear()
        self.batch_running = True
        self.btn_all.configure(text="Annulla calcolo")
        self.btn_sample.configure(state="disabled")
        self.bar.configure(value=0, maximum=1)
        gen, s = self.gen, dict(self.s)

        def report(kind, val):
            if self.cancel.is_set():
                raise Cancelled()
            self.out.put(("batch", gen, kind, val))

        def work():
            try:
                plan, errors = compute_plan(subset, s, self.sizes, report)
                self.out.put(("batch_done", gen, plan, errors, exact, None))
            except Cancelled:
                self.out.put(("batch_done", gen, {}, [], exact, "cancelled"))
            except Exception as e:
                self.out.put(("batch_done", gen, {}, [], exact, friendly_error(e)))
        threading.Thread(target=work, daemon=True).start()

    def merge_plan(self, plan, exact):
        for p, e in plan.items():
            if p in self.exact and not exact:
                continue
            self.plan[p] = e
            if exact:
                self.exact.add(p)
            self.update_row(p)
        self.update_totals()

    def poll(self):
        if self.closed:
            return
        self.follow_main()
        try:
            while True:
                m = self.out.get_nowait()
                kind = m[0]
                if kind == "plan":
                    if m[1] == self.gen:
                        self.merge_plan(m[2], m[3])
                elif kind == "view":
                    if m[1] == self.token:
                        self.show_view(m[2], m[3], m[4])
                elif kind == "error":
                    if m[1] == self.token:
                        self.show_message("Non è possibile mostrare l'anteprima:\n%s" % m[2])
                elif kind == "batch":
                    if m[1] == self.gen:
                        if m[2] == "status":
                            self.status.set(m[3])
                        elif m[2] == "max":
                            self.bar.configure(maximum=max(1, m[3]), value=0)
                        elif m[2] == "progress":
                            self.bar.configure(value=m[3])
                elif kind == "batch_done":
                    self.batch_done(*m[1:])
        except queue.Empty:
            pass
        self.watch_settings()
        self.win.after(60, self.poll)

    def batch_done(self, gen, plan, errors, exact, problem):
        self.batch_running = False
        self.btn_all.configure(text="Calcola tutte")
        self.btn_sample.configure(state="normal")
        self.bar.configure(value=0)
        if gen != self.gen:
            return
        before = self.plan.get(self.cur)
        self.merge_plan(plan, exact)
        if problem == "cancelled":
            self.status.set("Calcolo annullato.")
        elif problem:
            self.status.set("Calcolo non riuscito.")
            messagebox.showwarning(APP_NAME, problem, parent=self.win)
        else:
            n = len(plan)
            self.status.set("Calcolate %d immagini%s." % (n, "" if exact else " (stime)"))
            if errors:
                messagebox.showwarning(APP_NAME, "Alcune immagini non sono state elaborate:\n\n" + "\n".join(errors[:10]),
                                       parent=self.win)
        if self.cur and self.plan.get(self.cur) != before:
            self.reload()

    # ------------------------------------------------------------------ cornice
    def set_frame(self, fx, fy, fw, fh, auto=False):
        v = self.view
        self.autofit = auto
        if v is None:
            return
        W, H = v.orig.size
        fw, fh = int(max(8, min(W, round(fw)))), int(max(8, min(H, round(fh))))
        if fw * fh > PREVIEW_MAX_AREA:
            r = math.sqrt(PREVIEW_MAX_AREA / (fw * fh))
            fw, fh = int(fw * r), int(fh * r)
        self.fw, self.fh = fw, fh
        self.fx = int(min(max(0, round(fx)), W - fw))
        self.fy = int(min(max(0, round(fy)), H - fh))
        self.rel = ((self.fx + fw / 2) / W, (self.fy + fh / 2) / H)
        self.update_fit_btn()
        self.wvar.set(str(fw))
        self.hvar.set(str(fh))
        self.draw_thumb()
        self.schedule_panes()

    def apply_fields(self):
        if self.view is None:
            return
        try:
            w, h = int(float(self.wvar.get())), int(float(self.hvar.get()))
        except ValueError:
            self.wvar.set(str(self.fw))
            self.hvar.set(str(self.fh))
            return
        if (w, h) != (self.fw, self.fh):
            cx, cy = self.fx + self.fw / 2, self.fy + self.fh / 2
            self.set_frame(cx - w / 2, cy - h / 2, w, h)

    def frame_full(self):
        if self.view:
            W, H = self.view.orig.size
            self.set_frame(0, 0, W, H)

    def fit_size(self):
        """Dimensioni della cornice che mostra la porzione esattamente al 100% (quanto i riquadri)."""
        v = self.view
        pw, ph = max(1, self.cv_o.winfo_width() - 2), max(1, self.cv_o.winfo_height() - 2)
        return min(pw, v.orig.width), min(ph, v.orig.height)

    def update_fit_btn(self):
        """"Riporta al 100%" è attivo solo se la cornice ha dimensioni diverse dal ritaglio al 100%:
        un semplice spostamento non lo attiva."""
        if self.view is None:
            state = "disabled"
        else:
            fw, fh = self.fit_size()
            state = "disabled" if abs(self.fw - fw) <= 1 and abs(self.fh - fh) <= 1 else "normal"
        self.btn_fit.configure(state=state)

    def frame_fit(self):
        """Cornice grande quanto i riquadri: così la porzione si vede esattamente al 100%."""
        if self.view:
            cx, cy = self.fx + self.fw / 2, self.fy + self.fh / 2
            w, h = max(8, self.cv_o.winfo_width() - 2), max(8, self.cv_o.winfo_height() - 2)
            self.set_frame(cx - w / 2, cy - h / 2, w, h, auto=True)

    def frame_center(self):
        if self.view:
            W, H = self.view.orig.size
            self.set_frame((W - self.fw) / 2, (H - self.fh) / 2, self.fw, self.fh)

    def key_move(self, event, dx, dy):
        if self.view is None or not isinstance(self.win.focus_get(), tk.Canvas):
            return
        self.set_frame(self.fx + dx, self.fy + dy, self.fw, self.fh)

    # --- miniatura
    def show_view(self, path, entry, payload):
        orig, res, box, size = payload
        v = self.view = types.SimpleNamespace(path=path, orig=orig, res=res, box=box, size=size, entry=entry)
        v.kx = res.width / max(1e-9, box[2] - box[0])
        v.ky = res.height / max(1e-9, box[3] - box[1])
        W, H = orig.size
        sc = min(self.THUMB_W / W, self.THUMB_H / H)
        tw, th = max(1, round(W * sc)), max(1, round(H * sc))
        small = orig.resize((tw, th), Image.BILINEAR, reducing_gap=2.0)
        self.t_scale = tw / W
        self.t_off = ((self.THUMB_W - tw) // 2, (self.THUMB_H - th) // 2)
        self.photos["thumb"] = ImageTk.PhotoImage(small)
        self.dims.set("Immagine originale: %d × %d px" % (W, H))
        full = self.fw >= W and self.fh >= H
        cx, cy = self.rel[0] * W, self.rel[1] * H
        fw, fh = (W, H) if full else (self.fw, self.fh)
        self.view = v
        self.set_frame(cx - fw / 2, cy - fh / 2, fw, fh, auto=self.autofit)
        self.base_o = "%d × %d px  ·  %s" % (W, H, fmt_size(self.sizes.get(path, 0)))
        plan = self.plan.get(path, entry)
        size_b, scale, q, fmt = plan
        before = max(1, self.sizes.get(path, 0))
        txt = "%d × %d px  ·  %s" % (res.width, res.height, fmt_size(size_b))
        if fmt in LOSSY_SET:
            txt += "  ·  qualità %d" % q
        else:
            txt += "  ·  %s, senza perdita di qualità" % OUT_BY_FMT[fmt][0]
        extra = []
        if size_b < before:
            extra.append("%d%% di peso in meno" % round(100 * (1 - size_b / before)))
        if path not in self.exact:
            extra.append("stima")
        self.base_r = txt + ("  ·  " + "  ·  ".join(extra) if extra else "")
        self.draw_panes()

    def draw_thumb(self):
        c = self.thumb
        c.delete("all")
        v = self.view
        if v is None:
            return
        ox, oy = self.t_off
        sc = self.t_scale
        W, H = v.orig.size
        c.create_image(ox, oy, image=self.photos["thumb"], anchor="nw")
        l, t = ox + self.fx * sc, oy + self.fy * sc
        r, b = l + self.fw * sc, t + self.fh * sc
        x0, y0, x1, y1 = ox, oy, ox + W * sc, oy + H * sc
        for rect in ((x0, y0, x1, t), (x0, b, x1, y1), (x0, t, l, b), (r, t, x1, b)):
            if rect[2] > rect[0] and rect[3] > rect[1]:
                c.create_rectangle(*rect, fill="black", stipple="gray50", outline="")
        bx = v.box
        if bx != (0, 0, W, H):  # modalità "riempi e ritaglia": area che resta nel risultato
            c.create_rectangle(ox + bx[0] * sc, oy + bx[1] * sc, ox + bx[2] * sc, oy + bx[3] * sc,
                               outline="#ffffff", dash=(3, 3))
        c.create_rectangle(l, t, r, b, outline="#ff7a1a", width=2)
        for hx, hy in ((l, t), (r, t), (l, b), (r, b), ((l + r) / 2, t), ((l + r) / 2, b), (l, (t + b) / 2), (r, (t + b) / 2)):
            c.create_rectangle(hx - 3, hy - 3, hx + 3, hy + 3, fill="#ffffff", outline="#333333")

    def t_hit(self, x, y):
        ox, oy = self.t_off
        sc = self.t_scale
        l, t = ox + self.fx * sc, oy + self.fy * sc
        r, b = l + self.fw * sc, t + self.fh * sc
        m = 6
        inx, iny = l - m <= x <= r + m, t - m <= y <= b + m
        mode = ""
        if abs(y - t) <= m and inx:
            mode += "t"
        elif abs(y - b) <= m and inx:
            mode += "b"
        if abs(x - l) <= m and iny:
            mode += "l"
        elif abs(x - r) <= m and iny:
            mode += "r"
        if mode:
            return mode
        return "move" if (l <= x <= r and t <= y <= b) else None

    CURSORS = {"l": "size_we", "r": "size_we", "t": "size_ns", "b": "size_ns", "tl": "size_nw_se", "br": "size_nw_se",
               "tr": "size_ne_sw", "bl": "size_ne_sw", "move": "fleur"}

    def t_motion(self, e):
        if self.view is None:
            return
        mode = self.t_hit(e.x, e.y)
        key = "".join(sorted(mode, key="tblr".index)) if mode and mode != "move" else mode
        key = {"lt": "tl", "rb": "br", "rt": "tr", "lb": "bl"}.get(key, key)
        self.thumb.configure(cursor=self.CURSORS.get(key, "arrow"))

    def t_press(self, e):
        if self.view is None:
            return
        self.thumb.focus_set()
        mode = self.t_hit(e.x, e.y)
        sc = self.t_scale
        if mode is None:  # clic fuori dalla cornice: la cornice si porta lì
            ox, oy = self.t_off
            self.set_frame((e.x - ox) / sc - self.fw / 2, (e.y - oy) / sc - self.fh / 2, self.fw, self.fh)
            mode = "move"
        self.drag = (mode, e.x, e.y, self.fx, self.fy, self.fw, self.fh)

    def t_drag(self, e):
        if self.view is None or not self.drag:
            return
        mode, sx, sy, fx, fy, fw, fh = self.drag
        sc = self.t_scale
        dx, dy = (e.x - sx) / sc, (e.y - sy) / sc
        W, H = self.view.orig.size
        if mode == "move":
            self.set_frame(fx + dx, fy + dy, fw, fh)
            return
        l, t, r, b = fx, fy, fx + fw, fy + fh
        if "l" in mode:
            l = min(max(0, l + dx), r - 8)
        if "r" in mode:
            r = max(min(W, r + dx), l + 8)
        if "t" in mode:
            t = min(max(0, t + dy), b - 8)
        if "b" in mode:
            b = max(min(H, b + dy), t + 8)
        self.set_frame(l, t, r - l, b - t)

    def t_wheel(self, e, direction=None):
        if self.view is None:
            return
        up = direction > 0 if direction is not None else e.delta > 0
        f = 1.1 if up else 1 / 1.1
        cx, cy = self.fx + self.fw / 2, self.fy + self.fh / 2
        w, h = self.fw * f, self.fh * f
        self.set_frame(cx - w / 2, cy - h / 2, w, h)

    # ------------------------------------------------------------------ riquadri
    def show_message(self, text):
        for cv in (self.cv_o, self.cv_r):
            cv.delete("all")
            cv.create_text(cv.winfo_width() // 2, cv.winfo_height() // 2, text=text, fill="#444", justify="center",
                           width=max(100, cv.winfo_width() - 40))
        self.info_o.set("")
        self.info_r.set("")
        self.thumb.delete("all")

    def schedule_panes(self):
        if not self._pending:
            self._pending = True
            self.win.after(12, self.draw_panes)

    def put(self, cv, img, x=None, y=None):
        w, h = cv.winfo_width(), cv.winfo_height()
        photo = ImageTk.PhotoImage(img)
        self.photos[str(cv)] = photo
        x = (w - img.width) // 2 if x is None else x
        y = (h - img.height) // 2 if y is None else y
        cv.delete("all")
        cv.create_image(x, y, image=photo, anchor="nw")
        return x, y

    def draw_panes(self):
        """Mostra la porzione dentro la cornice. Se sta nel riquadro è al 100%; se è più grande
        l'immagine si riduce per starci tutta (lo zoom è indicato sotto il riquadro)."""
        self._pending = False
        v = self.view
        if v is None or self.closed:
            return
        pw, ph = max(1, self.cv_o.winfo_width() - 2), max(1, self.cv_o.winfo_height() - 2)
        if self.autofit and pw > 20 and ph > 20 and (self.fw, self.fh) != (min(pw, v.orig.width), min(ph, v.orig.height)):
            # cornice non toccata: segue le dimensioni dei riquadri, così la porzione resta al 100%
            cx, cy = self.fx + self.fw / 2, self.fy + self.fh / 2
            self.set_frame(cx - pw / 2, cy - ph / 2, pw, ph, auto=True)
            return
        fx, fy, fw, fh = self.fx, self.fy, self.fw, self.fh
        bx, by = v.box[0], v.box[1]
        reg = (fx, fy, fx + fw, fy + fh)
        self.lbl_info_o.configure(wraplength=pw)
        self.lbl_info_r.configure(wraplength=pw)
        zo = min(1.0, pw / fw, ph / fh)
        self.put(self.cv_o, render_region(v.orig, 0, 0, 1, 1, reg, zo, zo))
        zx = zy = zo   # stessa porzione dell'originale, stesso ingrandimento
        self.put(self.cv_r, render_region(v.res, bx, by, v.kx, v.ky, reg, zx, zy))
        self.update_fit_btn()
        self.info_o.set("%s\nzoom %d%%" % (self.base_o, round(zo * 100)))
        zres = zo / max(v.kx, 1e-9)   # ingrandimento rispetto ai pixel del risultato
        same = "" if abs(v.kx - 1) < 0.001 else " (stessa porzione dell'originale)"
        self.info_r.set("%s\nzoom %d%%%s" % (self.base_r, round(zres * 100), same))

    # ------------------------------------------------------------------ chiusura
    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.root.unbind("<Configure>", self.follow_id)
        except Exception:
            pass
        self.cancel.set()
        self.tasks.put(None)
        self.app.preview = None
        self.win.destroy()

    def alive(self):
        return not self.closed


def run_selftest(log_path):
    """Prova automatica dell'eseguibile (la usa GitHub dopo averlo creato):
    ridimensionamento, limiti di peso, tutti i formati di uscita e trascinamento dei file."""
    import shutil
    import traceback
    lines, ok = [], [True]

    def check(name, cond):
        ok[0] = ok[0] and bool(cond)
        lines.append(("OK      " if cond else "ERRORE  ") + name)

    tmp = tempfile.mkdtemp(prefix="ri_prova_")
    try:
        src, out = os.path.join(tmp, "in"), os.path.join(tmp, "out")
        os.makedirs(src)
        img = Image.effect_noise((1600, 1200), 40).convert("RGB")
        img.save(os.path.join(src, "foto.jpg"), quality=95)
        img.save(os.path.join(src, "foto.png"))
        try:
            img.save(os.path.join(src, "foto.heic"), quality=90)
        except Exception as e:
            check("scrittura HEIC: %s" % e, False)
        jobs = [(os.path.join(src, f), out) for f in sorted(os.listdir(src))]
        base = dict(resize=True, tw=800, th=800, mode="fit", no_upscale=True, per_file=False, max_kb=100,
                    total=False, total_bytes=0, allow_shrink=True, out_fmt=ORIGINAL, weight_fmt="JPEG",
                    quality=85, suffix="_a")
        n, err, _, _ = process_all(jobs, base)
        check("ridimensionamento in pixel: %d di %d %s" % (n, len(jobs), err or ""), n == len(jobs) and not err)
        n, err, info, _ = process_all(jobs, dict(base, total=True, total_bytes=150 * 1024, suffix="_b"))
        tot = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out) if "_b" in f)
        check("peso totale 150 KB: %s" % info, n == len(jobs) and not err and tot <= 150 * 1024)
        # anteprima: il calcolo a secco deve dare gli stessi pesi dell'elaborazione vera
        try:
            paths = [j[0] for j in jobs]
            sizes = {pth: os.path.getsize(pth) for pth in paths}
            tot_s = dict(base, total=True, total_bytes=150 * 1024)
            plan, perr = compute_plan(paths, tot_s, sizes)
            check("anteprima: calcolo a secco uguale all'elaborazione vera (%d byte)" % tot,
                  not perr and sum(e[0] for e in plan.values()) == tot)
            orig, res, box, _ = build_view(paths[0], tot_s, plan[paths[0]])
            part = render_region(res, box[0], box[1], res.width / (box[2] - box[0]), res.height / (box[3] - box[1]),
                                 (100, 100, 300, 250), 1, 1)
            check("anteprima: originale %s, risultato %s, porzione %s" % (orig.size, res.size, part.size),
                  orig.size == (1600, 1200) and res.width <= 800 and part.size == (200, 150))

            def stop(kind, val):
                raise Cancelled()
            try:
                compute_plan(paths, tot_s, sizes, stop)
                check("anteprima: annullamento del calcolo", False)
            except Cancelled:
                check("anteprima: annullamento del calcolo", True)
        except Exception as e:
            check("anteprima: %s" % e, False)
        try:  # visualizzazione e uccellino della finestra Informazioni (servono uno schermo e Tk)
            r = tk.Tk()
            r.withdraw()
            ImageTk.PhotoImage(Image.new("RGB", (8, 8)), master=r)
            c = tk.Canvas(r, width=680, height=470)
            c.pack()
            bird = Bird(c, [(200, 480, 40), (260, 420, 90), (140, 540, 130)], (680, 470), random.Random(1))
            seen, bounds = set(), True
            for step_no in range(1200):
                if step_no == 400:
                    bird.call_to(500, 380)
                bird.update(0.04)
                seen.add(bird.state)
                bounds = bounds and -80 < bird.x < 760 and -60 < bird.y < 540
            check("uccellino: stati %s" % ", ".join(sorted(seen)), bounds and {"perched", "fly", "landing", "air"} <= seen)
            # finestra Informazioni: immagini, pezzi del passero e caratteri alle scale 100%, 125% e 150%
            for sc in (1.0, 1.25, 1.5):
                ia = build_info_art(sc)
                ib = InfoBird(sc)
                pose = dict(ax=INFO_REST_CENTER[0] * sc, ay=INFO_REST_CENTER[1] * sc, pivot=INFO_PIVOT, S=INFO_S_REST, rot=0.0,
                            fx=1.0, squash=1.0, o=0.0, flap=0.0, retr=0.0, blink=0, w=0.0)
                sprite = ib.render(pose)
                fly = ib.render(dict(pose, S=INFO_S_FLY, o=1.0, flap=30.0, retr=1.0, w=1.0, rot=9.0, blink=1))
                check("finestra Informazioni a scala %s" % sc, ia["size"] == (round(INFO_W * sc), round(INFO_H * sc))
                      and len(ia["perches"]) == 8 and set(ia["buttons"]) == {"update", "ok"} and len(ia["links"]) == 2
                      and sprite[0].getbbox() is not None and fly[0].getbbox() is not None
                      and info_patch(ia, (0, 0, 120, 80), sprite, 1.0).size == (120, 80) and ib.hit(
                          sprite[1][0] + sprite[0].width // 2, sprite[1][1] + sprite[0].height // 2 - 10))
            try:    # pacchetto di installazione: exe singolo, cartella, istruzioni, INSTALLA.bat, annullamento
                with tempfile.TemporaryDirectory() as pk:
                    fake = os.path.join(pk, "RidimensionaImmagini.exe")
                    with open(fake, "wb") as fh:
                        fh.write(b"MZ" + os.urandom(2000))
                    zp = os.path.join(pk, "p.zip")
                    make_install_package(zp, ("file", fake))
                    with zipfile.ZipFile(zp) as zf_test:     # chiuso subito: su Windows un file aperto non si cancella
                        zn = zf_test.namelist()
                        bat = zf_test.read("INSTALLA.bat")
                        ist = zf_test.read(PKG_ZIP_INSTRUCTIONS).decode("utf-8-sig")
                    ev = threading.Event()
                    ev.set()
                    try:
                        make_install_package(os.path.join(pk, "q.zip"), ("file", fake), stop=ev)
                        cancelled = False
                    except Cancelled:
                        cancelled = not os.path.exists(os.path.join(pk, "q.zip")) and not os.path.exists(os.path.join(pk, "q.zip.parte"))
                    flags = (len(zn) == 5, PKG_FOLDER + "/RidimensionaImmagini.exe" in zn, bat.isascii(),
                             b"\r\n" in bat, cancelled, "Python" not in ist and "C:\\Portable" in ist,
                             (package_source() is None) == (not getattr(sys, "frozen", False)))
                    check("pacchetto di installazione", all(flags))
            except Exception:
                check("pacchetto di installazione:\n" + traceback.format_exc(), False)
            b2 = Bird(c, [(800, 1000, 700)], ia["size"], random.Random(2))
            b2.launch(100, 100)
            for _ in range(14):
                b2.update(0.04)
            b2.hold = True
            for _ in range(20):                    # il tempo di frenare
                b2.update(0.04)
            hx0, hy0, st0 = b2.x, b2.y, b2.state
            for _ in range(60):
                b2.update(0.04)
            check("uccellino: parte in volo e si ferma sul posto",
                  st0 in ("takeoff", "fly", "air") and b2.state == st0 and math.hypot(b2.x - hx0, b2.y - hy0) < 4)
            r.destroy()
        except Exception as e:
            check("anteprima e uccellino (Tk): %s" % e, False)
        small = img.resize((64, 48))
        for label, fmt, _ext, _q, _a in OUT_FORMATS:
            try:
                check("formato %s" % label, len(encode(small, fmt, 80)) > 0)
            except Exception as e:
                check("formato %s: %s" % (label, e), False)
        if HAS_DND:  # trascinamento dei file: serve la libreria tkdnd inclusa nel programma
            try:
                r = TkinterDnD.Tk()
                r.withdraw()
                r.destroy()
                check("trascinamento dei file (tkdnd)", True)
            except Exception as e:
                check("trascinamento dei file (tkdnd): %s" % e, False)
        else:
            check("trascinamento dei file: libreria tkinterdnd2 assente", False)
        check("icona del programma presente", os.path.exists(resource_path("RidimensionaImmagini.ico"))
              and os.path.exists(resource_path("icona.png")))
        check("rilevamento installazione (non installato qui)", is_installed() in (False, True))
        try:
            tmp = tempfile.mkdtemp()
            os.makedirs(os.path.join(tmp, "A", "B"))
            for rel in ("A/1.jpg", "A/B/2.png", "solo.jpg"):
                Image.new("RGB", (4, 4)).save(os.path.join(tmp, rel))
            items = [{"kind": "folder", "path": os.path.join(tmp, "A")}, {"kind": "file", "path": os.path.join(tmp, "A", "1.jpg")},
                     {"kind": "file", "path": os.path.join(tmp, "solo.jpg")}]
            j1 = make_jobs(items, "", True, True)
            j2 = make_jobs(items[:1], "", False, True)
            j3 = make_jobs(items[:1], os.path.join(tmp, "out"), True, False)
            check("elenco unico: file e cartella insieme, senza doppioni (%d)" % len(j1), len(j1) == 3)
            check("elenco unico: struttura delle sottocartelle mantenuta",
                  any(d.endswith(os.path.join("A_ridimensionate", "B")) for _, d in j1))
            check("elenco unico: senza sottocartelle (%d)" % len(j2), len(j2) == 1)
            check("elenco unico: struttura non mantenuta", all(d == os.path.join(tmp, "out") for _, d in j3))
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception as e:
            check("elenco unico: %s" % e, False)
        try:
            sp = make_splash_image(1.0)
            check("schermata di avvio disegnata (%dx%d)" % sp.size, sp.size == (580, 262))
        except Exception as e:
            check("schermata di avvio: %s" % e, False)
        lines.append("INFO    percorso del programma: %s" % program_path())
        lines.append("INFO    cartella dei componenti: %s" % components_dir())
        if IS_NUITKA:  # la pulizia deve eliminare i componenti delle versioni precedenti, non quelli in uso
            old = os.path.join(os.path.dirname(components_dir()), "0.0.1.0")
            os.makedirs(os.path.join(old, "prova"), exist_ok=True)
            clean_old_extractions()
            check("pulizia dei componenti delle versioni precedenti",
                  not os.path.exists(old) and os.path.isdir(components_dir()))
        elif IS_PACKAGED and os.environ.get("LOCALAPPDATA"):  # cartella lasciata dalle versioni Nuitka
            os.makedirs(os.path.join(nuitka_cache_dir(), "0.9.9.0", "prova"), exist_ok=True)
            clean_old_extractions()
            check("pulizia dei componenti lasciati dalle versioni 0.9.8 e 0.9.9",
                  not os.path.exists(nuitka_cache_dir()))
        # temi: le due palette hanno le stesse voci e i colori sono valori esadecimali
        try:
            check("temi: palette complete", set(PALETTES["chiaro"]) == set(PALETTES["scuro"]) and
                  all(len(v) == 7 and v.startswith("#") for t in PALETTES.values() for v in t.values()))
            check("tema Automatico: su questo sistema è un tema valido", windows_uses_dark() in (True, False))
        except Exception:
            check("temi:\n" + traceback.format_exc(), False)
        # novità 0.19: nomi, nitidezza, dati della foto, file già presenti
        try:
            o2 = os.path.join(tmp, "out19")
            s19 = dict(base, max_kb=0, out_fmt=ORIGINAL, name_mode="new", new_name="p_", sharpen="Media",
                       rotate=True, strip_data=True, strip_gps=True)
            r19 = process_all([(os.path.join(src, "foto.jpg"), o2)], s19)
            check("nuovo nome + numero e nitidezza", r19[0] == 1 and os.path.isfile(os.path.join(o2, "p_001.jpg")))
            r19 = process_all([(os.path.join(src, "foto.jpg"), o2)], dict(s19, _conflict=lambda p: "both"))
            check("file già presente: tieni entrambi", os.path.isfile(os.path.join(o2, "p_001_1.jpg")))
            r20 = process_all([(os.path.join(src, "foto.jpg"), o2)], dict(s19, resize=False, name_mode="suffix",
                              suffix="_x", skip_ok=True, sharpen=None, strip_data=True, strip_gps=True, _log=[]))
            check("salta le immagini già a posto (foto senza dati: saltata)", r20[0] == 0)
            r20 = process_all([(os.path.join(src, "foto.jpg"), o2)], dict(s19, resize=False, name_mode="suffix",
                              suffix="_y", skip_ok=True, sharpen=None, strip_data=False, strip_gps=False, _log=[]))
            check("salto selezionabile anche senza criteri", r20[0] == 0 and "nessuna modifica" in r20[2])
            rep = make_report(dict(s19), [("ok", "a.jpg", "b.jpg", 2048, 1024)], [], "Completato", time.time())
            check("rapporto finale", "a.jpg" in rep and "RISULTATO" in rep)
            check("caratteri non validi nei nomi", invalid_name_text("a:b") is not None and invalid_name_text("ok") is None)
        except Exception:
            check("novità 0.19:\n" + traceback.format_exc(), False)
    except Exception:
        check("errore imprevisto:\n" + traceback.format_exc(), False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    lines.append("TUTTO OK" if ok[0] else "PROBLEMI")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("%s %s\n" % (APP_NAME, APP_VERSION) + "\n".join(lines) + "\n")
    return 0 if ok[0] else 1


def main():
    global SKIP_STARTUP_CHECK, HAS_DND
    if len(sys.argv) >= 3 and sys.argv[1] == "--autotest":
        sys.exit(run_selftest(sys.argv[2]))
    # --misura-avvio <file>: scrive nel file quando la finestra è pronta e si chiude (misura del tempo di apertura)
    measure = sys.argv[2] if len(sys.argv) >= 3 and sys.argv[1] == "--misura-avvio" else None
    SKIP_STARTUP_CHECK = bool(measure)
    set_dpi_aware()
    root = EARLY_ROOT
    if root is not None:  # creata subito con la schermata di avvio: si aggiunge il trascinamento dei file
        if HAS_DND:
            try:
                root.TkdndVersion = TkinterDnD._require(root)
            except Exception:
                HAS_DND = False
    elif HAS_DND:
        try:
            root = TkinterDnD.Tk()
        except Exception:  # componente del trascinamento non disponibile: si continua senza
            HAS_DND = False
    if root is None:
        root = tk.Tk()
    try:
        App(root)
    finally:
        close_splash()  # prima di qualsiasi messaggio di avvio
        root.deiconify()
    if measure:
        def ready():
            root.update()
            with open(measure, "w", encoding="utf-8") as f:
                f.write("pronto\n")
            root.after(300, root.destroy)
        root.after(1, ready)
    else:
        threading.Thread(target=clean_old_extractions, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    main()
