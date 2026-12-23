# -*- mode: python ; coding: utf-8 -*-
# Configurazione di PyInstaller. Di norma crea la cartella dist\RidimensionaImmagini (usata dal Setup);
# con la variabile d'ambiente RI_ONEFILE=1 crea invece il singolo RidimensionaImmagini.exe.
# (usata da Crea_EXE.bat e dalla creazione automatica su GitHub).
# Esegui prima "python crea_version_info.py", poi "python -m PyInstaller --noconfirm --clean RidimensionaImmagini.spec".
import os
from PyInstaller.utils.hooks import collect_all

ONEFILE = os.environ.get("RI_ONEFILE") == "1"

datas, binaries, hiddenimports = [("RidimensionaImmagini.ico", "."), ("icona.png", "."), ("font", "font"), ("info", "info")], [], ["PIL.ImageTk", "PIL._imagingtk", "PIL._tkinter_finder"]
for pkg in ("tkinterdnd2", "pillow_heif"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Librerie che il programma non usa, anche se fossero installate sul computer che crea l'exe
# (es. PyMuPDF, usata fino alla 0.9.10 per i PDF, o numpy, che Pillow cerca facoltativamente).
EXCLUDES = ["pymupdf", "fitz", "numpy", "onnxruntime", "networkx", "pandas",
            "matplotlib", "scipy", "IPython", "yaml", "tabulate", "psutil"]

a = Analysis(
    ["RidimensionaImmagini.py"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=EXCLUDES,
)


def unused(path):
    path = path.replace("\\", "/")
    return path.startswith(("pymupdf/", "pymupdf4llm/", "onnxruntime/", "numpy/", "numpy.libs/"))


a.datas = [x for x in a.datas if not unused(x[0])]
a.binaries = [x for x in a.binaries if not unused(x[0])]

pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="RidimensionaImmagini",
        console=False,
        version="version_info.txt",
        icon="RidimensionaImmagini.ico",
        upx=False,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="RidimensionaImmagini",
        console=False,
        version="version_info.txt",
        icon="RidimensionaImmagini.ico",
        upx=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name="RidimensionaImmagini", upx=False)
