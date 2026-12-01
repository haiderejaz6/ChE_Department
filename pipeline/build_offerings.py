"""
build_offerings.py  -  term-by-term course loading for the BE ChE programme.

Writes ../offerings.json, which the "Course Loading" tab of the site reads.

Two kinds of input:
  * AY 2025-26 (Fall 2025, Spring 2026) is derived from data.json, i.e. from
    the Qalam CLO export: each course there carries the batch and semester it
    was entered under, which fixes the term it ran in. Courses that never got
    CLOs in Qalam are therefore missing from these two terms.
  * AY 2026-27 (Fall 2026, Spring 2027) is hand-transcribed from the
    department's timetable and course loading into offerings_2026_27.json.

For every offering the script records whether the course has CLOs in
data.json and whether a course outline exists in ../courses/ (directly, or via
outline_aliases.json). It then compares each semester of 2026-27 with the same
semester of 2025-26 and tags courses as new / moved / same, and lists what
was dropped. Run it from anywhere:

    python pipeline/build_offerings.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPE = ROOT / "pipeline"

DATA = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
SRC = json.loads((PIPE / "offerings_2026_27.json").read_text(encoding="utf-8"))
ALIASES = json.loads((PIPE / "outline_aliases.json").read_text(encoding="utf-8"))

COURSES = {c["code"]: c for c in DATA["courses"]}
OUTLINE_FILES = {p.stem for p in (ROOT / "courses").glob("*.md")}
OUTLINE_ALIAS = {a["code"]: a["outline"] for a in ALIASES.get("aliases", [])}
OUTLINE_ALIAS.update(SRC.get("extra_outline_aliases", {}))


def cohort(batch: str) -> str:
    """'2023F' -> 'ChE16' (the department numbers intakes from 2007)."""
    return f"ChE{int(batch[:4]) - 2007}"


def term_of(batch: str, semester: int) -> str:
    """Batch '2024F' in semester 3 ran in Fall 2025 -> 'F25'."""
    year = int(batch[:4]) + semester // 2
    return ("F" if semester % 2 else "S") + str(year)[2:]


def term_label(tid: str) -> dict:
    season = "Fall" if tid[0] == "F" else "Spring"
    year = 2000 + int(tid[1:])
    ay_start = year if season == "Fall" else year - 1
    return {"id": tid, "label": f"{season} {year}", "season": season,
            "ay": f"{ay_start}-{str(ay_start + 1)[2:]}"}


def enrich(o: dict) -> dict:
    code = o["code"]
    clo_code = o.get("clo_code", code)
    c = COURSES.get(clo_code)
    outline = code if code in OUTLINE_FILES else OUTLINE_ALIAS.get(clo_code) or OUTLINE_ALIAS.get(code)
    o = dict(o)
    o["cohort"] = cohort(o["batch"])
    o["clos"] = len(c["clos"]) if c else 0
    o["clo_code"] = clo_code if c else None
    o["outline"] = outline if outline in OUTLINE_FILES else None
    o["category"] = "ChE" if code.startswith("CHE-") else "Service"
    # A course with no CLOs in Qalam is marked pending, to be added later.
    o["clo_status"] = "available" if c else "pending"
    return o


# ── AY 2025-26 from Qalam ──────────────────────────────────────────────────
offerings = []
for c in DATA["courses"]:
    if not c.get("batch") or not c.get("semester"):
        continue
    new_code = SRC.get("code_renames", {}).get(c["code"], c["code"])
    offerings.append({
        "term": term_of(c["batch"], c["semester"]), "batch": c["batch"],
        "semester": c["semester"], "code": new_code, "clo_code": c["code"], "title": c["title"],
        "lec": c.get("lec", 0), "lab": c.get("lab", 0), "source": "qalam",
    })

# ── AY 2026-27 from the timetable / course loading ─────────────────────────
for o in SRC["offerings"]:
    offerings.append({**o, "source": o["term"]})

offerings = [enrich(o) for o in offerings]

# ── compare each semester across the two years ─────────────────────────────
by_term_sem = {}
for o in offerings:
    by_term_sem.setdefault((o["term"], o["semester"]), []).append(o)

prev_sem_of = {}   # code -> semester it sat in during 2025-26
for o in offerings:
    if term_label(o["term"])["ay"] == "2025-26":
        prev_sem_of.setdefault(o.get("clo_code") or o["code"], o["semester"])

changes = []
for o in offerings:
    if term_label(o["term"])["ay"] != "2026-27":
        continue
    key = o.get("clo_code") or o["code"]
    prev = prev_sem_of.get(key)
    still_there = any((x.get("clo_code") or x["code"]) == key
                      for x in offerings
                      if term_label(x["term"])["ay"] == "2026-27" and x["semester"] == prev)
    if prev == o["semester"]:
        o["change"] = "same"
    elif prev and not still_there:
        o["change"], o["prev_semester"] = "moved", prev   # left its old semester
    else:
        o["change"] = "new"                               # new to this semester
        if prev:
            o["also_in_semester"] = prev

for sem in range(1, 9):
    old_term = term_of(f"{2025 - (sem - 1) // 2}F", sem)
    new_term = term_of(f"{2026 - (sem - 1) // 2}F", sem)
    old = {o.get("clo_code") or o["code"]: o for o in by_term_sem.get((old_term, sem), [])}
    new = {o.get("clo_code") or o["code"] for o in by_term_sem.get((new_term, sem), [])}
    moved = {(o.get("clo_code") or o["code"]) for o in offerings if o.get("change") == "moved"}
    for code, o in old.items():
        if code not in new and code not in moved:
            o["dropped_next_year"] = True
            changes.append({"semester": sem, "code": code, "title": o["title"], "change": "dropped"})
for o in offerings:
    if o.get("change") in ("new", "moved"):
        changes.append({"semester": o["semester"], "code": o["code"], "title": o["title"],
                        "change": o["change"], "prev_semester": o.get("prev_semester"),
                        "also_in_semester": o.get("also_in_semester")})

terms = sorted({o["term"] for o in offerings}, key=lambda t: (int(t[1:]), t[0] == "F"))
missing_clos = sorted({(o["code"], o["title"]) for o in offerings
                       if term_label(o["term"])["ay"] == "2026-27" and not o["clos"]})

out = {
    "schema": "offerings/1",
    "generated_by": "pipeline/build_offerings.py",
    "sources": {"qalam": "Qalam CLO export (pipeline/Qalam_CLOs.xlsx) - only courses with CLOs entered",
                **SRC["sources"]},
    "terms": [term_label(t) for t in terms],
    "offerings": sorted(offerings, key=lambda o: (o["term"], o["semester"], o["code"])),
    "code_renames": SRC.get("code_renames", {}),
    "changes": sorted(changes, key=lambda c: (c["semester"], c["change"], c["code"])),
    "pending_clos": [{"code": c, "title": t} for c, t in missing_clos],
}
(ROOT / "offerings.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

print(f"offerings.json: {len(offerings)} offerings across {', '.join(terms)}")
for c in out["changes"]:
    extra = (f" (was semester {c['prev_semester']})" if c.get("prev_semester")
             else f" (also in semester {c['also_in_semester']})" if c.get("also_in_semester") else "")
    print(f"  sem {c['semester']}: {c['change']:7s} {c['code']:9s} {c['title']}{extra}")
print("CLOs pending (offered in 2026-27, not in Qalam yet):")
for c in out["pending_clos"]:
    print(f"  {c['code']:9s} {c['title']}")
