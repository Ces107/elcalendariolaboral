"""Navarra: BON núm. 243 (04-12-2026). RESOLUCIÓN 584/2026, de 19 de noviembre, del director general de Economía
Social y Trabajo, por la que se determinan las fiestas locales para el año 2027, con carácter retribuido y no
recuperable, en el ámbito de la Comunidad Foral de Navarra.

Input:  <W>/dl/bon/bon243-20.html   (https://bon.navarra.es/es/anuncio/-/texto/2026/243/20, saved as is)
Run:    python -I parse_bon-243.py <W>

- 3 December (San Francisco Javier, Día de Navarra) is the local day common to all Navarra (Resolución 232/2026, de 13
  de mayo, BON 103), cited in the preamble of 584/2026. Every municipality gets it.
- The annex is a two-column table LOCALIDAD / FESTIVIDAD 2027 with one day per locality (municipality or concejo).
  "VILLAGE (Municipality)" rows go to the municipality's `localities`. A row whose name is a municipality gives its
  own day. Rows that are neither (a concejo printed without its municipality) are reported and left out, as in 2026.
- Weekday rules ("Lunes siguiente al primer domingo de mayo", "Tercer sábado de septiembre", "Lunes de Pentecostés",
  "2.º viernes de noviembre") are converted for 2027 and the printed text is kept in `note`. "Viernes de carnaval"
  (Arantza) is ambiguous and not converted: that row keeps only 3 December, with a note.
- Dates that fell on a Sunday or holiday were already moved by the Dirección General (preamble), so the table is
  taken as printed.
"""
import datetime as dt
import html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

SID = "bon-243"
META = {
    "title": "Resolución 584/2026, de 19 de noviembre, del director general de Economía Social y Trabajo, por la que "
             "se determinan las fiestas locales para el año 2027 en el ámbito de la Comunidad Foral de Navarra (BON "
             "núm. 243, 04-12-2026); 3 de diciembre común a toda Navarra por la Resolución 232/2026, de 13 de mayo "
             "(BON núm. 103, 28-05-2026)",
    "url": "https://bon.navarra.es/es/anuncio/-/texto/2026/243/20",
    "published": "2026-12-04",
    "region": "navarra",
}
NAVARRA = {"date": "2027-12-03", "name": "San Francisco Javier, Día de Navarra"}
EASTER = dt.date(2027, 3, 28)
FIXED = {"lunes de pentecostés": EASTER + dt.timedelta(days=50),
         "segundo día de pentecostés": EASTER + dt.timedelta(days=50),
         "martes de carnaval": EASTER - dt.timedelta(days=47),
         "lunes de carnaval": EASTER - dt.timedelta(days=48),
         "festividad de la ascensión": EASTER + dt.timedelta(days=39)}
DIA = {d: i for i, d in enumerate(["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"])}
ORD = {"primer": 1, "1.º": 1, "segundo": 2, "2.º": 2, "tercer": 3, "3.º": 3, "cuarto": 4, "4.º": 4, "quinto": 5}
MANUAL = {  # bulletin name (row or bracketed parent) -> INE code
    "Atez": "31040",  # INE Atetz
    "Orotzbetelu": "31199",  # INE Oroz-Betelu/Orotz-Betelu
    "Urrotz": "31244",  # INE Urroz (Basque Urrotz), not Urroz-Villa
    "Urrozvilla": "31243",  # INE Urroz-Villa
    "Oitz": "31187",  # INE Oiz
    "Goñi": "31118",  # INE Val de Goñi/Goñerri
    "Sarasíbar": "31098",  # concejo of Esteribar: ERREA (Sarasíbar) -> locality of Esteribar
}
ROW_AS_MUNI = {"ESPARZA (Salazar)": "31095"}  # the village row is the municipality Esparza de Salazar
VILLAGE_OF = {  # concejos printed without their municipality, for municipalities made of 2-3 villages
    "LABAIEN": "31137",  # Beintza-Labaien
    "BIURRUN": "31056", "OLCOZ": "31056",  # Biurrun-Olcoz
    "TIEBAS": "31228", "MURUARTE DE RETA": "31228",  # Tiebas-Muruarte de Reta
    "LEGASA": "31054", "NARBARTE": "31054", "OIEREGI": "31054",  # Bertizarana
}
SPOTCHECK = ("694 table rows; all 272 Navarra municipalities covered (241 with their own row, 31 only through "
             "villages/concejos, Arantza with 'Viernes de carnaval' not converted); 270 concejo rows printed without "
             "their municipality are left out, as in 2026. Re-read against the bulletin text: Pamplona 29 Nov, Tudela "
             "26 Jul, Estella-Lizarra 25 May, Tafalla 20 Jan, Burlada 24 Jun, Irurtzun 11 Nov; rules converted by "
             "hand: Ansoáin 'Viernes anterior al tercer domingo de septiembre' = 17 Sep, Huarte 'Tercer lunes de "
             "septiembre' = 20 Sep, Bézquiz 'Lunes siguiente al primer domingo de mayo' = 3 May, Eransus 'Festividad "
             "de la Ascensión' = 6 May (Easter 28 Mar 2027) - all match.")


