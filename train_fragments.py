"""Train a small CPU-only 1-D trajectory context model. No evaluation inputs."""
import argparse
import base64
import json
from pathlib import Path
import random
import subprocess
import time

import numpy as np

from math_samples import records
from role_samples import draw, PATHS, hanzi

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "fragment-context-v1.json"
CLASSES = ["zh", "en", "math"]
# Use exactly the same arc integral implementation as the on-device model.
ENCODE = """
const feature=FragmentField.profile, width=FragmentField.channels;
const lines=require("node:readline").createInterface({input:process.stdin});
lines.on("line",line=>{
  const [s,y]=JSON.parse(line);
  const {field,target,cols}=feature(s,s.map((_,i)=>i),y);
  const row=new Float32Array((width+3)*cols+1);
  row[0]=cols;row.set(field,1);row.set(target,field.length+1);
  process.stdout.write(Buffer.from(row.buffer));
});
"""


def personal(path, reference):
    """A private development notebook only. Exclude unscored headings."""
    from evaluate_roles import expand
    pages = json.loads(path.read_bytes())["pages"]
    refs = json.loads(reference.read_bytes())["pages"]
    for page, ref in zip(pages, refs, strict=True):
        strokes = page["strokes"]
        _, parts = expand(ref, len(strokes))
        for _, role, ids in parts:
            yield CLASSES.index(role), [np.array([p[:2] for p in strokes[i]]) for i in sorted(ids)]


def normalize(ink):
    pts = np.concatenate(ink)
    lo = pts.min(axis=0)
    w, h = np.ptp(pts, axis=0)
    if h < .001 or w < .001:
        return None
    # Keep a bound on extreme tall expressions when composing new lines.
    return [(a - lo) / h for a in ink]


def build_pool(args, rng):
    pool = [[], [], []]
    if args.notebook:
        for role, ink in personal(args.notebook, args.reference):
            item = normalize(ink)
            if item and len(ink) >= 3:
                pool[role].extend([item] * (2 if role != 1 else 4))
    chars = sorted(hanzi())
    for _ in range(170):
        text = "".join(rng.choices(chars, k=rng.randint(1, 5)))
        pool[0].append(word(text, rng, .13, .32))
    for _, _, ink in records("train"):
        item = normalize([np.array(s) for s in ink])
        if item:
            pool[2].append(item)
    for _ in range(32):
        text = "".join(rng.choices("etabrlunm", k=rng.randint(4, 8)))
        pool[1].append(word(text, rng, .04, .18))
    for text in ["x∈E", "E", "x", "a", "x=1", "a+2", "1+2", "x=E"]:
        pool[2].append(word(text, rng, .12, .48))
    return pool


def word(text, rng, lo, hi):
    ink, cursor = [], 0
    for char in text:
        glyph = [np.array(stroke, dtype=float)/40 for stroke in draw(char, PATHS)]
        left = min(a[:, 0].min() for a in glyph)
        ink.extend(a + [cursor-left, 0] for a in glyph)
        cursor += max(a[:, 0].max() for a in glyph)-left+rng.uniform(lo, hi)
    return normalize(ink)


def mixture(pool, rng):
    s, y, cursor = [], [], 0
    previous = None
    for _ in range(rng.randint(2, 6)):
        role = rng.choices([0, 1, 2], weights=[46, 8, 46])[0]
        if role == previous:
            role = 0 if role == 2 else 2
        previous = role
        block = rng.choice(pool[role])
        scale = rng.uniform(.82, 1.12)
        if role == 1:
            scale *= rng.uniform(.67, 1)
        if role == 2 and len(block) > 10:
            scale *= rng.uniform(1., 1.52)
        mat = scale * np.array([[rng.uniform(.8, 1.17), rng.uniform(-.035, .035)],
                                [rng.uniform(-.18, .18), 1.]])
        shift = np.array([cursor, -.5*scale + rng.uniform(-.14, .14)])
        for stroke in block:
            a = stroke @ mat + shift + [rng.uniform(-.018, .018), rng.uniform(-.025, .025)]
            if s and rng.random() < .14 and np.linalg.norm(s[-1][-1] - a[0]) < .85:
                # A visible connecting stroke contributes context but no target.
                s.append(np.stack([s[-1][-1], a[0]]))
                y.append(-1)
            s.append(a)
            y.append(role)
        cursor = max(np.max(a[:, 0]) for a in s) + rng.uniform(.04, .68)
        if cursor > 23:
            break
    return [[a.round(4).tolist() for a in s], y]


