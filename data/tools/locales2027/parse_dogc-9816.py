"""Cataluña: DOGC núm. 9816 (16-12-2026), Ordre EMT/252/2026, de 14 de desembre, festes locals 2027.

Input (both official):
  <W>/dl/dogc/dogc-1061695.json  POST https://portaldogc.gencat.cat/eadop-rest/api/dogc/documentDOGC  documentId=1061695&language=ca_ES
  <W>/dl/dogc/dogc-9816.pdf      the signed PDF: its linkDownload.linkDownloadPDF
Run:    python -I parse_dogc-9816.py <W>

One paragraph per municipality, by comarca: "Name, 16 d'agost i 13 de desembre."; an indented paragraph is an agregat (village)
of the municipality above and goes to `localities`. "Proposta no formulada" = the council sent no proposal: the
order gives no days; the municipality goes to `no_proposal`, never to `rows`.

Read twice, by two readings that share no code but the calendar: A = the JSON text, one regular expression per paragraph,
names matched with INE's dictionary; B = the PDF, tokens read from the end of the line backwards, indentation taken
from the page, names matched with data/municipios.json. The script stops if they differ in one date.
"""
import datetime
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

SID = "dogc-9816"
META = {
    "title": "Ordre EMT/252/2026, de 14 de desembre, per la qual s'estableix el calendari de festes locals a Catalunya "
             "per a l'any 2027 (DOGC núm. 9816, 16-12-2026)",
    "url": "https://dogc.gencat.cat/ca/document-del-dogc/index.html?documentId=1061695",
    "published": "2026-12-16", "region": "cataluna"}
CPROS = ("08", "17", "25", "43")
MANUAL = {  # bulletin name -> INE code (the order keeps the older name of the municipality)
    "Masarac": "17100", "Calonge": "17034", "Castell-Platja d'Aro": "17048", "Brunyola": "17028", "Bigues i Riells": "08023"}
VILLAGE = {"Avellanes, les": "25037", "Butsènit": "25138"}  # printed like a municipality, village in the 2026 order
TOWN = {"Oliola": "25150"}  # printed like a village (under Butsènit), it is a municipality
PARENT = {"Escaules, les": "17029"}  # not in the 2026 order; the municipality is Boadella i les Escaules
# Municipalities with days only by village have no line of their own in the order, so their villages come right after another
# municipality (Vielha's after Les). Their municipality is taken from the 2026 order (data/locales-2026.json), and
# only when that municipality has no line in this one.
NONE = "Proposta no formulada"


def reading_a(path):
    t = json.load(open(path, encoding="utf-8"))["textDocument"]
    out, comarca, started = [], None, False
    for p in re.findall(r"<p[^>]*>(.*?)</p>", t, re.S):
        raw = html.unescape(re.sub(r"<[^>]+>", "", p))
        ind, s = len(raw) - len(raw.lstrip("\xa0 ")), re.sub(r"\s+", " ", raw.replace("\xa0", " ")).strip()
        if s.startswith("Disposició final"):
            break
        if not s:
            continue
        if s == s.upper() and not re.search(r"\d", s):
            comarca, started = s, True
            continue
        if not started:
            continue
        m = re.fullmatch(r"(.+?), (\d{1,2}) (?:de |d')(\w+) [iI] (\d{1,2}) (?:de |d')(\w+)\.?", s)
        if m:
            out.append((ind > 0, m[1], [common.iso(m[2], m[3]), common.iso(m[4], m[5])], comarca))
        elif re.fullmatch(r"(.+?),? " + NONE + r"\.?", s, re.I):
            out.append((ind > 0, re.fullmatch(r"(.+?),? " + NONE + r"\.?", s, re.I)[1], None, comarca))
        else:
            out.append((ind > 0, s, "heading" if not re.search(r"\d", s) else "?", comarca))
    return out