def nth(wd, n, month):
    d = dt.date(2027, month, 1)
    d += dt.timedelta(days=(wd - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def last(wd, month):
    d = (dt.date(2027, month + 1, 1) if month < 12 else dt.date(2028, 1, 1)) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - wd) % 7)


def to_date(s0):
    """-> (iso, printed rule or None) or (None, None)."""
    s = re.sub(r"\s+", " ", s0.strip().lower())
    m = re.fullmatch(r"(\d{1,2}) de (\w+)", s)
    if m and common.month_num(m.group(2)):
        return common.iso(int(m.group(1)), m.group(2)), None
    if s in FIXED:
        return FIXED[s].isoformat(), s0.strip()
    m = re.fullmatch(r"(\w+) (siguiente|anterior) al (\w+) domingo de (\w+)", s)
    if m and m.group(1) in DIA and m.group(3) in ORD and common.month_num(m.group(4)):
        sun = nth(6, ORD[m.group(3)], common.month_num(m.group(4)))
        wd = DIA[m.group(1)]
        if m.group(2) == "siguiente":
            d = sun + dt.timedelta(days=(wd - 6) % 7 or 7)
        else:
            d = sun - dt.timedelta(days=(6 - wd) % 7 or 7)
        return d.isoformat(), s0.strip()
    m = re.fullmatch(r"(\S+) (\w+) de (\w+)", s)
    if m and m.group(1) in ORD and m.group(2) in DIA and common.month_num(m.group(3)):
        return nth(DIA[m.group(2)], ORD[m.group(1)], common.month_num(m.group(3))).isoformat(), s0.strip()
    if m and m.group(1) == "último" and m.group(2) in DIA and common.month_num(m.group(3)):
        return last(DIA[m.group(2)], common.month_num(m.group(3))).isoformat(), s0.strip()
    return None, None


def strict(ine, codes, name):
    """INE code whose own name keys contain the whole bulletin name (or every '/' part of it), else (None, why).
    common.INE.match also accepts a single '/' part, which pairs concejos like HIRIBERRI/VILLANUEVA (Arakil) with
    the municipality Hiriberri/Villanueva de Aezkoa."""
    if common.norm(name) in {common.norm(k) for k in MANUAL}:
        return MANUAL[[k for k in MANUAL if common.norm(k) == common.norm(name)][0]], "manual"
    parts = [common.norm(x) for x in name.split("/") if x.strip()]
    hits = [c for c in codes if all(x in common.name_keys(ine.by_code[c]) for x in parts)]
    if len(hits) == 1:
        return hits[0], "exact"
    return None, ("ambiguous:" + ",".join(hits)) if hits else "none"


def table(path):
    t = open(path, encoding="utf-8").read()
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, flags=re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
        assert len(cells) == 2, cells
        if cells[0] != "LOCALIDAD":
            out.append(tuple(cells))
    return out


