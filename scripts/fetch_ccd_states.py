"""Fetch state counts of public school students and teachers since fall 2022 (NCES Common Core of Data).

Reads Table 2 of NCES's yearly CCD summary tables ("Number of operating public elementary and
secondary schools and districts, student membership, teachers, and pupil/teacher ratio, by state or
jurisdiction") and writes the figures behind the dashboard's "Since fall 2022" note:
  - data/ccd_students_teachers.json: state observations with status and exclusion flags, NCES's
    national totals, and the totals, changes and ratios computed from the state rows
  - data/ccd_students_teachers.csv: the state observations only, one row per state and year

Run by hand when NCES releases a new year: add the year to YEARS, record any missing or suppressed
teacher counts in NOT_AVAILABLE and EXCLUDED, run, then update the note in index.html from the
printed summary. No missing count is estimated. Standard library only. If a page's layout or its
missing counts differ from what is recorded here, the script exits without writing.

Usage:  python scripts/fetch_ccd_states.py
"""

import csv
import datetime as dt
import html
import io
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "ccd_students_teachers")
URL = "https://nces.ed.gov/ccd/tables/{}_summary_2.asp"
UA = {"User-Agent": "Mozilla/5.0 (compatible; staff-shortages-dashboard/1.0)"}
YEARS = {2022: "2022-23", 2023: "2023-24", 2024: "2024-25", 2025: "2025-26"}

# The 50 states and DC, as NCES names them.
JURISDICTIONS = set("""Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|District of Columbia|Florida
Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota
Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota
Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia
Washington|West Virginia|Wisconsin|Wyoming""".replace("\n", "|").split("|"))
# State teacher counts are rounded to whole FTE, so their sum can differ from the national total
# by at most half an FTE per state, plus rounding of the total itself.
MAX_ROUNDING = (len(JURISDICTIONS) + 1) / 2

# Teacher counts NCES does not give, and why (from the table notes and release notes).
NOT_AVAILABLE = {
    ("Tennessee", 2024): ("missing", "Tennessee did not submit staff counts by NCES's due date."),
    ("Tennessee", 2025): ("suppressed", "Suppressed by NCES because of data quality concerns."),
    ("New Mexico", 2025): ("suppressed", "Suppressed by NCES because of data quality concerns."),
}
# Reported counts that need care.
NOTES = {
    ("New Mexico", 2024): "NCES recommends caution: the state reported substantive increases in several staff categories.",
    ("Louisiana", 2023): "Reported teachers rose 19% from fall 2022; possibly a reporting change.",
    ("Arizona", 2024): "Reported teachers rose 26% from fall 2023; possibly a reporting change.",
}
# Left out of every year, so that the same states are compared.
EXCLUDED = {"Tennessee", "New Mexico"}
# Also left out in the sensitivity check.
SENSITIVITY = {"Arizona", "Louisiana"}


def number(s):
    return int(s.replace(",", "")) if re.fullmatch(r"[\d,]+", s) else None


def fetch(sy):
    url = URL.format(sy.replace("-", ""))
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        page = r.read().decode("cp1252", "replace")
    rows, header = {}, None
    for tr in re.findall(r"(?s)<tr.*?</tr>", page):
        cells = [re.sub(r"(?s)<sup.*?</sup>", "", c) for c in re.findall(r"(?s)<t[hd].*?</t[hd]>", tr)]
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip() for c in cells]
        cells = [c for c in cells if c]
        if len(cells) != 6:
            continue
        if cells[0].startswith("State or"):
            header = cells
        else:
            rows[cells[0]] = (number(cells[3]), number(cells[4]))
    if not header or "Membership" not in header[3] or not header[4].startswith("Teachers"):
        raise RuntimeError(f"{url}: table layout changed")
    names = list(rows)
    states = names[names.index("Alabama"):names.index("Wyoming") + 1]
    if set(states) != JURISDICTIONS:
        raise RuntimeError(f"{url}: state rows differ from the 50 states and DC: {sorted(set(states) ^ JURISDICTIONS)}")
    return url, rows["United States"], {s: rows[s] for s in states}


