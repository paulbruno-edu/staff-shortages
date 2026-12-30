"""Summarize what changed in the national data files, for the update notification.

Usage: python scripts/summarize_data_update.py OLD_DIR NEW_DIR

OLD_DIR and NEW_DIR each hold national.json, spp.json and staffing.json (a missing
file counts as empty). Prints a Markdown title on the first line, a blank line, then
the body. Used by .github/workflows/update-data.yml to open a GitHub issue (which
GitHub emails to the repository owner) whenever new data are committed.
"""

import json
import os
import sys

HEADLINE = [
    ("SLED_JOR", "State & local government education: openings rate (%)"),
    ("SLED_QUR", "State & local government education: quits rate (%)"),
    ("SLED_HIR", "State & local government education: hires rate (%)"),
    ("JTSJOR", "All sectors: openings rate (%)"),
    ("CES9093161101", "Local government education employment (thousands)"),
    ("UNRATE", "Unemployment rate (%)"),
]


def load(directory, name):
    path = os.path.join(directory, name)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def value_map(data):
    """{(series, month): value} for the national file."""
    months = data.get("months", [])
    out = {}
    for key, values in data.get("series", {}).items():
        for month, value in zip(months, values):
            out[(key, month)] = value
    return out


def series_value(data, key, month):
    months = data.get("months", [])
    if month in months:
        values = data.get("series", {}).get(key, [])
        i = months.index(month)
        if i < len(values):
            return values[i]
    return None


def fmt(v):
    return "–" if v is None else f"{v:g}"


def national_section(old, new):
    lines = []
    if strip(old) == strip(new):
        return lines
    old_latest, new_latest = old.get("latest_month"), new.get("latest_month")
    prelim = " (preliminary)" if new.get("latest_preliminary") else ""
    lines.append("## BLS national data (JOLTS, CES, CPS)")
    if new_latest != old_latest:
        lines.append(f"New latest month: **{new_latest}**{prelim} (was {old_latest}).")
    else:
        lines.append(f"Latest month is still **{new_latest}**{prelim}; earlier values changed.")
    lines.append("")

    months = new.get("months", [])
    prev = months[-2] if len(months) >= 2 else None
    lines.append(f"| Series | {prev or ''} | {new_latest} |")
    lines.append("|---|---:|---:|")
    for key, label in HEADLINE:
        lines.append(f"| {label} | {fmt(series_value(new, key, prev))} | {fmt(series_value(new, key, new_latest))} |")
    lines.append("")

    # Revisions: values for months that existed before and now differ.
    old_vals, new_vals = value_map(old), value_map(new)
    revised = sorted(k for k in old_vals if k in new_vals and old_vals[k] != new_vals[k])
    if revised:
        revised_months = sorted({m for _, m in revised})
        lines.append(f"{len(revised)} earlier values were revised (months: {', '.join(revised_months)}).")
    if old.get("industry_month") != new.get("industry_month"):
        lines.append(f"Industry table now covers {new.get('industry_month')} (was {old.get('industry_month')}).")
    lines.append("")
    return lines


def spp_section(old, new):
    if strip(old) == strip(new):
        return []
    added = [w for w in new.get("waves", []) if w not in old.get("waves", [])]
    lines = ["## NCES School Pulse Panel vacancies"]
    if added:
        lines.append(f"New survey wave(s): **{', '.join(added)}**.")
        share = new.get("schools_with_teaching_vacancy", {})
        for w in added:
            if w in share:
                lines.append(f"- Schools with a teaching vacancy, {w}: {share[w]:g}%")
    else:
        lines.append("Existing values changed; no new wave.")
    lines.append("")
    return lines


def staffing_section(old, new):
    if strip(old) == strip(new):
        return []
    lines = ["## NCES staffing and enrollment (Digest Table 213.10)"]
    if old.get("edition") != new.get("edition"):
        lines.append(f"New Digest edition: **{new.get('edition')}** (was {old.get('edition')}).")
    added = [y for y in new.get("years", []) if y not in old.get("years", [])]
    if added:
        lines.append(f"New year(s): **{', '.join(str(y) for y in added)}**.")
        lines += ["", f"The chart now runs through fall {max(new['years'])}. **Review by hand** (nothing below changes automatically):",
                  "- [ ] The \"Since fall 2022\" note, table and small print in `index.html`: keep them while they cover years the Digest does not; revise the starting year, or retire them once the Digest catches up.",
                  "- [ ] The Methods paragraph and download labels for those newer figures in `index.html`.",
                  "- [ ] The matching rows in `provenance.html`, including the comparison of the Digest's and the Common Core of Data's fall 2022 totals."]
    if not added and old.get("edition") == new.get("edition"):
        lines.append("Existing values changed; no new year.")
    lines.append("")
    return lines


def strip(d):
    d = dict(d)
    d.pop("generated_utc", None)
    return d


def main():
    old_dir, new_dir = sys.argv[1], sys.argv[2]
    names = ["national.json", "spp.json", "staffing.json"]
    old = {n: load(old_dir, n) for n in names}
    new = {n: load(new_dir, n) for n in names}

    body = []
    body += national_section(old["national.json"], new["national.json"])
    body += spp_section(old["spp.json"], new["spp.json"])
    body += staffing_section(old["staffing.json"], new["staffing.json"])
    if not body:
        body = ["No values changed."]

    parts = []
    nat_old, nat_new = old["national.json"], new["national.json"]
    if nat_new.get("latest_month") != nat_old.get("latest_month"):
        parts.append(f"BLS {nat_new.get('latest_month')}")
    elif strip(nat_old) != strip(nat_new):
        parts.append("BLS revisions")
    if strip(old["spp.json"]) != strip(new["spp.json"]):
        parts.append("School Pulse Panel")
    if strip(old["staffing.json"]) != strip(new["staffing.json"]):
        parts.append("NCES staffing")
    title = "New data added: " + (", ".join(parts) or "update")

    print(title)
    print()
    print("\n".join(body).rstrip())
    print()
    print("The site has been updated automatically. Close this issue once you've looked it over.")


if __name__ == "__main__":
    main()
