#!/usr/bin/env python3
"""Find the most-viewed Shorts per niche (style/niches.json), analyse the ones not done yet with style_lab.py,
then rebuild style/TARGETS.md: the median numbers per niche that our episodes aim at (pacing, zooms, words per
second, loudness, look). Only numbers are kept; no frames or audio of other people's videos go into our videos.

Usage: python scripts/style_hunt.py            (all niches)
       python scripts/style_hunt.py horror     (one niche)
       python scripts/style_hunt.py --url <url> <niche>   (one given video)
"""
import json, subprocess, sys, statistics as st
from pathlib import Path

CFG = json.loads(Path("style/niches.json").read_text(encoding="utf-8"))
DONE_P = Path("style/done.json")
DONE = json.loads(DONE_P.read_text(encoding="utf-8")) if DONE_P.exists() else {}


def search(q, n=25):
    r = subprocess.run(["yt-dlp", "-q", "--flat-playlist", "-J", f"ytsearch{n}:{q}"], capture_output=True, text=True)
    try:
        return json.loads(r.stdout).get("entries") or []
    except Exception:
        print("search failed:", q, r.stderr[-400:]); return []


TRENDS_P = Path("style/trends.json")
TRENDS = json.loads(TRENDS_P.read_text(encoding="utf-8")) if TRENDS_P.exists() else {}


def analyse(url, vid, niche):
    slug = f"{niche}-{vid}"
    subprocess.run([sys.executable, "scripts/style_lab.py", url, slug, str(CFG.get("max_seconds", 75))])
    ok = Path(f"style/{slug}/analysis.json").exists()
    DONE[vid] = {"niche": niche, "url": url, "slug": slug, "ok": ok}
    DONE_P.write_text(json.dumps(DONE, ensure_ascii=False, indent=1), encoding="utf-8")


args = sys.argv[1:]
if args[:1] == ["--url"]:
    url, niche = args[1], args[2]
    analyse(url, url.rstrip("/").split("/")[-1].split("=")[-1][:20], niche)
else:
    only = args[0] if args else None
    for niche, queries in CFG["niches"].items():
        if only and niche != only:
            continue
        pool = {}
        for q in queries:
            for e in search(q):
                d = e.get("duration") or 0
                own = any(x.lower() in (e.get("channel") or "").lower() for x in CFG.get("skip_channels", []))
                if e.get("id") and 8 <= d <= 75 and e["id"] not in DONE and not own:
                    pool[e["id"]] = e
        ranked = sorted(pool.values(), key=lambda e: e.get("view_count") or 0, reverse=True)
        # search results (titles, views, lengths) are kept even when YouTube refuses the download
        TRENDS[niche] = [{"id": e["id"], "title": e.get("title"), "channel": e.get("channel"), "views": e.get("view_count"),
                          "seconds": e.get("duration")} for e in ranked[:15]]
        TRENDS_P.write_text(json.dumps(TRENDS, ensure_ascii=False, indent=1), encoding="utf-8")
        best = ranked[:CFG.get("per_run", 2)]
        for e in best:
            print(f"[{niche}] {e.get('view_count')} views · {e.get('title')}")
            analyse(f"https://www.youtube.com/shorts/{e['id']}", e["id"], niche)

# video files dropped in style/inbox/<niche>/ are analysed too (no download needed)
for f in sorted(Path("style/inbox").glob("*/*.mp4")):
    key = "inbox-" + f.stem
    if key not in DONE:
        analyse(str(f), key, f.parent.name)

# TARGETS.md: medians per niche over every analysed video -----------------------------------------
def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None

lines = ["# Style targets per niche (auto, medians of analysed top Shorts)",
         "Read by Claude before building an episode (editing-style-builder skill). Numbers to aim at, not to copy.", ""]
for niche in CFG["niches"]:
    A = [json.loads(Path(f"style/{d['slug']}/analysis.json").read_text(encoding="utf-8"))
         for d in DONE.values() if d["niche"] == niche and d.get("ok") and Path(f"style/{d['slug']}/analysis.json").exists()]
    fails = sum(1 for d in DONE.values() if d["niche"] == niche and not d.get("ok"))
    lines.append(f"## {niche} — {len(A)} videos analysed" + (f" ({fails} downloads refused)" if fails else ""))
    T = TRENDS.get(niche, [])
    if T:
        secs = [t["seconds"] for t in T if t.get("seconds")]
        lines.append(f"- top {len(T)} Shorts found: median length {med(secs)} s")
        lines += [f"  - {t.get('views') or 0:,} views · {t.get('seconds')} s · {t.get('title')}" for t in T[:8]]
    if not A:
        lines += ["- editing not measured yet (needs a video file)", ""]; continue
    lines += [
        f"- cuts per 10 s: {med([a['cuts']['per_10s'] for a in A])} · average shot: {med([a['cuts']['avg_shot_s'] for a in A])} s · first cut at: {med([a['cuts']['first_cut_s'] for a in A])} s",
        f"- cuts landing on a word: {med([a['cuts']['cuts_on_a_word_pct'] for a in A])}%",
        f"- zoom moves per 10 s: {med([a['camera']['zooms_per_10s'] for a in A])} · shake frames: {med([a['camera']['shake_frames_pct'] for a in A])}%",
        f"- words per second: {med([a['sound']['words_per_second'] for a in A])} · speech share: {med([a['sound']['speech_share_pct'] for a in A])}% · loudness: {med([a['sound']['integrated_lufs'] for a in A])} LUFS",
        f"- brightness: {med([a['look']['luma_0_255']['mean'] for a in A])} · contrast: {med([a['look']['contrast_std']['mean'] for a in A])} · saturation: {med([a['look']['saturation_0_255']['mean'] for a in A])} · warmth R−B: {med([a['look']['warmth_R_minus_B']['mean'] for a in A])}",
        f"- length analysed: {med([a['analysed_seconds'] for a in A])} s",
        "- videos: " + ", ".join(f"[{a['source'].get('title', '?')[:40]}](../style/{d['slug']}/REPORT.md)"
                                 for a, d in zip(A, [d for d in DONE.values() if d['niche'] == niche and d.get('ok') and Path(f"style/{d['slug']}/analysis.json").exists()])),
        ""]
Path("style/TARGETS.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
