"""Run compatible notebook model definitions on a bounded MNIST example."""
import ast
from base64 import b64decode, b64encode
import hashlib
from html import escape
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import struct
import tempfile
import zipfile
import zlib

from .capabilities import fetch_public, python_result
from .extract import InputError, sha
from .hermes import Interrupted


MNIST_BASE = "https://storage.googleapis.com/cvdf-datasets/mnist/"
MNIST = {
    "train-images-idx3-ubyte.gz": "440fcabf73cc546fa21475e81ea370265605f56be210a4024d2ca8f203523609",
    "t10k-images-idx3-ubyte.gz": "8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6",
}
MODEL = ("Encoder", "Decoder", "Autoencoder")
TRAIN_LINES = """
import base64
import gzip
import json
import struct

torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.manual_seed(7)

def load(name, count):
    with gzip.open('/inputs/' + name, 'rb') as stream:
        magic, available, rows, columns = struct.unpack('>4I', stream.read(16))
        assert magic == 2051 and available >= count and rows == columns == 28
        images = torch.frombuffer(bytearray(stream.read(count * rows * columns)), dtype=torch.uint8)
    return images.reshape(count, 1, rows, columns).float() / 255

training = load('train-images-idx3-ubyte.gz', 512)
heldout = load('t10k-images-idx3-ubyte.gz', 128)
model = Autoencoder().cpu()
criterion = nn.MSELoss()
optimizer = torch.optim.Adam(model.parameters(), lr=0.001)

model.eval()
with torch.no_grad():
    before = criterion(model(heldout), heldout).item()
model.train()
for _ in range(2):
    for indices in torch.randperm(len(training)).split(32):
        batch = training[indices]
        optimizer.zero_grad()
        loss = criterion(model(batch), batch)
        loss.backward()
        optimizer.step()
model.eval()
with torch.no_grad():
    reconstructed = model(heldout)
    after = criterion(reconstructed, heldout).item()
    latent = list(model.encoder(heldout[:1]).shape[1:])

def images(batch):
    return [base64.b64encode(bytes((i.flatten().clamp(0, 1)*255).to(torch.uint8).tolist())).decode()
            for i in batch[:6]]

print(json.dumps({"before":before,"after":after,"latent":latent,"train":len(training),"test":len(heldout),
                  "epochs":2,"examples":list(zip(images(heldout),images(reconstructed))),
                  "torch":torch.__version__}))
"""


def model_code(notebook):
    classes = {}
    for cell in json.loads(notebook).get("cells", ()):
        if cell.get("cell_type") != "code":
            continue
        source = "".join(cell.get("source", ()))
        try:
            syntax = ast.parse(source)
        except SyntaxError:
            continue
        for definition in syntax.body:
            if not isinstance(definition, ast.ClassDef) or definition.name not in MODEL:
                continue
            if definition.decorator_list or definition.keywords or [ast.unparse(base) for base in definition.bases] != ["nn.Module"]:
                continue
            segment = ast.get_source_segment(source, definition)
            if segment:
                classes.setdefault(definition.name, segment)
    if not all(name in classes for name in MODEL):
        return ""
    return "import torch\nimport torch.nn as nn\n\n" + "\n\n".join(classes[name] for name in MODEL)


def notebook_from_bundle(bundle, digest, commit):
    with bundle.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise InputError("The reviewer source ZIP changed after it was saved.")
    with zipfile.ZipFile(bundle) as archive:
        if archive.getinfo("sources.json").file_size > 100_000:
            raise InputError("The source ZIP manifest is too large.")
        manifest = json.loads(archive.read("sources.json"))
        if manifest["commit"] != commit:
            raise InputError("The source ZIP belongs to a different course revision.")
        compatible = []
        for item in manifest["files"]:
            relative = PurePosixPath(item["path"])
            if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".ipynb" or "Autoencoders" not in item.get("topics", ()):
                continue
            if archive.getinfo(item["path"]).file_size > 16 * 1024**2:
                continue
            notebook = archive.read(item["path"])
            if sha(notebook) != item["sha256"] or len(notebook) != item["bytes"]:
                raise InputError("The notebook does not match the saved source receipt.")
            code = model_code(notebook)
            if code:
                compatible.append((item, code))
        if len(compatible) != 1:
            raise InputError("I need one compatible autoencoder notebook with Encoder, Decoder, and Autoencoder definitions.")
        return compatible[0]