def main():
    urls, national, obs = {}, {}, []
    for y, sy in YEARS.items():
        urls[y], (us_students, us_teachers), states = fetch(sy)
        national[y] = {"fall": y, "students": us_students, "teachers_fte": us_teachers}
        if sum(v[0] for v in states.values()) != us_students:
            raise RuntimeError(f"fall {y}: state enrollment does not sum to NCES's national total")
        if us_teachers is not None:
            gap = sum(v[1] or 0 for v in states.values()) - us_teachers
            if abs(gap) > MAX_ROUNDING:
                raise RuntimeError(f"fall {y}: state teacher counts differ from NCES's national total by {gap:,}, more than rounding allows")
        for s, (students, teachers) in states.items():
            if (teachers is None) != ((s, y) in NOT_AVAILABLE):
                raise RuntimeError(f"{s}, fall {y}: teacher count availability differs from NOT_AVAILABLE")
            status, note = NOT_AVAILABLE.get((s, y), ("reported", NOTES.get((s, y), "")))
            obs.append({"state": s, "fall": y, "school_year": sy, "students": students,
                        "teachers_fte": teachers, "teacher_status": status,
                        "excluded_from_comparison": s in EXCLUDED,
                        "excluded_from_sensitivity_check": s in EXCLUDED | SENSITIVITY, "note": note})

    def series(flag):
        out = []
        for y in YEARS:
            use = [o for o in obs if o["fall"] == y and not o[flag]]
            out.append({"fall": y, "states_and_dc": len(use), "students": sum(o["students"] for o in use),
                        "teachers_fte": sum(o["teachers_fte"] for o in use)})
        for r in out:
            r["students_per_teacher"] = round(r["students"] / r["teachers_fte"], 2)
            for k in ("students", "teachers_fte"):
                r[f"{k}_pct_change_since_first_fall"] = round((r[k] / out[0][k] - 1) * 100, 2)
        return out

    data = {
        "generated": dt.date.today().isoformat(),
        "source": "NCES Common Core of Data, Table 2 of each year's summary tables",
        "sources": [{"fall": y, "url": u} for y, u in urls.items()],
        "unit": "Students: fall membership, prekindergarten through grade 13 and ungraded. Teachers: full-time equivalents, including prekindergarten.",
        "method": "Ratios are total students divided by total teacher FTE for the states included, not averages of state ratios. "
                  "The comparison leaves out, in every year, states without a teacher count in any year. No missing count is estimated.",
        "caveats": ["California and Oregon do not routinely report prekindergarten enrollment, and NCES has not imputed it since 2021-22, so none of these years includes imputed counts.",
                    "State teacher counts are published rounded to whole FTE, so their sum can differ slightly from NCES's national total."],
        "excluded_from_comparison": sorted(EXCLUDED),
        "also_excluded_from_sensitivity_check": sorted(SENSITIVITY),
        "national": list(national.values()),
        "comparison": series("excluded_from_comparison"),
        "sensitivity_check": series("excluded_from_sensitivity_check"),
        "states": obs,
    }
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(obs[0]), lineterminator="\n")
    w.writeheader()
    w.writerows({k: ("yes" if v is True else "no" if v is False else v) for k, v in o.items()} for o in obs)
    # Write both files in full before replacing either, so a failed write leaves the existing pair.
    files = {".json": json.dumps(data, indent=1) + "\n", ".csv": buf.getvalue()}
    try:
        for ext, text in files.items():
            with open(OUT + ext + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        for ext in files:
            os.replace(OUT + ext + ".tmp", OUT + ext)
    finally:
        for ext in files:
            if os.path.exists(OUT + ext + ".tmp"):
                os.remove(OUT + ext + ".tmp")
    for k in ("national", "comparison", "sensitivity_check"):
        print(k)
        for r in data[k]:
            print("  ", r)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED, existing data left untouched: {e}", file=sys.stderr)
        sys.exit(1)