def dataset(args):
    rng = random.Random(args.seed)
    pool = build_pool(args, rng)
    source = (ROOT/"web"/"fragment-field.js").read_text(encoding="utf-8")
    rows = (json.dumps(mixture(pool, rng), separators=(",", ":")) for _ in range(args.samples))
    data = subprocess.run(["node", "-e", source+ENCODE], input=("\n".join(rows)+"\n").encode(),
                          stdout=subprocess.PIPE, check=True, cwd=ROOT).stdout
    floats = np.frombuffer(data, dtype="<f4")
    i, width, steps = 0, 50, 192
    X = np.zeros((args.samples, width, steps), np.float32)
    Y = np.zeros((args.samples, 3, steps), np.float32)
    for j in range(args.samples):
        size = int(floats[i])
        i += 1
        x = floats[i:i+width*size].reshape(size, width)
        i += width*size
        y = floats[i:i+3*size].reshape(size, 3)
        i += 3*size
        start = rng.randint(0, max(0, size-steps))
        n = min(steps, size)
        X[j, :, :n] = x[start:start+n].T
        Y[j, :, :n] = y[start:start+n].T
    assert i == len(floats)
    return X, Y


def export(model, args):
    import torch.nn as nn
    layers = []
    for op in model:
        if not isinstance(op, nn.Conv1d):
            continue
        w = op.weight.detach().numpy().transpose(0, 2, 1).copy()
        scale = max(float(np.abs(w).max()), 1e-9)/127
        signed = np.rint(w/scale).clip(-127, 127).astype("i1")
        layers.append(dict(weight=base64.b64encode(signed.tobytes()).decode(), scale=scale,
                           bias=op.bias.detach().numpy().round(7).tolist(),
                           kernel=op.kernel_size[0], dilation=op.dilation[0]))
    payload = dict(version=1, classes=CLASSES, channels=50, layers=layers, personal=bool(args.notebook))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def main(args):
    import torch
    from torch import nn
    torch.set_num_threads(3)
    torch.manual_seed(args.seed)
    start = time.perf_counter()
    X, Y = map(torch.from_numpy, dataset(args))
    print("Prepared", len(X), "lines in", round(time.perf_counter()-start, 2), "seconds", flush=True)
    lengths = Y.sum(dim=1, keepdim=True)
    Y = Y / lengths.clamp_min(1e-6) * lengths.clamp_max(1.)
    layers = []
    sizes = [50, 36, 36, 32, 24, 3]
    for i, (kernel, dilation) in enumerate([(5, 1), (5, 2), (5, 4), (3, 1), (1, 1)]):
        layers.append(nn.Conv1d(sizes[i], sizes[i+1], kernel,
                                dilation=dilation, padding=(kernel//2)*dilation))
        if sizes[i+1] != 3:
            layers += [nn.ReLU(), nn.Dropout1d(.07)]
    net = nn.Sequential(*layers)
    trainer = torch.optim.AdamW(net.parameters(), lr=.003)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(trainer, args.epochs)
    print(sum(w.numel() for w in net.parameters()), "parameters", flush=True)
    for epoch in range(args.epochs):
        total = hits = 0
        for idx in torch.randperm(len(X)).split(32):
            trainer.zero_grad(set_to_none=True)
            y = Y[idx]
            logits = net(X[idx])
            loss = -(torch.log_softmax(logits, dim=1)*y).sum()/y.sum().clamp_min(1.)
            loss.backward()
            trainer.step()
            hits += (y.gather(1, logits.detach().argmax(dim=1, keepdim=True))).sum().item()
            total += y.sum().item()
        schedule.step()
        if epoch % 5 == 0 or epoch == args.epochs-1:
            print("epoch", epoch+1, "training agreement", round(hits/total, 4), flush=True)
    export(net, args)
    print("Exported", args.output.stat().st_size, "bytes, seconds", round(time.perf_counter()-start, 2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--notebook", type=Path)
    cli.add_argument("--reference", type=Path)
    cli.add_argument("--output", type=Path, default=MODEL)
    cli.add_argument("--samples", type=int, default=1500)
    cli.add_argument("--epochs", type=int, default=22)
    cli.add_argument("--seed", type=int, default=142857)
    options = cli.parse_args()
    if bool(options.notebook) != bool(options.reference):
        cli.error("Supply both a development notebook and its reference or neither.")
    main(options)
