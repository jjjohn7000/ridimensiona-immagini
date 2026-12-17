# -*- coding: utf-8 -*-
"""Crea i modelli ONNX usati da "Ingrandisci con IA" a partire dai pesi ufficiali di Real-ESRGAN (licenza BSD-3-Clause).

Non serve PyTorch: i pesi (.pth) si leggono direttamente e il grafo ONNX si costruisce a mano.
Si usa solo se si vogliono rifare i modelli; i file prodotti stanno già nel progetto (cartella "modelli").

Uso:  python crea_modelli.py <cartella con i .pth> <cartella di uscita>
Pesi:  https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth
       https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth
Richiede: numpy, onnx.
"""
import collections
import hashlib
import os
import pickle
import sys
import zipfile

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper


# --------------------------------------------------------------------------- lettura dei pesi .pth senza PyTorch

class _Storage:
    def __init__(self, arr):
        self.arr = arr


def load_pth(path):
    """Legge un file .pth di PyTorch (archivio zip con pickle) e restituisce {nome: array numpy float32}."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    prefix = names[0].split("/")[0]
    dtypes = {"FloatStorage": np.float32, "HalfStorage": np.float16, "DoubleStorage": np.float64}

    def rebuild(storage, offset, size, stride, *_):
        n = int(np.prod(size)) if len(size) else 1
        a = storage.arr[offset:offset + n]
        return a.reshape(size) if len(size) else a

    class U(pickle.Unpickler):
        def find_class(self, module, name):
            if name == "_rebuild_tensor_v2":
                return rebuild
            if name in dtypes:
                return name
            if module == "collections" and name == "OrderedDict":
                return collections.OrderedDict
            if module == "torch" and name == "Size":
                return tuple
            return super().find_class(module, name)

        def persistent_load(self, pid):
            _, kind, key, _loc, _n = pid
            data = z.read("%s/data/%s" % (prefix, key))
            return _Storage(np.frombuffer(data, dtype=dtypes[kind]).astype(np.float32))

    obj = U(z.open("%s/data.pkl" % prefix)).load()
    for k in ("params_ema", "params"):
        if isinstance(obj, dict) and k in obj:
            obj = obj[k]
            break
    return {k: np.asarray(v, dtype=np.float32) for k, v in obj.items()}


# --------------------------------------------------------------------------- costruzione del grafo

class Graph:
    def __init__(self, half=False):
        """half=True: i pesi dei filtri si salvano in mezza precisione (file grande la metà); il calcolo resta a
        precisione piena perché ONNX Runtime li riconverte appena apre il modello."""
        self.nodes, self.inits, self.n = [], [], 0
        self.half = half

    def name(self, base):
        self.n += 1
        return "%s_%d" % (base, self.n)

    def const(self, arr, base="c"):
        nm = self.name(base)
        self.inits.append(numpy_helper.from_array(np.asarray(arr), nm))
        return nm

    def weights(self, w):
        if not self.half:
            return self.const(w, "w")
        h = self.const(w.astype(np.float16), "wh")
        out = self.name("w")
        self.nodes.append(helper.make_node("Cast", [h], [out], to=TensorProto.FLOAT))
        return out

    def conv(self, x, w, b):
        out = self.name("conv")
        self.nodes.append(helper.make_node("Conv", [x, self.weights(w), self.const(b, "b")], [out],
                                           pads=[1, 1, 1, 1], kernel_shape=[3, 3]))
        return out

    def prelu(self, x, slope):
        out = self.name("prelu")
        self.nodes.append(helper.make_node("PRelu", [x, self.const(slope.reshape(-1, 1, 1), "s")], [out]))
        return out

    def lrelu(self, x, alpha=0.2):
        out = self.name("lrelu")
        self.nodes.append(helper.make_node("LeakyRelu", [x], [out], alpha=alpha))
        return out

    def add(self, a, b):
        out = self.name("add")
        self.nodes.append(helper.make_node("Add", [a, b], [out]))
        return out

    def mul(self, a, k):
        out = self.name("mul")
        self.nodes.append(helper.make_node("Mul", [a, self.const(np.array(k, dtype=np.float32), "k")], [out]))
        return out

    def concat(self, xs):
        out = self.name("cat")
        self.nodes.append(helper.make_node("Concat", xs, [out], axis=1))
        return out

    def up(self, x, f):
        out = self.name("up")
        self.nodes.append(helper.make_node(
            "Resize", [x, "", self.const(np.array([1, 1, f, f], dtype=np.float32), "sc")], [out],
            mode="nearest", coordinate_transformation_mode="asymmetric", nearest_mode="floor"))
        return out

    def shuffle(self, x, r):
        out = self.name("shuf")
        self.nodes.append(helper.make_node("DepthToSpace", [x], [out], blocksize=r, mode="CRD"))
        return out

    def finish(self, out, path):
        inp = helper.make_tensor_value_info("input", TensorProto.FLOAT, ["N", 3, "H", "W"])
        outp = helper.make_tensor_value_info(out, TensorProto.FLOAT, ["N", 3, "OH", "OW"])
        g = helper.make_graph(self.nodes, "realesrgan", [inp], [outp], self.inits)
        m = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)])
        m.ir_version = 8
        onnx.checker.check_model(m)
        onnx.save(m, path)


def build_compact(w, path, num_conv=32, upscale=4):
    """realesr-general-x4v3 (SRVGGNetCompact)."""
    g = Graph()
    x = "input"
    i = 0
    x = g.conv(x, w["body.%d.weight" % i], w["body.%d.bias" % i])
    x = g.prelu(x, w["body.%d.weight" % (i + 1)])
    i = 2
    for _ in range(num_conv):
        x = g.conv(x, w["body.%d.weight" % i], w["body.%d.bias" % i])
        x = g.prelu(x, w["body.%d.weight" % (i + 1)])
        i += 2
    x = g.conv(x, w["body.%d.weight" % i], w["body.%d.bias" % i])
    out = g.add(g.shuffle(x, upscale), g.up("input", upscale))
    g.finish(out, path)


def build_rrdb(w, path, num_block=23):
    """RealESRGAN_x4plus (RRDBNet)."""
    g = Graph(half=True)

    def cv(x, key):
        return g.conv(x, w[key + ".weight"], w[key + ".bias"])

    def rdb(x, p):
        xs = [x]
        for k in range(1, 5):
            xs.append(g.lrelu(cv(g.concat(xs) if len(xs) > 1 else x, "%s.conv%d" % (p, k))))
        x5 = cv(g.concat(xs), "%s.conv5" % p)
        return g.add(g.mul(x5, 0.2), x)

    feat = cv("input", "conv_first")
    y = feat
    for b in range(num_block):
        p = "body.%d" % b
        o = y
        for r in (1, 2, 3):
            o = rdb(o, "%s.rdb%d" % (p, r))
        y = g.add(g.mul(o, 0.2), y)
    feat = g.add(feat, cv(y, "conv_body"))
    feat = g.lrelu(cv(g.up(feat, 2), "conv_up1"))
    feat = g.lrelu(cv(g.up(feat, 2), "conv_up2"))
    out = cv(g.lrelu(cv(feat, "conv_hr")), "conv_last")
    g.finish(out, path)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(dst, exist_ok=True)
    jobs = [("realesr-general-x4v3.pth", "realesr-general-x4v3.onnx", build_compact),
            ("RealESRGAN_x4plus.pth", "RealESRGAN_x4plus.onnx", build_rrdb)]
    for pth, out, fn in jobs:
        p = os.path.join(src, pth)
        if not os.path.exists(p):
            print("manca", p)
            continue
        o = os.path.join(dst, out)
        fn(load_pth(p), o)
        print("%s  %d byte  sha256 %s" % (out, os.path.getsize(o), sha256(o)))
