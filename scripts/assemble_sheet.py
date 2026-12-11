#!/usr/bin/env python3
"""Assemble a character reference sheet (16:9) from four free stills, in code.

For every episode in horror/stills.json whose id starts with "sheet-", it takes the shots
face_front, face_34, back_full, front_full (first seed, or "pick": {"shot": seed}) from
public/horror/<id>/stills/ and builds public/horror/<id>/SHEET.png:
  left half  = the two face close-ups stacked
  right half = front body (cropped just below the chin, same scale) | back body (full)
Matte mid-grey (#6E6E6E) fills the space above the cropped front panel; thin white gaps between panels.
The crop line comes from OpenCV face detection on the front image (chin = face bottom + 4%), or 17% of
the height if no face is found; "chin_y" in the episode (0..1) overrides it. Cropping after generating keeps
the body scale identical and never removes hair that falls below the chin.
"""
import json
from pathlib import Path

import cv2
import numpy as np

GREY, WHITE, GAP = (110, 110, 110), (255, 255, 255), 8
W, H = 1920, 1080
spec = json.loads(Path("horror/stills.json").read_text(encoding="utf-8"))
try:
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    casc = None if casc.empty() else casc
except Exception:
    casc = None


def load(d, shot, cfg):
    seed = cfg.get("pick", {}).get(shot, cfg.get("seeds", spec["seeds"])[0])
    f = d / f"{shot}_{seed}.png"
    return cv2.imread(str(f)) if f.exists() else None


def fit(img, w, h):
    s = min(w / img.shape[1], h / img.shape[0])
    return cv2.resize(img, (int(img.shape[1] * s), int(img.shape[0] * s)), interpolation=cv2.INTER_AREA), s


jobs = [(Path("public/horror") / ep, cfg) for ep, cfg in spec["episodes"].items() if ep.startswith("sheet-")]
if Path("layla/sheet.json").exists():
    lc = json.loads(Path("layla/sheet.json").read_text(encoding="utf-8"))
    jobs.append((Path(lc["out"]), lc))
for root, cfg in jobs:
    ep = root.name
    d = root / "stills"
    ims = {k: load(d, k, cfg) for k in ("face_front", "face_34", "back_full", "front_full")}
    if any(v is None for v in ims.values()):
        print(ep, "waiting for stills:", [k for k, v in ims.items() if v is None]); continue
    sheet = np.full((H, W, 3), WHITE, np.uint8)
    # left half: two faces stacked
    lw, fh = W // 2 - GAP - GAP // 2, (H - 3 * GAP) // 2
    for n, k in enumerate(("face_front", "face_34")):
        im, _ = fit(ims[k], 10**6, fh)
        x0 = max(0, (im.shape[1] - lw) // 2)
        im = im[:, x0:x0 + lw]
        y = GAP + n * (fh + GAP)
        cell = np.full((fh, lw, 3), GREY, np.uint8); cell[:, (lw - im.shape[1]) // 2:(lw - im.shape[1]) // 2 + im.shape[1]] = im
        sheet[y:y + fh, GAP:GAP + lw] = cell
    # right half: two body panels, SAME scale
    pw, ph = (W // 2 - 2 * GAP - GAP // 2) // 2, H - 2 * GAP
    back, s = fit(ims["back_full"], pw, ph)
    front = cv2.resize(ims["front_full"], (back.shape[1], back.shape[0]), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(ims["front_full"], cv2.COLOR_BGR2GRAY)
    if "chin_y" in cfg:
        chin = float(cfg["chin_y"])
    else:
        faces = casc.detectMultiScale(g, 1.1, 4, minSize=(20, 20)) if casc is not None else []
        chin = ((max(faces, key=lambda f: f[2])[1] + max(faces, key=lambda f: f[2])[3]) / g.shape[0] + 0.04) if len(faces) else 0.17
    cut = int(chin * front.shape[0])
    base_y = GAP + ph  # shared bottom edge
    xs = [W // 2 + GAP // 2 + GAP, W // 2 + GAP // 2 + 2 * GAP + pw]
    for x, im in ((xs[1], back), (xs[0], front)):
        cell = np.full((ph, pw, 3), GREY, np.uint8)
        ox, oy = (pw - im.shape[1]) // 2, ph - im.shape[0]
        cell[oy:oy + im.shape[0], ox:ox + im.shape[1]] = im
        if im is front:
            top = oy + cut
            cell[:top] = GREY                   # grey space above the crop
            cell[top - GAP // 2:top + GAP // 2] = WHITE  # thin white gap at the crop line
        sheet[GAP:base_y, x:x + pw] = cell
    out = root / "SHEET.png"
    cv2.imwrite(str(out), sheet)
    print(ep, "->", out, f"crop at {chin:.2f} of the height")
