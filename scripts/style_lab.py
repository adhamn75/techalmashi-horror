#!/usr/bin/env python3
"""Style lab: measure the editing style of a reference video (free, runs on a GitHub runner).

Usage: python scripts/style_lab.py <url-or-file> <slug> [max_seconds]
Writes style/<slug>/: analysis.json, REPORT.md, sheets/*.jpg (contact sheets), shots/*.jpg (one frame per shot),
transcript.txt. Numbers only; the EDIT-STYLE.md / MY-STYLE.md rules are written later by Claude from these files
(skill: editing-style-builder in adhamn75/techalmashi). Nothing here is copied into a video.
"""
import json, os, re, subprocess, sys, statistics as st
from pathlib import Path

import cv2
import numpy as np

SRC, SLUG = sys.argv[1], re.sub(r"[^a-zA-Z0-9_-]", "-", sys.argv[2])[:60]
MAXS = int(sys.argv[3]) if len(sys.argv) > 3 else 180
OUT = Path("style") / SLUG
(OUT / "sheets").mkdir(parents=True, exist_ok=True)
(OUT / "shots").mkdir(exist_ok=True)
TMP = Path("/tmp/style_lab"); TMP.mkdir(exist_ok=True)
VID = TMP / "ref.mp4"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# 1. get the video --------------------------------------------------------------------------------
meta_src = {"source": SRC}
if re.match(r"https?://", SRC):
    r = run(["yt-dlp", "-q", "--no-playlist", "-f", "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
             "--merge-output-format", "mp4", "--download-sections", f"*0-{MAXS}", "--force-keyframes-at-cuts",
             "--print-to-file", "%(title)s|%(channel)s|%(duration)s", str(TMP / "info.txt"),
             "-o", str(VID), SRC])
    if r.returncode or not VID.exists():
        (OUT / "REPORT.md").write_text(
            "# Download failed\n\nThe site refused this runner (often YouTube's bot check).\n"
            "Fix: upload the video file to the chat, or put the mp4 in style/inbox/ and push.\n\n```\n"
            + (r.stderr or "")[-1500:] + "\n```\n", encoding="utf-8")
        print(r.stderr[-1500:]); sys.exit(0)
    try:
        t, c, d = (TMP / "info.txt").read_text(encoding="utf-8").strip().split("|")[:3]
        meta_src.update(title=t, channel=c, full_duration=d)
    except Exception:
        pass
else:
    run(["ffmpeg", "-y", "-v", "error", "-i", SRC, "-t", str(MAXS), "-c", "copy", str(VID)])

probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(VID)]).stdout)
vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
W, H = int(vs["width"]), int(vs["height"])
num, den = vs.get("avg_frame_rate", "30/1").split("/")
FPS = float(num) / float(den or 1)
DUR = float(probe["format"]["duration"])