def reading_b(path):
    import pymupdf
    lines = []
    for page in pymupdf.open(path):
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                y = ln["bbox"][1]
                if 90 < y < 800:
                    lines.append("".join(s["text"] for s in ln["spans"]))
    out, started, hold = [], False, ""
    for ln in lines:
        if ln.strip() == "Disposició final":
            break
        if not started:
            started = ln.strip() == "ALT CAMP"
            continue
        if not ln.strip() or ln.strip().isupper():
            continue
        ln = hold + (" " + ln.strip() if hold else ln)
        hold = ""
        w = ln.strip().rstrip(".").split()
        if w[-2:] == ["no", "formulada"]:
            out.append((ln[0] in " \xa0", " ".join(w[:-3]).rstrip(","), None))
            continue
        ds, k = [], len(w)
        while len(ds) < 2 and k >= 2:
            if w[k - 1][:2] in ("d'", "d’") and w[k - 2].isdigit():
                mo, da, k2 = w[k - 1][2:], w[k - 2], k - 2
            elif k >= 3 and w[k - 2] == "de" and w[k - 3].isdigit():
                mo, da, k2 = w[k - 1], w[k - 3], k - 3
            else:
                break
            ds.insert(0, datetime.date(2027, common.month_num(mo), int(da)).isoformat())
            k = k2 - 1 if w[k2 - 1] in ("i", "I") else k2
        if len(ds) == 2:
            out.append((ln[0] in " \xa0", " ".join(w[:k]).rstrip(","), ds))
        elif not any(c.isdigit() for c in ln) and "roposta" not in ln:
            out.append((ln[0] in " \xa0", " ".join(w), "heading"))  # a municipality that has only the days of its villages
        else:
            hold = ln
    if hold:
        print("B left over:", hold)
    return out


def pretty(n):
    m = re.match(r"^(.*),\s*(el|la|els|les|l'|es|sa|lo|los|las)$", n, re.I)
    if not m:
        return n
    a = m[2][0].upper() + m[2][1:]
    return a + m[1] if a.endswith("'") else f"{a} {m[1]}"


