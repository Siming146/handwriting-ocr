"""Download verified, local-only research dependencies. No photos are sent."""
import base64
import hashlib
import re
import tarfile
from io import BytesIO
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "screen2tex"
KATEX = ROOT / ".cache" / "katex"
EXCERPT = ROOT / "data" / "mathwriting-2024-excerpt.tgz"
SOURCE = "https://huggingface.co/wei2hu0/screen2tex-student/resolve/ceac458e7a41022d8a22da4bd54d9a18887f968f/"
CHECKS = {
    "encoder.int8.onnx": "06e0ee87faf854ce481cca171353e48dd4f9252ead10e8bda4af4c6da57adc1a",
    "decoder.int8.onnx": "1339e9f4e9e7d1d4ff3e2f079664d384db2333269cd597a9b9d355019a13bd75",
    "vocab.json": "73dc7da16695f2f4d959ef5cb7e684946af61af6f3c65613e191144775d77cbe",
    "LICENSE": "7e0090320fb4e98cbb070bd657f3cf031f4c1332230527d227cd22d81439a1ed",
    "README.md": "63741595848ea1044ef96dfc1fd36edfd5e164e519ccdb71d696c84986f548bf",
}
MATHWRITING = "https://storage.googleapis.com/mathwriting_data/mathwriting-2024-excerpt.tgz"
MW_HASH = "cba038def001480a89962b25cb20a60df4c4145e94c86ef9d2af65f192cb82bc"
SYMBOLS_FILE = ROOT / "data" / "mw-symbols.tar.gz"
SYMBOLS_HASH = "08b4b25ec8062ae4262a908901c52c7586deed52aa3d25b042d0f74454d37c34"
FULL_URL = "https://storage.googleapis.com/mathwriting_data/mathwriting-2024.tgz"
KATEX_URL = "https://registry.npmjs.org/katex/-/katex-0.19.1.tgz"
KATEX_HASH = "jG8uKntjSEcm2EpQOh0XturpPuuC9r3Sq5HLHdsFdWZT27E672SF19QEi+of0/YeOy15lDgRhKvr5614uRrEfA=="


def download(url, path, digest, algorithm="sha256"):
    if path.exists():
        data = path.read_bytes()
    else:
        print(f"Downloading {path.name}", flush=True)
        response = requests.get(url, timeout=(12, 90))
        response.raise_for_status()
        data = response.content
    if hashlib.new(algorithm, data).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum: {path.name}. Existing files were left in place.")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    return data


def install_katex():
    data = download(KATEX_URL, KATEX / "katex-0.19.1.tgz",
                    base64.b64decode(KATEX_HASH).hex(), "sha512")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            name = member.name.removeprefix("package/").removeprefix("dist/")
            if not member.isfile() or not re.fullmatch(
                    r"LICENSE|katex\.min\.(?:js|css)|fonts/KaTeX_[\w-]+\.woff2", name):
                continue
            path = KATEX / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.extractfile(member).read())
    if not (KATEX / "katex.min.js").exists() or not list(KATEX.glob("fonts/*.woff2")):
        raise RuntimeError("Missing KaTeX assets")


def fetch_symbols():
    """Read only the prefix through symbols/, without unpacking any archive path."""
    if SYMBOLS_FILE.exists():
        return
    print("Reading MathWriting symbols from the start of the Google archive...", flush=True)
    dest, digest = BytesIO(), hashlib.sha256()
    with requests.get(FULL_URL, headers={"Range": "bytes=0-100663295"},
                      stream=True, timeout=(12, 90)) as response:
        response.raise_for_status()
        count = 0
        with tarfile.open(fileobj=response.raw, mode="r|gz", bufsize=512*1024) as src, \
                tarfile.open(fileobj=dest, mode="w:gz") as out:
            for item in src:
                if not re.fullmatch(r"mathwriting-2024/symbols/[0-9a-f]{16}\.inkml", item.name):
                    continue
                data = src.extractfile(item).read()
                digest.update(data)
                out.addfile(item, BytesIO(data))
                count += 1
                if count == 6423:
                    break
    if digest.hexdigest() != SYMBOLS_HASH:
        raise ValueError("MathWriting symbol archive has changed")
    with SYMBOLS_FILE.open("xb") as out:
        out.write(dest.getvalue())


if __name__ == "__main__":
    for name, digest in CHECKS.items():
        download(SOURCE + name, MODEL / name, digest)
    install_katex()
    download(MATHWRITING, EXCERPT, MW_HASH)
    fetch_symbols()
    from symbol_search import build_classifier
    build_classifier()
    print("Local math recognition assets ready.")
