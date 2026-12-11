"""Gap hunt: find ideas nobody has made yet in Arabic, so the channel can be first.

For every idea in style/ideas.json it searches YouTube (yt-dlp, metadata only, no downloads) in Arabic and in English
and writes style/GAPS.md:
  demand = median views of the top English results (people want this topic)
  supply = how many Arabic results really match the idea, and their best views
  score  = demand / (1 + arabic matches * best arabic views / 1000)  -> high = wanted elsewhere, empty in Arabic
Free, runs on the public repo's runners every Monday with the Style lab. `python scripts/gap_hunt.py`
"""
import json, re, statistics as st, subprocess
from pathlib import Path

IDEAS = json.loads(Path("style/ideas.json").read_text(encoding="utf-8"))["ideas"]
OUT = Path("style/gaps.json")
AR = re.compile(r"[؀-ۿ]")


def search(q, n=20):
    r = subprocess.run(["yt-dlp", "-q", "--flat-playlist", "-J", f"ytsearch{n}:{q}"], capture_output=True, text=True)
    try:
        return json.loads(r.stdout).get("entries") or []
    except Exception:
        print("search failed:", q, r.stderr[-300:]); return []


def words(s):
    return {w for w in re.findall(r"[\w؀-ۿ]{3,}", s.lower())}


rows = []
for it in IDEAS:
    en = [e for e in search(it["en"]) if e.get("view_count") is not None]
    ar_all = [e for e in search(it["ar"]) if e.get("view_count") is not None]
    key = words(it["ar"]) - {"قصة", "رعب", "في", "الاكسل", "للأطفال", "الأطفال"}
    ar = [e for e in ar_all if AR.search(e.get("title") or "") and len(key & words(e.get("title") or "")) >= max(1, len(key) // 2)]
    demand = int(st.median([e["view_count"] for e in en[:10]])) if en else 0
    best_ar = max([e["view_count"] for e in ar], default=0)
    score = round(demand / (1 + len(ar) * max(best_ar, 1) / 1000), 1)
    rows.append({**{k: it[k] for k in ("series", "id", "idea")}, "demand_en": demand, "ar_matches": len(ar), "best_ar_views": best_ar,
                 "score": score, "top_ar": [(e.get("title"), e.get("view_count")) for e in sorted(ar, key=lambda e: -e["view_count"])[:3]],
                 "top_en": [(e.get("title"), e.get("view_count")) for e in sorted(en, key=lambda e: -e["view_count"])[:3]]})
    print(it["id"], demand, len(ar), best_ar, score)

OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
md = ["# Gaps: ideas wanted elsewhere, still empty in Arabic", "",
      "Rebuilt every Monday by `scripts/gap_hunt.py` from `style/ideas.json`. Read it before choosing the next episode of any series.",
      "score = English demand / Arabic supply. High score = be first.", ""]
for s in ("horror", "family", "excel"):
    md += [f"## {s}", "", "| score | idea | EN median views | AR matches | best AR views |", "|---|---|---|---|---|"]
    for r in sorted([r for r in rows if r["series"] == s], key=lambda r: -r["score"]):
        md.append(f"| {r['score']} | {r['idea']} | {r['demand_en']:,} | {r['ar_matches']} | {r['best_ar_views']:,} |")
    md.append("")
Path("style/GAPS.md").write_text("\n".join(md), encoding="utf-8")
