"""Fit an order-independent Chinese ink encoder from local Hanzi Writer medians.

Optional training dependencies: PyTorch 2 and numpy. No user files or labels.
Run build_tablet.py once to cache the licensed reference paths before training.
"""
import argparse
import base64
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

MODELS = Path(__file__).resolve().parent / "models"
DEST = MODELS / "hanzi-shape-v1.json"


def data(device):
    groups, _ = json.loads((MODELS / "hanzi-v1.json").read_bytes())
    labels, parts, lengths = "", [], []
    limit = max(map(int, groups))
    for n in sorted(map(int, groups)):
        names, packed = groups[str(n)]
        paths = np.frombuffer(base64.b64decode(packed), dtype="u1").reshape(len(names), n, 5, 2)
        parts.append(np.pad(paths, ((0, 0), (0, limit-n), (0, 0), (0, 0))))
        lengths.extend([n]*len(names))
        labels += names
    ink = torch.as_tensor(np.concatenate(parts), device=device).float()
    return labels, (ink-127)/250, torch.tensor(lengths, device=device)


def field(ink, lengths):
    """Splat unoriented segment lengths to 8x8 cells and four direction channels."""
    batch, n = ink.shape[:2]
    device = ink.device
    mask = torch.arange(n, device=device)[None, :] < lengths[:, None]
    strength = torch.rand(batch, 1, 1, 1, device=device)*.9 + .15
    # Scales, independent stroke placement, shearing and local pen noise.
    jitter = torch.randn(batch, n, 1, 2, device=device)*.045
    tilt = torch.randn(batch, 2, 2, device=device)*.12
    x = ink + (jitter + torch.randn_like(ink)*.018 + (ink.flatten(1, 2) @ tilt).view_as(ink))*strength
    valid = mask[:, :, None, None]
    lo = x.masked_fill(~valid, 5).amin((1, 2), keepdim=True)
    hi = x.masked_fill(~valid, -5).amax((1, 2), keepdim=True)
    extent = hi-lo
    scale = .75*extent + .25*extent.amax(-1, keepdim=True)
    x = 3.5 + 6.8*(x - (hi+lo)*.5)/scale.clamp_min(1e-5)
    # Omit pen-up movement except for a random subset simulating ligatures.
    start = x.flatten(1, 2)
    diff = start.roll(-1, dims=1)-start
    keep = mask[:, :, None].expand(-1, -1, 5).clone()
    keep[:, :, 4] &= (torch.rand(batch, n, device=device)<.09) & mask.roll(-1, dims=1)
    keep[:, -1, 4] = False
    keep &= torch.rand(batch, n, 1, device=device)>.025
    diff = diff * keep.flatten(1)[:, :, None]
    length = diff.norm(dim=-1, keepdim=True).clamp_min(1e-5)
    u, v = (diff/length).unbind(-1)
    power = torch.stack([u, (u+v)*.70710678, v, (u-v)*.70710678], -1)**6
    pos = start[:, :, None, :] + diff[:, :, None, :]*torch.tensor(
        [1/6, .5, 5/6], device=device)[None, None, :, None]
    x, y = pos.clamp(0, 6.99999).unbind(-1)
    ix, iy = x.long(), y.long()
    a, b = x-ix, y-iy
    weight = torch.stack(((1-a)*(1-b), a*(1-b), (1-a)*b, a*b), -1)
    cells = (8*iy + ix)[..., None] + torch.tensor([0, 1, 8, 9], device=device)
    values = weight[..., None] * (power*length/3)[:, :, None, None, :]
    out = ink.new_zeros(batch, 64, 4)
    out.scatter_add_(1, cells.reshape(batch, -1, 1).expand(-1, -1, 4), values.reshape(batch, -1, 4))
    return F.normalize(out.flatten(1).sqrt())*10


def pack(tensor):
    values = tensor.detach().cpu().numpy()
    scale = np.maximum(np.abs(values).max(axis=1, keepdims=True), 1e-8) / 127
    quant = np.rint(values/scale).astype("i1")
    return dict(width=values.shape[1], scales=base64.b64encode(scale.astype("<f4")).decode(),
                data=base64.b64encode(quant).decode())


def train(steps, batch, device):
    torch.manual_seed(81)
    torch.set_num_threads(4)
    torch.set_float32_matmul_precision("high")
    start = perf_counter()
    names, ink, lengths = data(device)
    encoder = nn.Sequential(nn.Linear(256, 384, bias=False), nn.ReLU(),
                            nn.Linear(384, 128, bias=False)).to(device)
    anchors = nn.Parameter(torch.randn(len(names), 128, device=device)*.05)
    opt = torch.optim.AdamW([*encoder.parameters(), anchors], lr=.003)
    schedule = torch.optim.lr_scheduler.OneCycleLR(opt, .004, total_steps=steps, pct_start=.1)
    for i in range(steps):
        ids = torch.randint(len(names), (batch,), device=device)
        features = field(ink[ids], lengths[ids])
        score = F.normalize(encoder(features)) @ F.normalize(anchors).T
        loss = F.cross_entropy(32*score, ids)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i == 0 or (i+1) % 300 == 0 or i+1 == steps:
            print(i+1, round(loss.item(), 4), round((score.argmax(1)==ids).float().mean().item(), 4),
                  round(perf_counter()-start, 1), "seconds", flush=True)
    payload = dict(labels=names, layers=[pack(encoder[0].weight), pack(encoder[2].weight),
                                        pack(F.normalize(anchors))])
    scratch = DEST.with_suffix(".tmp")
    scratch.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    scratch.replace(DEST)
    print(len(names), DEST.stat().st_size, "bytes")
    if device.startswith("cuda"):
        print("peak allocated MiB", round(torch.cuda.max_memory_allocated()/2**20, 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=2400)
    parser.add_argument("--batch", type=int, default=768)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    train(args.steps, args.batch, args.device)