# 2. cuts (ffmpeg scene score at three thresholds) -------------------------------------------------
def cuts(th):
    r = run(["ffmpeg", "-v", "info", "-i", str(VID), "-vf", f"select='gt(scene,{th})',showinfo", "-an", "-f", "null", "-"])
    return [round(float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]

cut_sets = {str(th): cuts(th) for th in (0.2, 0.3, 0.4)}
CUTS = cut_sets["0.3"]
bounds = [0.0] + CUTS + [DUR]
shots = [round(b - a, 2) for a, b in zip(bounds, bounds[1:]) if b - a > 0.05]

# 3. per-frame look + motion at 5 fps --------------------------------------------------------------
cap = cv2.VideoCapture(str(VID))
step = max(1, round(FPS / 5))
orb = cv2.ORB_create(600)
bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
rows, prev, prev_kp, i = [], None, None, 0
cutset = set(round(c * 5) for c in CUTS)
while True:
    ok, fr = cap.read()
    if not ok:
        break
    if i % step:
        i += 1; continue
    t = i / FPS
    small = cv2.resize(fr, (270, int(270 * H / W)), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    b, gch, r = [small[..., k].astype(np.float32) for k in range(3)]
    h, w = g.shape
    cy, cx = slice(h // 3, 2 * h // 3), slice(w // 3, 2 * w // 3)
    corners = np.concatenate([g[:h // 6, :w // 6].ravel(), g[:h // 6, -w // 6:].ravel(), g[-h // 6:, :w // 6].ravel(), g[-h // 6:, -w // 6:].ravel()])
    row = {"t": round(t, 2), "luma": float(g.mean()), "contrast": float(g.std()), "sat": float(hsv[..., 1].mean()),
           "warmth": float((r - b).mean()), "vignette": float(corners.mean() / max(1.0, g[cy, cx].mean())),
           "flash": 0, "scale": 1.0, "dx": 0.0, "dy": 0.0}
    kp, des = orb.detectAndCompute(g, None)
    if prev is not None:
        row["flash"] = int(g.mean() - prev.mean() > 40)
        if prev_kp is not None and des is not None and prev_kp[1] is not None and round(t * 5) not in cutset:
            m = bf.match(prev_kp[1], des)
            if len(m) > 12:
                p0 = np.float32([prev_kp[0][x.queryIdx].pt for x in m]); p1 = np.float32([kp[x.trainIdx].pt for x in m])
                A, _ = cv2.estimateAffinePartial2D(p0, p1, method=cv2.RANSAC)
                if A is not None:
                    row["scale"] = float(np.hypot(A[0, 0], A[1, 0])); row["dx"] = float(A[0, 2]); row["dy"] = float(A[1, 2])
    rows.append(row); prev, prev_kp = g, (kp, des); i += 1
cap.release()

# zoom events: runs of frames scaling the same way
zooms, run_s, run_t = [], [], None
for rw in rows + [{"t": DUR, "scale": 1.0}]:
    s = rw["scale"]
    if abs(s - 1) > 0.004 and (not run_s or (s > 1) == (run_s[-1] > 1)):
        run_t = run_t if run_s else rw["t"]; run_s.append(s)
    else:
        if len(run_s) >= 2:
            total = float(np.prod(run_s))
            if abs(total - 1) > 0.03:
                zooms.append({"start": run_t, "seconds": round(len(run_s) / 5, 2), "total_scale_pct": round((total - 1) * 100, 1),
                              "kind": "punch-in" if total > 1 else "zoom-out",
                              "ease": "snap" if len(run_s) <= 3 else "ease/slow push"})
        run_s, run_t = [], None
# slow drift per shot (Ken-Burns pushes too gentle for the zoom detector): total scale change across each shot
drift = []
soft = [0.0] + cut_sets["0.2"] + [DUR]
for a, b_ in zip(soft, soft[1:]):
    sc = [r_["scale"] for r_ in rows if a + 0.5 < r_["t"] < b_ - 0.5 and abs(r_["scale"] - 1) < 0.05]
    if len(sc) >= 5:
        tot = float(np.prod(sc))
        drift.append({"start": round(a, 2), "seconds": round(b_ - a, 2), "scale_change_pct": round((tot - 1) * 100, 1),
                      "pct_per_s": round((tot - 1) * 100 / max(0.1, b_ - a), 2)})
shake = [r_ for r_ in rows if abs(r_["dx"]) + abs(r_["dy"]) > 6 and abs(r_["scale"] - 1) < 0.01]

def m(key):
    v = [r_[key] for r_ in rows]
    return {"mean": round(float(np.mean(v)), 2), "p10": round(float(np.percentile(v, 10)), 2), "p90": round(float(np.percentile(v, 90)), 2)}

# 4. frames: contact sheets (1 per second, 4x4) and one per shot ------------------------------------
def grab(t, path, width=360):
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(VID), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(path)])

sec_dir = TMP / "sec"; sec_dir.mkdir(exist_ok=True)
run(["ffmpeg", "-y", "-v", "error", "-i", str(VID), "-vf", "fps=1,scale=270:-2", "-q:v", "5", str(sec_dir / "%04d.jpg")])
frames = sorted(sec_dir.glob("*.jpg"))
for k in range(0, len(frames), 16):
    imgs = [cv2.imread(str(f)) for f in frames[k:k + 16]]
    for n, im in enumerate(imgs):
        cv2.putText(im, f"{k + n}s", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    while len(imgs) % 4 or len(imgs) < 4:
        imgs.append(np.zeros_like(imgs[0]))
    sheet = np.vstack([np.hstack(imgs[j:j + 4]) for j in range(0, len(imgs), 4)])
    cv2.imwrite(str(OUT / "sheets" / f"sheet_{k:03d}s.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 80])
for n, (a, b_) in enumerate(list(zip(bounds, bounds[1:]))[:60]):
    grab((a + b_) / 2, OUT / "shots" / f"shot_{n + 1:02d}_{a:05.1f}s.jpg")
# full-size frames for caption reading (font, size, colours): 6 evenly spaced
(OUT / "full").mkdir(exist_ok=True)
for n in range(6):
    grab(DUR * (n + 0.5) / 6, OUT / "full" / f"frame_{n + 1}.jpg", width=W)

# 5. sound: loudness, quiet/loud spans, transcript with word timings --------------------------------
lu = run(["ffmpeg", "-v", "info", "-i", str(VID), "-af", "ebur128", "-f", "null", "-"]).stderr
I = re.findall(r"I:\s+(-?[\d.]+) LUFS", lu); LRA = re.findall(r"LRA:\s+([\d.]+) LU", lu)
sil = run(["ffmpeg", "-v", "info", "-i", str(VID), "-af", "silencedetect=n=-40dB:d=0.25", "-f", "null", "-"]).stderr
silences = [round(float(x), 2) for x in re.findall(r"silence_start: ([\d.]+)", sil)]
words, text, lang = [], "", None
try:
    from faster_whisper import WhisperModel
    wm = WhisperModel(os.environ.get("WHISPER", "small"), device="cpu", compute_type="int8")
    segs, info = wm.transcribe(str(VID), word_timestamps=True, vad_filter=True)
    lang = info.language
    lines = []
    for s in segs:
        lines.append(f"[{s.start:6.2f} → {s.end:6.2f}] {s.text.strip()}")
        words += [{"w": x.word.strip(), "s": round(x.start, 2), "e": round(x.end, 2)} for x in (s.words or [])]
    text = "\n".join(lines)
except Exception as e:
    text = f"(transcription failed: {e})"
(OUT / "transcript.txt").write_text(text, encoding="utf-8")
speech_s = sum(w_["e"] - w_["s"] for w_ in words)
wps = round(len(words) / max(1, (words[-1]["e"] - words[0]["s"])), 2) if len(words) > 1 else 0
# do cuts land on words? (within 0.15 s of a word start)
on_word = sum(1 for c in CUTS if any(abs(c - w_["s"]) < 0.15 for w_ in words))

A = {
    "source": meta_src, "analysed_seconds": round(DUR, 2), "width": W, "height": H, "fps": round(FPS, 2),
    "cuts": {"times_s": CUTS, "count": len(CUTS), "per_10s": round(len(CUTS) / DUR * 10, 2),
             "avg_shot_s": round(st.mean(shots), 2) if shots else None, "median_shot_s": round(st.median(shots), 2) if shots else None,
             "shortest_s": min(shots) if shots else None, "longest_s": max(shots) if shots else None,
             "first_cut_s": CUTS[0] if CUTS else None, "cuts_on_a_word_pct": round(100 * on_word / max(1, len(CUTS))),
             "by_threshold": {k: len(v) for k, v in cut_sets.items()}},
    "camera": {"zooms": zooms, "zooms_per_10s": round(len(zooms) / DUR * 10, 2),
               "shake_frames_pct": round(100 * len(shake) / max(1, len(rows)), 1),
               "per_shot_drift": drift,
               "median_drift_pct_per_s": round(float(np.median([abs(x["pct_per_s"]) for x in drift])), 2) if drift else None},
    "look": {"luma_0_255": m("luma"), "contrast_std": m("contrast"), "saturation_0_255": m("sat"),
             "warmth_R_minus_B": m("warmth"), "vignette_corner_to_centre": m("vignette"),
             "flashes": [r_["t"] for r_ in rows if r_["flash"]]},
    "sound": {"integrated_lufs": float(I[-1]) if I else None, "lra_lu": float(LRA[-1]) if LRA else None,
              "silence_starts_s": silences, "language": lang, "words": len(words), "words_per_second": wps,
              "speech_share_pct": round(100 * speech_s / DUR, 1)},
    "words": words,
}
(OUT / "analysis.json").write_text(json.dumps(A, ensure_ascii=False, indent=1), encoding="utf-8")

c = A["cuts"]; L = A["look"]
rep = f"""# Style lab — {meta_src.get('title', SLUG)}
Source: {SRC}  ·  channel: {meta_src.get('channel', '?')}  ·  analysed {DUR:.1f} s at {W}x{H}, {FPS:.0f} fps

## Cuts and pacing
- {c['count']} cuts, {c['per_10s']} per 10 s · average shot {c['avg_shot_s']} s (median {c['median_shot_s']}, {c['shortest_s']}–{c['longest_s']} s)
- first cut at {c['first_cut_s']} s · {c['cuts_on_a_word_pct']}% of cuts land on a spoken word
- cuts by detector threshold 0.2/0.3/0.4: {c['by_threshold']} (many at 0.2 but few at 0.4 = soft dissolves rather than hard cuts)

## Camera
- {len(zooms)} zoom moves ({A['camera']['zooms_per_10s']} per 10 s): """ + "; ".join(
    f"{z['start']}s {z['kind']} {z['total_scale_pct']}% in {z['seconds']}s ({z['ease']})" for z in zooms[:15]) + f"""
- shake in {A['camera']['shake_frames_pct']}% of sampled frames
- slow push/pull inside shots: median {A['camera']['median_drift_pct_per_s']}% scale per second (""" + "; ".join(f"{d['start']}s {d['scale_change_pct']}%" for d in drift[:12]) + """)

## Look (frame averages, p10–p90)
- brightness {L['luma_0_255']['mean']} ({L['luma_0_255']['p10']}–{L['luma_0_255']['p90']}) · contrast {L['contrast_std']['mean']}
- saturation {L['saturation_0_255']['mean']} · warmth R−B {L['warmth_R_minus_B']['mean']} · corner/centre {L['vignette_corner_to_centre']['mean']}
- white flashes at: {L['flashes'][:20]}

## Sound
- loudness {A['sound']['integrated_lufs']} LUFS (range {A['sound']['lra_lu']} LU) · language {lang} · {wps} words/s · speech {A['sound']['speech_share_pct']}% of the time
- silences start at: {silences[:20]}

## Not measured here (read from sheets/ and full/ by eye)
Caption font, size, colours, outline, position and animation · motion graphics, stickers, emojis · transition types · sound effects and music mood.
"""
(OUT / "REPORT.md").write_text(rep, encoding="utf-8")
print(rep)