def main():
    W = common.workdir_from_argv()
    ine = common.INE(W)
    for bname, code in MANUAL.items():
        ine.add_manual("31", bname, code)
    navarra = ine.by_prov["31"]
    rows_in = table(os.path.join(W, "dl", "bon", "bon243-20.html"))
    print("table rows:", len(rows_in))
    own, locs, report = {}, {}, []
    for loc, when in rows_in:
        d, rule = to_date(when)
        m = re.fullmatch(r"(.+?) \((.+)\)", loc)
        if loc in ROW_AS_MUNI:
            code = ROW_AS_MUNI[loc]
            assert code not in own, (loc, code)
            own[code] = (loc, when, d, rule, "manual")
            continue
        if loc in VILLAGE_OF:
            m = (loc, ine.by_code[VILLAGE_OF[loc]])
        if loc in VILLAGE_OF or m:
            vname, p = (m[0], m[1]) if isinstance(m, tuple) else (m.group(1), m.group(2))
            parent, how = (VILLAGE_OF[loc], "manual") if loc in VILLAGE_OF else strict(ine, navarra, p)
            if not parent:
                for pre in ("Valle de ", "Cendea de "):
                    parent, how = strict(ine, navarra, pre + p)
                    if parent:
                        break
            if not parent:  # "Urraúl alto" -> "Urraul Alto"; "Lizoain" -> "Lizoain-Arriasgoiti"
                starts = [c for c in navarra if any(k.startswith(common.norm(p)) for k in common.name_keys(ine.by_code[c]))]
                if len(starts) == 1:
                    parent, how = starts[0], "prefix"
            if not parent:
                report.append(f"PARENT NOT FOUND: {loc}: {when}")
                continue
            if not d:
                report.append(f"NOT CONVERTED (village): {loc}: {when}")
                continue
            if how != "exact":
                print(f"PARENT via {how}: {loc} -> {ine.by_code[parent]}")
            h = {"date": d, "name": None}
            locs.setdefault(parent, []).append({"name": vname.title(), "holidays": [h], **({"rule": rule} if rule else {})})
            continue
        code, how = strict(ine, navarra, loc)
        if not code:
            fz, fhow = ine.match("31", loc)
            report.append(f"NOT A MUNICIPALITY (left out): {loc}: {when}" + (f"   [fuzzy would be {ine.by_code[fz]} {fhow}]" if fz else ""))
            continue
        assert code not in own, (loc, code, own[code])
        own[code] = (loc, when, d, rule, how)
    rows = []
    for code in sorted(set(own) | set(locs)):
        hs = [dict(NAVARRA)]
        notes = ["3 December (Día de Navarra) is the local holiday common to all Navarra (Resolución 232/2026)."]
        name, how = ine.by_code[code], "parent"
        if code in own:
            loc, when, d, rule, how = own[code]
            name = loc
            if not d:
                notes.append(f"The municipality's own day is printed as '{when}' and is not converted to a date.")
            elif d == NAVARRA["date"]:
                notes.append("The municipality's own day is also 3 December.")
            else:
                hs.append({"date": d, "name": None})
                if rule:
                    notes.append(f"Own day printed as '{rule}'.")
                if dt.date.fromisoformat(d).weekday() == 6:
                    notes.append(f"{d} falls on a Sunday; kept as published.")
        else:
            notes.append("The resolution lists only villages/concejos of this municipality (see localities), not the "
                         "municipality as a whole.")
        row = {"name": name, "cpro": "31", "ine": code, "match": how, "status": "boletin", "holidays": hs}
        if code in locs:
            row["localities"] = sorted(locs[code], key=lambda x: x["name"])
            for x in row["localities"]:
                if x.get("rule"):
                    x["note"] = f"Printed as '{x.pop('rule')}'."
        row["note"] = " ".join(notes)
        rows.append(row)
    for r in report:
        print(r)
    print("municipalities with own day:", len(own), " with localities:", len(locs), " rows:", len(rows),
          " villages:", sum(len(v) for v in locs.values()))
    print("not in the annex:", [n for _, n in common.coverage(ine, rows, ["31"])])
    common.save_parsed(W, SID, META, rows, SPOTCHECK)


if __name__ == "__main__":
    main()