def prepare_mnist(directory, allow_web, stop):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipts = []
    for name, expected in MNIST.items():
        if stop.is_set():
            raise Interrupted("Request was stopped")
        path = directory / name
        if path.is_symlink():
            raise InputError("The study data directory contains a redirected input.")
        raw = path.read_bytes() if path.is_file() and path.stat().st_size < 15 * 1024**2 else b""
        if sha(raw) != expected:
            if not allow_web:
                raise InputError("The MNIST image files are missing and public access is disabled.")
            raw, _, _ = fetch_public(MNIST_BASE + name, limit=14 * 1024**2)
            if sha(raw) != expected:
                raise InputError("An MNIST image file differs from the expected dataset checksum.")
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
                temporary.write(raw)
            Path(temporary.name).replace(path)
        receipts.append({"name":name,"sha256":sha(raw),"url":MNIST_BASE + name})
    return receipts


def run_autoencoder(bundle, digest, commit, runtime, data, allow_web, stop, on_event):
    if not (runtime / "bin/python").is_file():
        raise InputError("The private CPU PyTorch runtime is unavailable on the Pi.")
    item, code = notebook_from_bundle(bundle, digest, commit)
    on_event("preparing_experiment")
    dataset = prepare_mnist(data, allow_web, stop)
    if stop.is_set():
        raise Interrupted("Request was stopped")
    on_event("running_experiment")
    executed = python_result(code + TRAIN_LINES, data, study_runtime=runtime)
    if executed["status"] != "completed":
        raise InputError(f"The isolated autoencoder run {executed['status'].replace('_', ' ')}.")
    try:
        metrics = json.loads(executed["output"])
        valid = (metrics["train"] == 512 and metrics["test"] == 128 and metrics["epochs"] == 2
                 and all(isfinite(metrics[key]) and metrics[key] >= 0 for key in ("before","after"))
                 and len(metrics["examples"]) == 6 and all(len(pair) == 2 for pair in metrics["examples"]))
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise InputError("The isolated runner did not return a valid measurement receipt.")
    return item, dataset, metrics


def png_data(value):
    pixels = b64decode(value, validate=True)
    if len(pixels) != 28 * 28:
        raise InputError("A reconstruction image has the wrong dimensions.")

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))

    scanlines = b"".join(b"\0" + pixels[i:i+28] for i in range(0, len(pixels), 28))
    file = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB",28,28,8,0,0,0,0)) +
            chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + b64encode(file).decode()


def render_experiment(item, dataset, metrics):
    examples = "".join(
        f'<figure><img src="{png_data(original)}" alt="Original digit {i}"><img src="{png_data(reconstructed)}" alt="Reconstructed digit {i}"></figure>'
        for i,(original,reconstructed) in enumerate(metrics["examples"],1))
    files = "".join(f'<li><a href="{escape(m["url"], quote=True)}" target="_blank" rel="noopener">{escape(m["name"])}</a><br><code>{escape(m["sha256"])}</code></li>'
                    for m in dataset)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Autoencoder results</title><style>
body{{margin:0;background:#f3f6f3;color:#19352a;font:16px/1.55 system-ui,sans-serif}}main{{max-width:54rem;margin:auto;padding:2rem 1.25rem}}
a{{color:#126250}}code{{overflow-wrap:anywhere}}.examples{{display:flex;flex-wrap:wrap;gap:1rem}}figure{{margin:0;display:flex;gap:.23rem}}
img{{width:68px;height:68px;image-rendering:pixelated;border-radius:.25rem;background:#111}}
th,td{{padding:.3rem .8rem}}th{{text-align:left}}figure img+img{{outline:1px solid #4ba98d}}
</style><main><h1>Autoencoder results</h1>
<p>CPU run of the verified notebook’s model definitions with a fixed two-epoch MNIST subset. Torch {escape(str(metrics["torch"]))}.</p>
<table><tbody><tr><th>Training images</th><td>{metrics["train"]}</td></tr><tr><th>Held-out images</th><td>{metrics["test"]}</td></tr>
<tr><th>Held-out MSE before training</th><td>{metrics["before"]:.6f}</td></tr><tr><th>Held-out MSE after training</th><td>{metrics["after"]:.6f}</td></tr></tbody></table>
<h2>Held-out reconstructions</h2><p>Original on the left, reconstruction on the right in each pair.</p><div class="examples">{examples}</div>
<h2>Sources</h2><p><a href="{escape(item["url"], quote=True)}" target="_blank" rel="noopener">Pinned notebook</a></p><ul>{files}</ul></main></html>"""
