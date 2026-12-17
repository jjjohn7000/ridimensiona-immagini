# -*- coding: utf-8 -*-
"""Ingrandimento delle immagini con l'intelligenza artificiale (Real-ESRGAN, licenza BSD-3-Clause).

Modulo indipendente dal resto del programma, pensato per essere riusato anche da altri programmi.
Funziona in locale con ONNX Runtime (scheda video con DirectML se c'è, altrimenti il processore).
Livelli: "veloce" (modello piccolo, incluso nel programma) e "qualita" (modello più grande, che si scarica
una volta sola nella cartella dei modelli dell'utente).
"""
import hashlib
import os
import sys
import tempfile
import urllib.request

from PIL import Image

BASE_URL = "https://raw.githubusercontent.com/jjjohn7000/ridimensiona-immagini/main/modelli/"
MODELLI = {
    "veloce": {"file": "realesr-general-x4v3.onnx", "sha256": "51b23d31b6b0be7919f7c9dfa7db89d2dfc06c3f4df5f08911f8b040f964c44d",
               "size": 4859562, "tile": 192, "nome": "Veloce"},
    "qualita": {"file": "RealESRGAN_x4plus.onnx", "sha256": "e519bea0e8d6bd7f665b51752ce466509a99b461c48189b44f628699991cb0a7",
                "size": 33523440, "tile": 128, "nome": "Qualità"},
}
LIVELLI = ("veloce", "qualita")
PAD = 16          # pixel di contesto attorno a ogni tassello, per non vedere le giunzioni
NATIVA = 4        # i modelli ingrandiscono 4 volte
LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

_sessions = {}
_cache_mem = {}   # ultima immagine ingrandita tenuta in memoria: chiave -> immagine


class IAError(Exception):
    pass


def dir_modelli():
    """Cartella dei modelli scaricati (uguale per tutti i programmi che usano questo modulo)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Ridimensiona Immagini", "modelli")


def _incluso(nome, aggiuntive=()):
    """Cerca il file accanto al programma (cartella 'modelli')."""
    basi = list(aggiuntive)
    basi.append(getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__)))
    for b in basi:
        if b:
            p = os.path.join(b, "modelli", nome)
            if os.path.isfile(p):
                return p
    return None


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def percorso_modello(livello):
    """Percorso del modello se è disponibile in questo PC, altrimenti None."""
    m = MODELLI[livello]
    p = _incluso(m["file"])
    if p and os.path.getsize(p) == m["size"]:
        return p
    p = os.path.join(dir_modelli(), m["file"])
    if os.path.isfile(p) and os.path.getsize(p) == m["size"]:
        return p
    return None


def disponibile(livello):
    return percorso_modello(livello) is not None


def da_scaricare(livello):
    """Dimensione in byte da scaricare (0 se il modello è già disponibile)."""
    return 0 if disponibile(livello) else MODELLI[livello]["size"]


def scarica(livello, progresso=None):
    """Scarica il modello (una volta sola) e ne controlla l'integrità. progresso(byte_scaricati, byte_totali)."""
    m = MODELLI[livello]
    cartella = dir_modelli()
    os.makedirs(cartella, exist_ok=True)
    dest = os.path.join(cartella, m["file"])
    tmp = dest + ".parte"
    errore = None
    for url in (BASE_URL + m["file"], "https://github.com/jjjohn7000/ridimensiona-immagini/raw/main/modelli/" + m["file"]):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RidimensionaImmagini"})
            with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
                fatto = 0
                while True:
                    blocco = r.read(1 << 18)
                    if not blocco:
                        break
                    f.write(blocco)
                    fatto += len(blocco)
                    if progresso:
                        progresso(fatto, m["size"])
            if os.path.getsize(tmp) != m["size"] or _sha256(tmp) != m["sha256"]:
                raise IAError("il file scaricato non è integro")
            os.replace(tmp, dest)
            return dest
        except Exception as e:
            errore = errore or e  # si segnala il primo problema
            try:
                os.remove(tmp)
            except OSError:
                pass
    raise IAError(str(errore))


def provider():
    """Scheda video (DirectML) se disponibile, altrimenti il processore."""
    import onnxruntime as ort
    av = ort.get_available_providers()
    return ["DmlExecutionProvider", "CPUExecutionProvider"] if "DmlExecutionProvider" in av else ["CPUExecutionProvider"]


def _crea_sessione(path, providers):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    if "DmlExecutionProvider" in providers:  # impostazioni richieste dalla scheda video
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return ort.InferenceSession(path, opts, providers=providers)


def _scheda_affidabile(sess_dml, path):
    """Prova la scheda video su un piccolo tassello e la confronta col processore: se i risultati non coincidono non si usa."""
    import numpy as np
    try:
        cpu = _crea_sessione(path, ["CPUExecutionProvider"])
        x = (np.random.RandomState(1).rand(1, 3, 40, 40)).astype(np.float32)
        nome = cpu.get_inputs()[0].name
        a = cpu.run(None, {nome: x})[0]
        b = sess_dml.run(None, {nome: x})[0]
        return a.shape == b.shape and float(np.abs(a - b).max()) < 0.05
    except Exception:
        return False


def _sessione(livello):
    if livello not in _sessions:
        p = percorso_modello(livello)
        if p is None:
            raise IAError("il modello di ingrandimento (%s) non è disponibile" % MODELLI[livello]["nome"])
        sess = None
        prov = provider()
        if "DmlExecutionProvider" in prov:
            try:
                sess = _crea_sessione(p, prov)
                if not _scheda_affidabile(sess, p):
                    sess = None
            except Exception:
                sess = None
        _sessions[livello] = sess or _crea_sessione(p, ["CPUExecutionProvider"])
    return _sessions[livello]


