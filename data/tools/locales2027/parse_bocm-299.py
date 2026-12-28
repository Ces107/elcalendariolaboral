"""Madrid: BOCM núm. 299 (14-12-2026), BOCM-20261214-29, Resolución de 2 de diciembre de 2026, Dirección General de Trabajo.

Input:  <W>/dl/bocm/BOCM-20261214-29.pdf   (META["url"])
Run:    python -I parse_bocm-299.py <W>

"— Name: 6 de mayo y 17 de mayo." for the 179 municipalities and 3 villages (Cerceda and Mataelpino, of El Boalo;
El Espartal, of El Vellón), which go to `localities`. Valdeolmos-Alalpardo has different days for each of its two villages.
"No comunicado por el Ayuntamiento." = no days in the bulletin: `no_dates`, never a row.
"""
import datetime
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

SID = "bocm-299"
META = {
    "title": "Resolución de 2 de diciembre de 2026, de la Dirección General de Trabajo, por la que se declaran las Fiestas "
             "Laborales de Ámbito Local en la Comunidad de Madrid para el año 2027 (BOCM núm. 299, 14-12-2026)",
    "url": "https://www.bocm.es/boletin/CM_Orden_BOCM/2026/12/14/BOCM-20261214-29.PDF",
    "published": "2026-12-14", "region": "madrid"}
MANUAL = {"Berzosa de Lozoya": "28020", "Braojos de la Sierra": "28024", "Buitrago de Lozoya": "28027"}
VILLAGE = {"Cerceda": "28023", "Mataelpino": "28023", "El Espartal": "28168"}
HEAD = re.compile(r"^(LUNES 14 DE|Pág\. \d+|B\.O\.C\.M\. Núm|BOCM-2026|BOLETÍN OFICIAL|BOCM$|http://www|D\. L\.|ISSN)")
REG = {"01-01", "01-06", "03-19", "03-25", "03-26", "05-01", "08-16", "10-12", "11-01", "12-06", "12-08", "12-25"}


def days(s):
    return [common.iso(d, a[2]) for a in re.finditer(r"((?:\d+(?:, | y )?)+) de (\w+)", s) for d in re.findall(r"\d+", a[1])]


def main():
    import pymupdf
    W = common.workdir_from_argv()
    lines = [ln.strip() for p in pymupdf.open(os.path.join(W, "dl", "bocm", "BOCM-20261214-29.pdf")) for ln in p.get_text().splitlines()]
    t = " ".join(ln for ln in lines if ln and not HEAD.match(ln))
    t = t[t.index("— Ajalvir"):t.index("En Madrid, a 2 de")]
    ine = common.INE(W)
    assert ine.by_code["28023"].startswith("Boalo") and ine.by_code["28168"].startswith("Vellón")
    rows, none, loc, n = {}, {}, [], 0
    for x in t.split("— ")[1:]:
        name, s = (y.strip() for y in x.split(":", 1))
        n += 1
        ds = days(s)
        assert len(re.findall(r"\d+", s)) == len(ds), x
        if name in VILLAGE:
            loc.append((VILLAGE[name], {"name": name, "holidays": [{"date": d, "name": None} for d in ds]}))
            continue
        code, how = (MANUAL[name], "manual") if name in MANUAL else ine.match("28", name, fuzzy=False)
        assert code and code not in rows, (name, how)
        if not ds:
            assert s == "No comunicado por el Ayuntamiento.", x
            none[code] = "no_proposal"
            continue
        r = {"name": name, "cpro": "28", "ine": code, "match": how, "status": "boletin", "holidays": [{"date": d, "name": None} for d in ds]}
        parts = re.findall(r"([^()]+)\(([^)]+)\)", s)
        if parts:
            r["holidays"] = []
            r["localities"] = [{"name": q, "holidays": [{"date": d, "name": None} for d in days(p)]} for p, q in parts]
            r["note"] = "The bulletin gives no municipality-wide days, only days for each village of the municipality."
        rows[code] = r
    for code, v in loc:
        rows[code].setdefault("localities", []).append(v)
    print(n, "lines;", "missing:", [m for m in common.coverage(ine, list(rows.values()), ["28"]) if m[0] not in none])
    for r in rows.values():
        for who, hs in [("", r["holidays"])] + [(" / " + v["name"], v["holidays"]) for v in r.get("localities", [])]:
            if hs and len({h["date"] for h in hs}) != 2:
                print("  EXCEPTION not two days:", r["name"] + who, hs)
            for h in hs:
                if datetime.date.fromisoformat(h["date"]).weekday() == 6 or h["date"][5:] in REG:
                    print("  EXCEPTION Sunday or already a holiday:", r["name"] + who, h["date"])
    common.save_parsed(W, SID, META, list(rows.values()), "Every line read; towns published earlier by their councils give the same days.", {"no_dates": none})
    print("not communicated:", [ine.by_code[c] for c in none])


if __name__ == "__main__":
    main()