def main():
    W = common.workdir_from_argv()
    A = reading_a(os.path.join(W, "dl", "dogc", "dogc-1061695.json"))
    B = reading_b(os.path.join(W, "dl", "dogc", "dogc-9816.pdf"))
    a, b = [x[:3] for x in A], B
    f = lambda L: [(i, re.sub(r"\s+", " ", n), d) for i, n, d in L]
    a, b = f(a), f(b)
    for x in a:
        assert x[2] != "?", x
    print("reading A", len(a), "entries, reading B", len(b), "entries; equal:", a == b)
    if a != b:
        import difflib
        for x in difflib.unified_diff([str(q) for q in a], [str(q) for q in b], lineterm="", n=0):
            print("  ", x)
        sys.exit("STOP: the two readings differ")
    # names, twice as well: INE's dictionary, and the catalogue of the site
    ine = common.INE(W)
    cat = {}
    for m in json.load(open(os.path.join(common.REPO, "data", "municipios.json"), encoding="utf-8"))["municipios"]:
        if m["province_code"] in CPROS:
            for n in {m["name"], m["ine_name"], m["name_es"], *m["aliases"]}:
                cat.setdefault(re.sub(r"[^a-z]", "", common.strip_accents(pretty(n)).lower()), set()).add(m["ine"])
    parent = {}
    for k, v in json.load(open(os.path.join(common.REPO, "data", "locales-2026.json"), encoding="utf-8"))["municipios"].items():
        for n in v.get("nucleos") or [] if k[:2] in CPROS else []:
            parent.setdefault(common.norm(n["name"]), set()).add(k)
    own = {c for ind, n, ds, _ in A if not ind for c in [MANUAL.get(n)] + [c for c, h in (ine.match(p, n, fuzzy=False) for p in CPROS)] if c}
    own |= set(TOWN.values())
    rows, none, cur, bad, moved, by = [], [], None, [], [], {}
    for ind, name, ds, comarca in A:
        ind = (ind or name in VILLAGE) and name not in TOWN
        if ind:
            to = {VILLAGE.get(name) or PARENT.get(name)} - {None} or parent.get(common.norm(pretty(name)), set()) - own
            if to and to != {cur["ine"]}:
                assert len(to) == 1, (name, to)
                code = to.pop()
                if code not in by:
                    by[code] = {"name": ine.by_code[code], "cpro": code[:2], "ine": code, "match": "by its villages", "holidays": [],
                                "status": "boletin", "none": False, "heading": True}
                    rows.append(by[code])
                moved.append((name, cur["name"], ine.by_code[code]))
                target = by[code]
            else:
                target = cur
            if ds == "heading":
                sys.exit(f"STOP: village without days: {name}")
            if ds:
                target.setdefault("localities", []).append({"name": pretty(name), "holidays": [{"date": d, "name": None} for d in sorted(ds)]})
            else:
                target.setdefault("loc_none", []).append(pretty(name))
            continue
        code, how = MANUAL.get(name), "manual"
        if not code:
            hits = {c for c, h in (ine.match(p, name, fuzzy=False) for p in CPROS) if c}
            code, how = (hits.pop(), "exact") if len(hits) == 1 else (None, "none" if not hits else "many " + ",".join(sorted(hits)))
        other = cat.get(re.sub(r"[^a-z]", "", common.strip_accents(pretty(name)).lower()), set())
        if not code or (how != "manual" and other != {code}):
            bad.append((name, comarca, code, how, sorted(other)))
        cur = {"name": name, "cpro": code and code[:2], "ine": code, "match": how, "holidays": [{"date": d, "name": None} for d in ([] if ds == "heading" else sorted(ds or []))],
               "status": "boletin", "none": ds is None, "heading": ds == "heading"}
        rows.append(cur)
        by[code] = cur
    for x in bad:
        print("  NAME TO SETTLE:", x)
    codes = [r["ine"] for r in rows]
    print("municipalities", len(rows), "repeated", sorted({c for c in codes if c and codes.count(c) > 1}))
    absent = common.coverage(ine, rows, CPROS)
    print("not in the order:", absent)
    print("villages given to another municipality than the line above:", len(moved), sorted({m[2] for m in moved}))
    if bad:
        sys.exit("STOP: names to settle")
    keep, blank = [], []
    for r in rows:
        lost, loc = r.pop("loc_none", []), r.get("localities")
        if r.pop("heading"):
            if not loc:  # named without days and without "Proposta no formulada"
                blank.append(r["ine"])
                continue
            r["note"] = "The order gives no municipality-wide days, only days for each village of the municipality."
        if r.pop("none"):
            if not loc:
                none.append(r["ine"])
                continue
            r["note"] = "The order gives no municipality-wide days (the council made no proposal), only days for villages of the municipality."
        if lost:
            r["note"] = (r.get("note", "") + " No proposal for: " + ", ".join(lost) + ".").strip()
        keep.append(r)
    checks(keep, ine)
    common.save_parsed(W, SID, META, keep, "Whole order read twice from two official files (JSON text and signed PDF): equal in every date.",
                       {"no_dates": {**{c: "no_proposal" for c in none}, **{c: "blank" for c in blank}, **{c: "absent" for c, _ in absent}}})
    print("no proposal", len(none), "named without days", [ine.by_code[c] for c in blank], "with villages", sum("localities" in r for r in keep))


def checks(rows, ine):
    reg = {"01-01", "01-06", "03-26", "03-29", "05-01", "06-24", "09-11", "10-12", "11-01", "12-06", "12-08", "12-25"}
    aran = {"25025", "25031", "25045", "25057", "25059", "25063", "25121", "25243", "25247"}
    for r in rows:
        g = (reg - {"03-29"}) | {"06-17"} if r["ine"] in aran else reg
        for who, hs in [("", r["holidays"])] + [(" / " + x["name"], x["holidays"]) for x in r.get("localities", [])]:
            for h in hs:
                d = datetime.date.fromisoformat(h["date"])
                if d.weekday() == 6 or h["date"][5:] in g:
                    print("  EXCEPTION", ine.by_code[r["ine"]] + who, h["date"], "Sunday" if d.weekday() == 6 else "already a holiday in Catalonia")
            if hs and len({h["date"] for h in hs}) != 2:
                print("  EXCEPTION", ine.by_code[r["ine"]] + who, "same day twice", hs)


if __name__ == "__main__":
    main()