def _esegui(livello, arr):
    """arr: (h, w, 3) uint8 -> (4h, 4w, 3) uint8. Se la scheda video dà problemi si ripiega sul processore."""
    import numpy as np
    x = arr.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    sess = _sessione(livello)
    try:
        y = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]
    except Exception:
        if "DmlExecutionProvider" not in sess.get_providers():
            raise
        _sessions[livello] = sess = _crea_sessione(percorso_modello(livello), ["CPUExecutionProvider"])
        y = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]
    return (y.transpose(1, 2, 0).clip(0, 1) * 255.0 + 0.5).astype(np.uint8)


def ingrandisci(im, dim_finali, riquadro, livello, progresso=None, annulla=None):
    """Ingrandisce la parte `riquadro` (sinistra, alto, destra, basso) di `im` fino alle dimensioni finali
    `dim_finali` = (larghezza, altezza). Si lavora a tasselli e ogni tassello va subito alla misura finale,
    così la memoria usata resta quella dell'immagine finita. progresso(percentuale 0-100). annulla(): True per fermarsi."""
    import numpy as np
    _sessione(livello)  # se il modello manca, l'errore compare subito
    tile = MODELLI[livello]["tile"]
    tw, th = dim_finali
    alpha = None
    if im.mode in ("RGBA", "LA"):
        alpha = im.getchannel("A")
    modo = im.mode
    rgb = im.convert("RGB")
    arr = np.asarray(rgb)
    H, W = arr.shape[:2]
    x0b, y0b, x1b, y1b = riquadro
    cx0, cy0 = int(max(0, np.floor(x0b))), int(max(0, np.floor(y0b)))
    cx1, cy1 = int(min(W, np.ceil(x1b))), int(min(H, np.ceil(y1b)))
    fx, fy = tw / (x1b - x0b), th / (y1b - y0b)
    out = Image.new("RGB", (tw, th))
    xs = list(range(cx0, cx1, tile))
    ys = list(range(cy0, cy1, tile))
    totale, fatti = len(xs) * len(ys), 0
    for y in ys:
        for x in xs:
            if annulla and annulla():
                raise IAError("annullato")
            xa, ya = x, y
            xb, yb = min(cx1, x + tile), min(cy1, y + tile)
            px0, py0 = max(0, xa - PAD), max(0, ya - PAD)
            px1, py1 = min(W, xb + PAD), min(H, yb + PAD)
            t4 = Image.fromarray(_esegui(livello, arr[py0:py1, px0:px1]))
            # zona del tassello (senza il contorno di contesto) nelle coordinate dell'immagine ingrandita 4 volte
            box = ((xa - px0) * NATIVA, (ya - py0) * NATIVA, (xb - px0) * NATIVA, (yb - py0) * NATIVA)
            ox0, oy0 = round((xa - x0b) * fx), round((ya - y0b) * fy)
            ox1, oy1 = round((xb - x0b) * fx), round((yb - y0b) * fy)
            ox0, oy0 = max(0, ox0), max(0, oy0)
            ox1, oy1 = min(tw, ox1), min(th, oy1)
            if ox1 > ox0 and oy1 > oy0:
                out.paste(t4.resize((ox1 - ox0, oy1 - oy0), LANCZOS, box=box), (ox0, oy0))
            fatti += 1
            if progresso:
                progresso(int(100 * fatti / totale))
    if alpha is not None:
        a = alpha.resize((tw, th), LANCZOS, box=(x0b, y0b, x1b, y1b))
        out = out.convert("RGBA")
        out.putalpha(a)
        if modo == "LA":
            out = out.convert("LA")
    elif modo == "L":
        out = out.convert("L")
    return out


# --------------------------------------------------------------------------- memoria su disco per le immagini già ingrandite

def cartella_cache():
    p = os.path.join(tempfile.gettempdir(), "RidimensionaImmagini_ia")
    os.makedirs(p, exist_ok=True)
    return p


def chiave(path, livello, dim, riquadro):
    try:
        st = os.stat(path)
        base = "%s|%d|%d|%s|%s|%s" % (os.path.abspath(path), st.st_size, st.st_mtime_ns, livello, dim,
                                      tuple(round(v, 3) for v in riquadro))
    except OSError:
        base = "%s|%s|%s|%s" % (path, livello, dim, riquadro)
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def ingrandisci_con_memoria(path, im, dim, riquadro, livello, progresso=None, annulla=None):
    """Come ingrandisci(), ma se la stessa immagine è già stata ingrandita con le stesse impostazioni riusa il risultato."""
    k = chiave(path, livello, dim, riquadro)
    if k in _cache_mem:
        return _cache_mem[k]
    f = os.path.join(cartella_cache(), k + ".png")
    if os.path.isfile(f):
        try:
            with Image.open(f) as c:
                c.load()
                res = c.copy()
            _cache_mem.clear()
            _cache_mem[k] = res
            return res
        except Exception:
            pass
    res = ingrandisci(im, dim, riquadro, livello, progresso, annulla)
    try:
        res.save(f, format="PNG", compress_level=1)
    except Exception:
        pass
    _cache_mem.clear()
    _cache_mem[k] = res
    return res


def svuota_memoria():
    """Elimina le immagini ingrandite tenute da parte (fine dell'elaborazione)."""
    _cache_mem.clear()
    try:
        d = cartella_cache()
        for n in os.listdir(d):
            if n.endswith(".png"):
                try:
                    os.remove(os.path.join(d, n))
                except OSError:
                    pass
    except OSError:
        pass
