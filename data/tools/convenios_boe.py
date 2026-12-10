#!/usr/bin/env python3
"""Convenios colectivos estatales -> data/convenios.json, read from the official BOE texts.

    python data/tools/convenios_boe.py            # download (cached), extract, verify, write data/convenios.json
    python data/tools/convenios_boe.py --refresh  # download the BOE files again (after a revision of the tables)

Two independent passes, and the JSON is written only when they agree:
  1. XML pass (https://www.boe.es/diario_boe/xml.php?id=...): paragraphs by article and the <table> cells. Every value of
     the JSON comes from here, with its source: BOE id, article or annex, a short quote and the page of the PDF.
  2. PDF pass (the BOE PDF, PyMuPDF text): the table rows are rebuilt from the page text by a separate parser (label lines,
     then the number lines, blank cells kept) and every XML row must be found there in the same order with the same
     numbers; every quoted sentence must be in the PDF text with the same number. The PDF page of each value comes from
     this pass (links go to <pdf>#page=N).
  Plus arithmetic checks that use only BOE numbers: row totals, annual = 12 x monthly + extra pays, and for contact
  center the 2026 table = 2025 table x 1.034 (the increase the 2026 act states).

Any mismatch stops the run (exit 1) and prints it; nothing is published from a value that failed.
Adding a convenio: a builder function below (see contact_center) and an entry in BUILDERS.
"""
import datetime as dt
import html
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "convenios-cache"  # git-ignored: the BOE files as downloaded
OUT = ROOT / "data" / "convenios.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; elcalendariolaboral.es data refresh)"}
REFRESH = "--refresh" in sys.argv
ERRORS = []
CHECKED = [0]  # table rows found in the PDF (all tables read, not only the published ones)


def err(msg):
    ERRORS.append(msg)
    print("MISMATCH:", msg)


def get(url, path):
    if REFRESH or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read())
    return path


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ").replace(" ", " ")).strip()


def num(s):
    """'41.801,45' -> 41801.45"""
    return float(s.replace(".", "").replace(",", "."))


NUM = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}$")
_U = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
      "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciséis": 16,
      "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiuno": 21, "veintiún": 21, "veintiuna": 21,
      "veintidós": 22, "veintitrés": 23, "veinticuatro": 24, "veinticinco": 25, "veintiséis": 26, "veintisiete": 27,
      "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
      "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300,
      "trescientas": 300, "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500,
      "seiscientos": 600, "seiscientas": 600, "setecientos": 700, "setecientas": 700, "ochocientos": 800,
      "ochocientas": 800, "novecientos": 900, "novecientas": 900}


def words_to_int(s):
    """'mil setecientas sesenta y cuatro' -> 1764 (Spanish cardinals below a million)."""
    total, cur = 0, 0
    for w in s.lower().split():
        if w == "y":
            continue
        if w == "mil":
            total += (cur or 1) * 1000
            cur = 0
        elif w in _U:
            cur += _U[w]
        else:
            raise ValueError(f"not a number word: {w!r} in {s!r}")
    return total + cur


# ---------------------------------------------------------------- pass 1: the BOE XML

class Doc:
    def __init__(self, boe_id):
        self.id = boe_id
        x = get(f"https://www.boe.es/diario_boe/xml.php?id={boe_id}", CACHE / f"{boe_id}.xml").read_text("utf-8")
        meta = lambda tag: clean(m.group(1)) if (m := re.search(fr"<{tag}[^>]*>(.*?)</{tag}>", x, re.S)) else ""  # noqa: E731
        self.title = meta("titulo")
        self.pub = dt.datetime.strptime(meta("fecha_publicacion"), "%Y%m%d").date().isoformat()
        self.url_pdf = "https://www.boe.es" + meta("url_pdf") if meta("url_pdf").startswith("/") else meta("url_pdf")
        self.url_html = f"https://www.boe.es/diario_boe/txt.php?id={boe_id}"
        body = x[x.find("<texto>"):]
        self.paras, self.tables = [], []  # paras: (cls, text, heading); tables: dict(rows, heading, after)
        heading, last = "", ""
        for m in re.finditer(r'<p class="(\w+)"[^>]*>(.*?)</p>|<table.*?</table>', body, re.S):
            if m.group(0).startswith("<table"):
                rows = [[clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
                        for tr in re.findall(r"<tr.*?</tr>", m.group(0), re.S)]
                cap = re.search(r"<caption>(.*?)</caption>", m.group(0), re.S)
                self.tables.append({"rows": rows, "heading": heading, "after": last, "n": len(self.tables),
                                    "caption": clean(cap.group(1)) if cap else ""})
                continue
            cls, text = m.group(1), clean(m.group(2))
            if cls in ("articulo", "anexo_num", "anexo", "capitulo_num") and text:
                heading = text
            if text:
                last = text
            self.paras.append((cls, text, heading))
        self.text = " ".join(t for _, t, _ in self.paras)
        self._pdf = None

    def article(self, label):
        """Paragraphs under the heading that starts with `label` ('Artículo 22.', 'Disposición transitoria segunda')."""
        out = [t for c, t, h in self.paras if h.startswith(label) and c not in ("articulo",)]
        if not out:
            raise KeyError(f"{self.id}: no paragraphs under {label!r}")
        return out

    def find(self, label, rx, conv=lambda m: m.group(1)):
        """First paragraph of `label` that matches `rx` -> (value, quote). The quote is that sentence."""
        for p in self.article(label):
            m = re.search(rx, p)
            if m:
                s = max(p.rfind(". ", 0, m.start()) + 2, 0) if p.rfind(". ", 0, m.start()) >= 0 else 0
                e = p.find(". ", m.end())
                quote = p[s:e + 1 if e >= 0 else len(p)].strip()
                return conv(m), quote
        raise KeyError(f"{self.id}: {rx!r} not found under {label!r}")

    # ------------------------------------------------------------ pass 2: the BOE PDF

    @property
    def pdf(self):
        if self._pdf is None:
            import pymupdf
            path = get(self.url_pdf, CACHE / f"{self.id}.pdf")
            with pymupdf.open(path) as d:
                self._pdf = [p.get_text() for p in d]
        return self._pdf


FOOT = re.compile(r"^(BOLETÍN OFICIAL DEL ESTADO|Núm\. \d+|(Lunes|Martes|Miércoles|Jueves|Viernes|Sábado|Domingo) \d+ de |"
                  r"Sec\. [IVX]+\.|cve: BOE|Verificable en|D\. L\.:|ISSN)")


def pdf_rows(doc):
    """Table rows rebuilt from the PDF text alone: text lines form the label, then one line per cell (a number, or a
    blank line for an empty cell) until the next text line. Returns [(label, values, page)]."""
    rows, label, vals, page = [], [], [], 0
    for pi, t in enumerate(doc.pdf, 1):
        for line in t.split("\n"):
            s = line.strip()
            if FOOT.match(s):
                continue
            if s and all(NUM.match(w) for w in s.split()):  # one number, or several cells on one line ("186,50 2.213,64")
                if not vals:
                    page = pi
                vals.extend(s.split())
            elif s == "" and line != "":  # a cell with a space only: an empty cell inside the row
                if vals:
                    vals.append(None)
            elif s:
                if vals:
                    while vals and vals[-1] is None:
                        vals.pop()
                    rows.append((" ".join(label), vals, page))
                    label, vals = [], []
                label.append(s)
                label = label[-6:]
    if vals:
        rows.append((" ".join(label), vals, page))
    return rows


def squash(s):
    return re.sub(r"[\s\-–]+", "", s).lower()


class Verifier:
    """Matches the XML table rows of one document against its PDF rows, in order."""

    def __init__(self, doc):
        self.doc, self.rows, self.i = doc, pdf_rows(doc), 0

    def row(self, label, values):
        """values: the XML cells from the first number to the last ('' for empty). Returns the PDF page."""
        want = [v or None for v in values]
        for k in range(self.i, len(self.rows)):
            lab, vals, page = self.rows[k]
            if vals == want and (not label or squash(label)[-25:] in squash(lab)):
                self.i = k + 1
                CHECKED[0] += 1
                return page
        err(f"{self.doc.id}: row {label!r} {values} not found in the PDF in this order")
        return None

    def lines(self, label, values):
        """For rows the PDF does not lay out one cell per line: the label and its cells must be consecutive PDF lines,
        either one line each ('Primer año.', '20.556,80.', ...) or all on one line ('Plus transitorio. 677,56 704,66')."""
        values, one = list(values), " ".join([label] + list(values))
        for pi, t in enumerate(self.doc.pdf, 1):
            ls = [x.strip() for x in t.split("\n") if x.strip() and not FOOT.match(x.strip())]
            for k in range(len(ls)):
                # the label may wrap over up to three PDF lines; the cells follow, one per line
                if ls[k] == one or any(" ".join(ls[k:k + j]) == label and ls[k + j:k + j + len(values)] == values for j in (1, 2, 3)):
                    CHECKED[0] += 1
                    return pi
        err(f"{self.doc.id}: row {label!r} {values} not found as PDF lines")
        return None

    def quote(self, quote, value_txt):
        """The XML sentence must be in the PDF text (lines joined, hyphenation undone) and contain value_txt."""
        full = squash(quote)
        q = full[:160]
        for pi, t in enumerate(self.doc.pdf, 1):
            nxt = self.doc.pdf[pi] if pi < len(self.doc.pdf) else ""
            both = (t + "\n" + "\n".join(nxt.split("\n")[:12])).split("\n")  # a sentence may run onto the next page
            joined = squash(re.sub(r"-\n", "", "\n".join(x for x in both if not FOOT.match(x.strip()))))
            if q in joined:
                if squash(value_txt) not in full:
                    err(f"{self.doc.id}: value {value_txt!r} not in quote {quote[:80]!r}")
                return pi
        err(f"{self.doc.id}: quote not found in the PDF: {quote[:100]!r}")
        return None


# ---------------------------------------------------------------- helpers to build the JSON

def frag(doc, text):
    """A text fragment (#:~:text=) that points the BOE HTML page at `text`: the first words that occur once."""
    words = text.split()
    for n in range(5, min(len(words), 16) + 1):
        s = " ".join(words[:n])
        if doc.text.count(s) == 1:
            return s
    return " ".join(words[:12])


def src(doc, where, quote, page):
    return {"doc": doc.id, "where": where, "frag": frag(doc, quote), "page": page}


def rule(doc, ver, label, rx, conv, shown, where=None):
    """A value stated in a sentence of an article: XML value, PDF check, source."""
    value, quote = doc.find(label, rx, conv)
    page = ver.quote(quote, shown(value) if callable(shown) else shown)
    return {"v": value, "quote": quote, "src": src(doc, where or label.rstrip("."), quote, page)}


def numeric_span(cells):
    idx = [k for k, c in enumerate(cells) if NUM.match(c)]
    return (idx[0], idx[-1]) if idx else (None, None)


def code(doc):
    """REGCON code of the convenio, as the BOE resolution states it."""
    m = re.search(r"[Cc]ódigo de convenio(?: n\.º)?:? ?(\d{14})", doc.text)
    if not m:
        err(f"{doc.id}: no código de convenio")
    return m.group(1) if m else None


def doc_meta(doc, role):
    return {"id": doc.id, "role": role, "title": doc.title, "pub": doc.pub, "html": doc.url_html, "pdf": doc.url_pdf}


# ---------------------------------------------------------------- contact center

def contact_center():
    base, t26, t25 = Doc("BOE-A-2023-13741"), Doc("BOE-A-2026-5300"), Doc("BOE-A-2025-8781")
    vb, v26, v25 = Verifier(base), Verifier(t26), Verifier(t25)

    def level_table(doc, ver):
        tb = next(t for t in doc.tables if t["rows"] and t["rows"][0][:2] == ["Nivel", "Salario base"])
        out = {}
        for r in tb["rows"][1:]:
            a, b = numeric_span(r)
            page = ver.row(r[0], r[a:b + 1])
            out[int(r[0])] = {"base": num(r[1]), "fest": num(r[2]), "fesp": num(r[3]), "dom": num(r[4]), "page": page}
        return tb, out

    tb26, lv26 = level_table(t26, v26)
    _, lv25 = level_table(t25, v25)
    if sorted(lv26) != list(range(1, 11)):
        err(f"contact center: levels {sorted(lv26)}")
    for k, r in lv26.items():  # the act: "queda fijadas con el incremento de un 3,4 %"
        for f in ("base", "fest", "fesp", "dom"):
            if abs(round(lv25[k][f] * 1.034, 2) - r[f]) > 0.011:
                err(f"contact center nivel {k} {f}: 2025 {lv25[k][f]} x 1.034 != 2026 {r[f]}")
    # categories per level: disposición transitoria segunda (levels after 1 January 2024)
    cats = []
    for p in base.article("Disposición transitoria segunda"):
        m = re.match(r"^(.+?): Nivel (\d+)\.$", p)
        if m:
            cats.append({"name": m.group(1), "level": int(m.group(2))})
    if len(cats) < 20:
        err(f"contact center: only {len(cats)} categories in DT 2ª")
    dt2 = base.article("Disposición transitoria segunda")
    cat_src = src(base, "Disposición transitoria segunda", dt2[1], vb.quote(dt2[1], "Nivel"))

    # plus amounts of 2026: lines "Plus de idioma (mensual): 130,95."
    def plus(label_rx, name, unit):
        for p in [t for _, t, _ in t26.paras]:
            m = re.match(label_rx + r":? ?(\d{1,3}(?:\.\d{3})*,\d{2})\.?$", p)
            if m:
                page = v26.quote(p, m.group(1))
                return {"name": name, "unit": unit, "v": num(m.group(1)), "src": src(t26, "Acta de 19-01-2026", p, page)}
        err(f"contact center: {name} not found")

    t26_page = lv26[1]["page"]
    data = {
        "slug": "contact-center", "name": "Contact center", "code": code(base),
        "title": "III Convenio colectivo de ámbito estatal del sector de contact center",
        "docs": [doc_meta(base, "convenio"), doc_meta(t26, "tablas 2026"), doc_meta(t25, "tablas 2025 (comprobación)")],
        "vigencia": {
            "desde": rule(base, vb, "Artículo 5.", r"efectos económicos al (1 de enero de 2020)", lambda m: "2020-01-01", "1 de enero de 2020"),
            "hasta": rule(base, vb, "Artículo 6.", r"hasta el (31 de diciembre del 2026)", lambda m: "2026-12-31", "31 de diciembre del 2026"),
        },
        "jornada": rule(base, vb, "Artículo 22.", r"cómputo anual será de ([a-záéíóúñ ]+?) horas", lambda m: words_to_int(m.group(1)),
                        lambda v: "mil setecientas sesenta y cuatro"),
        "jornada_semana": rule(base, vb, "Artículo 22.", r"y de (\d+) horas semanales", lambda m: int(m.group(1)), lambda v: f"{v} horas semanales"),
        "vacaciones": rule(base, vb, "Artículo 29.", r"serán de ([a-záéíóúñ ]+?) días naturales", lambda m: words_to_int(m.group(1)),
                           lambda v: "treinta y dos días naturales"),
        "vac_unit": "naturales",
        "pagas": rule(base, vb, "Artículo 47.", r"más las (dos) pagas extraordinarias", lambda m: 12 + words_to_int(m.group(1)),
                      "dos pagas extraordinarias"),
        "pagas_note": "El importe anual de la tabla ya incluye las dos pagas extra (junio y Navidad): se cobra en 14 pagas iguales, o en 12 si se pacta el prorrateo.",
        "years": {"2026": {
            "src": src(t26, "Acta de la comisión paritaria (19-01-2026)", tb26["after"], t26_page),
            "cols": [("base", "Salario base anual"), ("fest", "Recargo festivo"), ("fesp", "Recargo festivo especial"), ("dom", "Recargo domingo")],
            "rows": [{"key": f"n{k}", "label": f"Nivel {k}", "level": k, "annual": r["base"], "cells": {f: r[f] for f in ("base", "fest", "fesp", "dom")},
                      "page": r["page"]} for k, r in sorted(lv26.items())],
        }},
        "categories": cats, "categories_src": cat_src,
        "supplements": [plus(r"Plus de idioma \(mensual\)", "Plus de idioma", "€ al mes (jornada completa)"),
                        plus(r"Plus de nocturnidad \(hora\)", "Plus de nocturnidad (22:00 a 06:00)", "€ por hora"),
                        plus(r"Plus de transporte \(día\)", "Plus de transporte (entrar o salir entre las 24:00 y las 06:00)", "€ por día"),
                        plus(r"Jornada de treinta horas o mas", "Gastos de teletrabajo, jornada de 30 horas o más", "€ por día en remoto"),
                        plus(r"Jornada menos de treinta horas", "Gastos de teletrabajo, jornada de menos de 30 horas", "€ por día en remoto"),
                        plus(r"Una comida sin pernocta", "Dieta: una comida fuera, sin dormir fuera", "€"),
                        plus(r"Dos comidas sin pernocta", "Dieta: dos comidas fuera, sin dormir fuera", "€"),
                        plus(r"Precio por kilómetro", "Kilometraje con vehículo propio", "€ por km")],
        "notes": [],
    }
    # festivos: which days are "especiales" (art. 49.2)
    fe, fe_q = base.find("Artículo 49.", r"(Tendrán la consideración de festivos especiales)")
    data["festivos_especiales"] = {"quote": "25 de diciembre, 1 de enero y 6 de enero (y el 24 y el 31 de diciembre desde las 20:00)",
                                   "src": src(base, "Artículo 49", fe_q, vb.quote(fe_q, "festivos especiales"))}
    nota = next(t for _, t, _ in base.paras if t.startswith("Nota: Estos importes vienen referidos a jornadas de 8 horas"))
    data["recargo_note"] = {"quote": "Los recargos de festivo y domingo de la tabla son por una jornada de 8 horas; en jornadas más cortas se paga la parte proporcional.",
                            "src": src(base, "Anexo II, nota", nota, vb.quote(nota, "1.764"))}
    return data


# ---------------------------------------------------------------- seguridad privada

def seguridad():
    d = Doc("BOE-A-2026-8569")
    v = Verifier(d)
    COLS = [("base", "Salario base"), ("pel", "Plus peligrosidad"), ("act", "Plus actividad"), ("tra", "Plus transporte"),
            ("ves", "Plus vestuario"), ("mes", "Total mensual"), ("anual", "Total anual")]
    years, pages_by_year = {}, {}
    # Every table of the document is matched against the PDF in order (the cursor needs all of them).
    for tb in d.tables:
        m = re.search(r"retribuciones (20\d\d)$", tb["after"])
        is_main = tb["rows"] and tb["rows"][0][1:3] == ["Salario base", "Plus peligrosidad"] and m
        group, rows = "", []
        for r in tb["rows"]:
            a, b = numeric_span(r)
            if a is None:
                if is_main and len(r) == 1 and r[0]:
                    group = r[0] if not re.match(r"^[A-C]\)", r[0]) else group.split(" · ")[0] + " · " + r[0].rstrip(":")
                continue
            label = " ".join(c for c in r[:a] if c)
            page = v.row(label, r[a:b + 1])
            if is_main:
                cells = {k: (num(c) if c else 0.0) for (k, _), c in zip(COLS, r[1:8])}
                rows.append({"key": re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", label.lower()).encode("ascii", "ignore").decode()).strip("-"),
                             "label": label.rstrip("."), "group": group, "annual": cells["anual"], "cells": cells, "page": page})
        if is_main:
            y = m.group(1)
            years[y] = {"rows": rows, "src": src(d, f"Anexo primero, tabla {y}", tb["after"], rows[0]["page"]), "cols": COLS}
    # arithmetic: total mensual = sum of the five; total anual = 12 x mensual + 3 pagas of (base + peligrosidad + actividad)
    for y, Y in years.items():
        for r in Y["rows"]:
            c = r["cells"]
            if abs(round(c["base"] + c["pel"] + c["act"] + c["tra"] + c["ves"], 2) - c["mes"]) > 0.011:
                err(f"seguridad {y} {r['label']}: components != total mensual")
            if abs(round(12 * c["mes"] + 3 * (c["base"] + c["pel"] + c["act"]), 2) - c["anual"]) > 0.011:
                err(f"seguridad {y} {r['label']}: 12 x mensual + 3 pagas != total anual")
            r["extra"] = round(c["base"] + c["pel"] + c["act"], 2)
    keep = {y: years[y] for y in ("2026", "2027")}

    def by_year_table(after_rx, name):
        """Anexo segundo tables with columns 2026..2030 and one row per category or one amount row."""
        tb = next(t for t in d.tables if re.search(after_rx, t["after"]))
        hdr = next(r for r in tb["rows"] if "2026" in r)
        i26, i27 = hdr.index("2026"), hdr.index("2027")
        off = 0 if hdr[0] in ("Año",) else -1  # the quinquenio table has the years on their own row
        out = []
        for r in tb["rows"]:
            a, b = numeric_span(r)
            if a is None:
                continue
            out.append({"label": " ".join(c for c in r[:a] if c).rstrip("."), "2026": num(r[i26 + off] if off == 0 else r[a + i26]),
                        "2027": num(r[i27 + off] if off == 0 else r[a + i27])})
        return out, src(d, name, tb["after"], None)

    noct, noct_src = by_year_table(r"Plus de Trabajo Nocturno\.$", "Anexo segundo, apartado 10")
    quin, quin_src = by_year_table(r"Quinquenios\.$", "Anexo segundo, apartado 2")
    fsf, fsf_src = by_year_table(r"Plus Fin de Semana y Festivos\.$", "Anexo segundo, apartado 11")
    nav, nav_src = by_year_table(r"Nochebuena y Nochevieja\.$", "Anexo segundo, apartado 12")
    pel, pel_src = by_year_table(r"Plus de Peligrosidad Vigilantes de Seguridad de Vigilancia\.$", "Anexo segundo, apartado 3")
    # PDF page of the anexo segundo tables: the page of their first row (matched above in document order)
    for s_, rows in ((noct_src, noct), (quin_src, quin), (fsf_src, fsf), (nav_src, nav), (pel_src, pel)):
        lab = rows[0]["label"]
        hit = [p for (l, vals, p) in v.rows if squash(lab)[-20:] in squash(l) and vals and num(vals[0]) == rows[0]["2026"]]
        s_["page"] = hit[0] if hit else None
        if not hit:
            err(f"seguridad: no PDF page for {s_['where']}")
    for y in keep:
        nmap = {r["label"]: r[y] for r in noct}
        qmap = {r["label"]: r[y] for r in quin}
        for r in keep[y]["rows"]:
            r["noct"] = nmap.get(r["label"])
            r["quin"] = qmap.get(r["label"])
    data = {
        "slug": "seguridad-privada", "name": "Empresas de seguridad", "code": code(d),
        "title": "Convenio colectivo estatal de empresas de seguridad 2026-2030",
        "docs": [doc_meta(d, "convenio")],
        "vigencia": {
            "desde": rule(d, v, "Artículo 5.", r"en vigor el día (1 de enero de 2026)", lambda m: "2026-01-01", "1 de enero de 2026"),
            "hasta": rule(d, v, "Artículo 5.", r"hasta el (31 de diciembre del 2030)", lambda m: "2030-12-31", "31 de diciembre del 2030"),
        },
        "jornada": rule(d, v, "Artículo 52.", r"será de (\d\.\d{3}) horas anuales", lambda m: int(m.group(1).replace(".", "")), lambda x: "1.782 horas anuales"),
        "jornada_mes": rule(d, v, "Artículo 52.", r"a razón de (\d+) horas", lambda m: int(m.group(1)), lambda x: f"a razón de {x} horas"),
        "vacaciones": rule(d, v, "Artículo 57.", r"duración de ([a-záéíóúñ ]+?) días naturales", lambda m: words_to_int(m.group(1)),
                           lambda x: "treinta y un días naturales"),
        "vac_unit": "naturales",
        "pagas": rule(d, v, "Artículo 45.", r"percibirá (dos) gratificaciones extraordinarias", lambda m: 12 + words_to_int(m.group(1)) + 1,
                      "dos gratificaciones extraordinarias"),
        "marzo": rule(d, v, "Artículo 45.", r"(Gratificación de Marzo)", lambda m: True, "Gratificación de Marzo"),
        "pagas_note": "Tres pagas extra (julio, Navidad y marzo del año siguiente), cada una de una mensualidad de salario base más los pluses de peligrosidad y actividad, sin transporte ni vestuario. El «total anual» de la tabla ya las incluye.",
        "years": keep,
        "nocturno": {"src": noct_src}, "quinquenio": {"src": quin_src},
        "supplements_by_year": [
            {"name": "Plus de fin de semana y festivos", "unit": "€ por hora trabajada", "2026": fsf[0]["2026"], "2027": fsf[0]["2027"], "src": fsf_src},
            {"name": "Plus de Nochebuena y Nochevieja", "unit": "€ por noche trabajada", "2026": nav[0]["2026"], "2027": nav[0]["2027"], "src": nav_src},
            {"name": "Plus de peligrosidad del vigilante de vigilancia con arma", "unit": "€ al mes", "2026": pel[0]["2026"], "2027": pel[0]["2027"], "src": pel_src},
        ],
        "notes": [],
    }
    q = rule(d, v, "Artículo 42.", r"(Quinquenios)", lambda m: True, "Quinquenios")
    data["antiguedad"] = q
    data["jornada_nocturna"] = rule(d, v, "Artículo 52.", r"(entre las veintidós horas y las seis horas)", lambda m: True, "veintidós horas")
    return data


# ---------------------------------------------------------------- consultoría, TIC y estudios de mercado

def tic():
    base, t = Doc("BOE-A-2025-7766"), Doc("BOE-A-2026-9024")
    vb, vt = Verifier(base), Verifier(t)
    # area names from the nomenclature annex of the convenio (anexo II): "Área 4 (Consultoría de Negocio y Tecnológica)."
    names, names_tb = {}, None
    for tb_ in base.tables:
        for r in tb_["rows"]:
            for c in r:
                m = re.match(r"^Área (\d) \((.+?)\)+\.$", c)
                if m:
                    names.setdefault(int(m.group(1)), m.group(2).strip())
                    names_tb = names_tb or tb_
    if sorted(names) != [1, 2, 3, 4, 5, 6]:
        err(f"tic: area names {names}")
    tb = next(x for x in t.tables if any("Tablas 2026" in c for r in x["rows"][:2] for c in r))
    years = {"2026": [], "2027": []}
    area, adp = None, []
    for r in tb["rows"]:
        a, b = numeric_span(r)
        if a is None:
            continue
        lab = [c for c in r[:a] if c]
        if lab and lab[0].startswith("Área"):
            area = int(re.match(r"Área (\d)", lab[0]).group(1))
            lab = lab[1:]
        page = vt.row(" ".join(lab), r[a:b + 1])
        vals = [num(c) for c in r[a:b + 1]]
        if len(vals) != 6:
            err(f"tic: row {r} has {len(vals)} numbers")
            continue
        for y, (sb, pc, tot) in (("2026", vals[0:3]), ("2027", vals[3:6])):
            if abs(round(sb + pc, 2) - tot) > 0.011:
                err(f"tic {y} {area} {lab}: base + plus != total")
            if len(lab) == 2:  # grupo, nivel
                key, label = f"a{area}{lab[0]}{lab[1]}", f"Área {area} · Grupo {lab[0]} · Nivel {lab[1]}"
                row = {"key": key.lower(), "label": label, "area": area, "group": lab[0], "level": int(lab[1])}
            else:  # «ad personam» categories kept by the convenio (disposición transitoria primera)
                key, label = re.sub(r"[^a-z]+", "-", lab[0].lower()).strip("-"), lab[0].rstrip(".")
                row = {"key": key, "label": label, "area": None, "adp": True}
            row.update({"annual": tot, "cells": {"base": sb, "plus": pc, "total": tot}, "page": page})
            years[y].append(row)
    cols = [("base", "Salario base"), ("plus", "Plus convenio"), ("total", "Total anual")]
    first_page = years["2026"][0]["page"]
    data = {
        "slug": "consultoria-tic", "name": "Consultoría, TIC y estudios de mercado", "code": code(base),
        "title": "XIX Convenio colectivo estatal de empresas de consultoría, tecnologías de la información y estudios de mercado y de la opinión pública",
        "docs": [doc_meta(base, "convenio"), doc_meta(t, "tablas 2026 y 2027")],
        "areas": {str(k): v for k, v in sorted(names.items())},
        "areas_src": src(base, "Anexo II", "Nomenclaturas", None),
        "vigencia": {
            "desde": rule(base, vb, "Artículo 4.", r"se retrotrae a (1 de enero del año 2025)", lambda m: "2025-01-01", "1 de enero del año 2025"),
            "hasta": rule(base, vb, "Artículo 4.", r"vigencia el (31 de diciembre de 2027)", lambda m: "2027-12-31", "31 de diciembre de 2027"),
        },
        "jornada": rule(base, vb, "Artículo 20.", r"será de (\d\.\d{3}) horas anuales", lambda m: int(m.group(1).replace(".", "")), "1.800 horas anuales"),
        "intensiva": rule(base, vb, "Artículo 20.", r"(jornada intensiva en el mes de agosto)", lambda m: True, "jornada intensiva en el mes de agosto"),
        "vacaciones": rule(base, vb, "Artículo 21.", r"de [a-zé]+ \((\d+)\) días laborables", lambda m: int(m.group(1)), lambda x: f"({x}) días laborables"),
        "vac_unit": "laborables",
        "vac22": rule(base, vb, "Artículo 21.", r"disfrutarán de (veintidós) días laborables", lambda m: words_to_int(m.group(1)), "veintidós días laborables"),
        "pagas": rule(base, vb, "Artículo 28.", r"en catorce \((\d+)\) pagas", lambda m: int(m.group(1)), "catorce (14) pagas"),
        "pagas_note": "El total anual de la tabla se cobra en 14 pagas: 12 mensualidades y dos extra, en julio y diciembre (o en 12 si la empresa lo acepta).",
        "antiguedad": rule(base, vb, "Artículo 25.", r"(cinco trienios del 5 por 100)", lambda m: True, "cinco trienios del 5 por 100"),
        "years": {y: {"rows": rows, "cols": cols, "src": src(t, "Anexo I del acta de 23-03-2026", tb["after"], first_page)} for y, rows in years.items()},
        "notes": [],
    }
    hit = [p for (l, vals, p) in vb.rows if "Área 1 (BPO" in l] or [p for p, tx in enumerate(base.pdf, 1) if "Nomenclaturas" in tx]
    data["areas_src"]["page"] = hit[0] if hit else None
    return data


def heading_src(doc, ver, start, where, value_txt):
    """Source pointing at the paragraph that starts with `start` (a heading of an act), checked in the PDF."""
    p = next((t for _, t, _ in doc.paras if t.startswith(start)), None)
    if p is None:
        err(f"{doc.id}: no paragraph starting {start!r}")
        return {"doc": doc.id, "where": where, "frag": start, "page": None}
    return src(doc, where, p, ver.quote(p, value_txt))


def factor_check(name, old, new, f, tol=0.011):
    """new must be old x f before rounding to the cent (the acts round each amount on its own)."""
    if abs(old * f - new) > tol:
        err(f"{name}: {old} x {f} = {old * f:.4f}, the BOE says {new}")


# ---------------------------------------------------------------- industria química

def quimica():
    base, t26, t25 = Doc("BOE-A-2025-3083"), Doc("BOE-A-2026-3870"), Doc("BOE-A-2025-6079")
    vb, v26, v25 = Verifier(base), Verifier(t26), Verifier(t25)

    def read(doc, ver):
        """Every table row with a number, PDF-checked in document order -> {(section, label): (value, page, label)}.
        The first table with Grupo 1..8 is the SMG (art. 32), the second the SMG of continuous shifts (art. 47.6)."""
        out, n_grupo = {}, 0
        for tb in doc.tables:
            sec = "plus"
            if any(r and r[0].startswith("Grupo 1") for r in tb["rows"]):
                n_grupo += 1
                sec = "smg" if n_grupo == 1 else "turnos"
            for r in tb["rows"]:
                a, b = numeric_span(r)
                if a is None:
                    continue
                page = ver.row(r[0], r[a:b + 1])
                out[(sec, r[0].rstrip(".").lower())] = (num(r[a]), page, r[0].rstrip("."))
        return out

    m26, m25 = read(t26, v26), read(t25, v25)
    f_smg = rule(t26, v26, "", r"Igual porcentaje de incremento del (3) %", lambda m: 1 + int(m.group(1)) / 100, "3 %",
                 where="Acta de 27-01-2026, punto II")
    f_plus = rule(t26, v26, "", r"se actualizan en un (5) %", lambda m: 1 + int(m.group(1)) / 100, "5 %",
                  where="Acta de 27-01-2026, punto II")
    five = {("plus", "nocturnidad"), ("plus", "plus de turnicidad"), ("plus", "plus de festivo")}
    for k, (v, _, lab) in m26.items():
        if k not in m25:
            err(f"química: {k} has no 2025 value")
            continue
        factor_check(f"química {k[0]} {lab}", m25[k][0], v, f_plus["v"] if k in five else f_smg["v"])
    if sorted(k[1] for k in m26 if k[0] == "smg") != [f"grupo {g}" for g in range(1, 9)]:
        err("química: SMG table is not grupos 1 to 8")

    rows = []
    for g in range(1, 9):
        smg, page, _ = m26[("smg", f"grupo {g}")]
        tur, tpage, _ = m26[("turnos", f"grupo {g}")]
        rows.append({"key": f"g{g}", "label": f"Grupo {g}", "group": "", "annual": smg, "page": page,
                     "cells": {"smg": smg, "turnos": tur}, "pages": {"turnos": tpage},
                     "opts": [{"key": f"g{g}", "label": f"Grupo {g}", "a": smg},
                              {"key": f"g{g}t", "label": f"Grupo {g}, turnos en proceso continuo", "a": tur}]})
    s32 = heading_src(t26, v26, "Artículo 32.", "Acta de 27-01-2026, artículo 32", "2026")
    s476 = heading_src(t26, v26, "Artículo 47.6", "Acta de 27-01-2026, artículo 47.6", "2026")
    s32["page"], s476["page"] = rows[0]["page"], rows[0]["pages"]["turnos"]

    def sup(key, name, unit, start, where):
        v, page, _ = m26[key]
        s = heading_src(t26, v26, start, where, "2026")
        s["page"] = page
        return {"name": name, "unit": unit, "v": v, "src": s}

    data = {
        "slug": "industria-quimica", "name": "Industria química", "code": code(base),
        "title": "XXI Convenio colectivo general de la industria química",
        "docs": [doc_meta(base, "convenio"), doc_meta(t26, "tablas 2026"), doc_meta(t25, "tablas 2025 (comprobación)")],
        "vigencia": {
            "desde": rule(base, vb, "Artículo 4.", r"(entrará en vigor a partir de su publicación)", lambda m: base.pub, "publicación"),
            "hasta": rule(base, vb, "Artículo 4.", r"hasta el (31 de diciembre del año 2026)", lambda m: "2026-12-31", "31 de diciembre del año 2026"),
        },
        "jornada": rule(base, vb, "Artículo 42.", r"y de (1\.744) horas de trabajo efectivo desde el 1 de enero de 2026",
                        lambda m: int(m.group(1).replace(".", "")), "1.744 horas"),
        "vacaciones": rule(base, vb, "Artículo 49.", r"será de (treinta) días naturales", lambda m: words_to_int(m.group(1)), "treinta días naturales"),
        "vac_unit": "naturales",
        "vac_lab": rule(base, vb, "Artículo 49.", r"o (veintidós) laborables", lambda m: words_to_int(m.group(1)), "veintidós laborables"),
        "pagas": rule(base, vb, "Artículo 30.", r"en (doce) mensualidades más (dos) pagas extraordinarias",
                      lambda m: words_to_int(m.group(1)) + words_to_int(m.group(2)), "doce mensualidades más dos pagas extraordinarias"),
        "smg_def": rule(base, vb, "Artículo 31.", r"(No se incluyen en el SMG)", lambda m: True, "No se incluyen en el SMG"),
        "antiguedad": rule(base, vb, "Artículo 39.", r"(quedará congelado)", lambda m: True, "congelado"),
        "factor": {"smg": f_smg, "plus": f_plus},
        "years": {"2026": {"src": s32, "src2": s476, "rows": rows,
                           "cols": [("smg", "Salario mínimo garantizado anual"), ("turnos", "Turnos en proceso continuo (anual)")]}},
        "supplements": [sup(("plus", "nocturnidad"), "Plus de nocturnidad (mínimo)", "€ por noche completa trabajada", "Artículo 40.", "Acta de 27-01-2026, artículo 40"),
                        sup(("plus", "plus de turnicidad"), "Plus de turnicidad (turnos rotativos que no son de proceso continuo)", "€ por día trabajado a turnos", "Artículo 47.7", "Acta de 27-01-2026, artículo 47.7"),
                        sup(("plus", "plus de festivo"), "Plus de festivo (en esos mismos turnos)", "€ por domingo o festivo completo trabajado", "Artículo 47.7", "Acta de 27-01-2026, artículo 47.7"),
                        sup(("plus", "compensación trabajo a distancia"), "Compensación por trabajo a distancia", "€ al mes (jornada completa, 100 % en remoto)", "Artículo 11.6", "Acta de 27-01-2026, artículo 11.6"),
                        sup(("plus", "realizando una comida fuera"), "Dieta: una comida fuera", "€ por día", "Artículo 28.4", "Acta de 27-01-2026, artículo 28.4"),
                        sup(("plus", "realizando dos comidas fuera"), "Dieta: dos comidas fuera", "€ por día", "Artículo 28.4", "Acta de 27-01-2026, artículo 28.4"),
                        sup(("plus", "realizando dos comidas fuera y pernoctando fuera del domicilio"), "Dieta: dos comidas y dormir fuera", "€ por día", "Artículo 28.4", "Acta de 27-01-2026, artículo 28.4")],
        "notes": [],
    }
    return data


# ---------------------------------------------------------------- grandes almacenes

def grandes_almacenes():
    base, t26, t25, rev = Doc("BOE-A-2023-13740"), Doc("BOE-A-2026-3276"), Doc("BOE-A-2024-15640"), Doc("BOE-A-2026-12012")
    vb, v26, v25, vr = Verifier(base), Verifier(t26), Verifier(t25), Verifier(rev)
    HOUR = re.compile(r"^\d{1,2},\d{5}$")

    def read(doc, ver, year):
        """Rows of the table headed «Salario anual <year>»: {group: (annual, hourly, page)}. Every table with numbers is
        matched against the PDF in order; the hourly value (5 decimals) must be on the PDF page of its row."""
        out = {}
        for tb in doc.tables:
            this = bool(tb["rows"]) and any(f"Salario anual {year}" in c for c in tb["rows"][0])
            for r in tb["rows"]:
                a, b = numeric_span(r)
                if a is None:
                    continue
                page = ver.row(r[0], r[a:b + 1])
                if this:
                    hour = r[b + 1] if len(r) > b + 1 else ""
                    if not HOUR.match(hour) or not page or hour not in doc.pdf[page - 1]:
                        err(f"{doc.id}: hourly value {hour!r} of {r[0]} not on its PDF page")
                    out[r[0].rstrip(".")] = (num(r[a]), num(hour) if HOUR.match(hour) else 0.0, page)
        if not out:
            err(f"{doc.id}: no table «Salario anual {year}»")
        return out

    g26, g25 = read(t26, v26, "2026"), read(t25, v25, "2025")
    inc = rule(t26, v26, "", r"el incremento fijo del (2)%", lambda m: 1 + int(m.group(1)) / 100, "2%", where="Acta de 29-12-2025")
    jor = rule(base, vb, "Artículo 26.", r"será de (1770) horas de trabajo efectivo", lambda m: int(m.group(1)), "1770 horas")
    for g, (a, h, _) in g26.items():
        a0, h0, _ = g25[g]
        factor_check(f"grandes almacenes {g} anual", a0, a, inc["v"])
        factor_check(f"grandes almacenes {g} hora", h0, h, inc["v"], tol=0.000011)
        # art. 24: salario/hora = retribución anual / horas anuales del art. 26 (hourly rounded to 5 decimals)
        factor_check(f"grandes almacenes {g} hora x {jor['v']}", h, a, jor["v"], tol=0.015)
    if list(g26) != ["Base", "Profesional", "Coordinador", "Técnicos"]:
        err(f"grandes almacenes: groups {list(g26)}")
    # what each group is: the first sentence (training level) of its definition, art. 6
    gdef = {}
    for p in base.article("Artículo 6."):
        m = re.match(r"^Grupo de (personal base|profesionales de coordinación|profesionales|técnicos/técnicas)\. ((?:Formación|Titulación) .+?)\.(?= [A-ZÁÉÍÓÚ])", p)
        if m:
            gdef[{"personal base": "Base", "profesionales": "Profesional", "profesionales de coordinación": "Coordinador",
                  "técnicos/técnicas": "Técnicos"}[m.group(1)]] = m.group(2)
            vb.quote(p, m.group(2)[:40])
    if sorted(gdef) != sorted(g26):
        err(f"grandes almacenes: group definitions {sorted(gdef)}")
    def_src = src(base, "Artículo 6", next(p for p in base.article("Artículo 6.") if p.startswith("Definición de los grupos")),
                  vb.quote("Definición de los grupos profesionales:", "Definición"))
    noct = rule(base, vb, "Artículo 21.", r"será del (20) por 100 del valor/hora", lambda m: int(m.group(1)) / 100, "20 por 100")
    rows = []
    names = {"Base": ("base", "Personal base"), "Profesional": ("profesional", "Profesionales"),
             "Coordinador": ("coordinador", "Profesionales de coordinación"), "Técnicos": ("tecnicos", "Técnicos")}
    for g, (a, h, page) in g26.items():
        key, name = names[g]
        rows.append({"key": key, "label": g, "name": name, "group": "", "annual": a, "page": page, "def": gdef[g],
                     "cells": {"anual": a, "hora": h}, "noct": round(h * noct["v"], 2),
                     "opts": [{"key": key, "label": f"{name} (grupo {g.lower()})", "a": a}]})
    stab = heading_src(t26, v26, "A tales efectos, se procede a aprobar las nuevas tablas", "Acta de 29-12-2025", "2026")
    stab["page"] = rows[0]["page"]
    data = {
        "slug": "grandes-almacenes", "name": "Grandes almacenes", "code": code(base),
        "title": "Convenio colectivo del sector de grandes almacenes 2023-2026",
        "docs": [doc_meta(base, "convenio"), doc_meta(t26, "tablas 2026"), doc_meta(rev, "revisión 2026"),
                 doc_meta(t25, "tablas 2025 (comprobación)")],
        "vigencia": {
            "desde": rule(base, vb, "Artículo 3.", r"a partir de (primero de enero de 2023)", lambda m: "2023-01-01", "primero de enero de 2023"),
            "hasta": rule(base, vb, "Artículo 3.", r"finalizando el (31 de diciembre de 2026)", lambda m: "2026-12-31", "31 de diciembre de 2026"),
        },
        "jornada": jor,
        "vacaciones": rule(base, vb, "Artículo 35.", r"disfrutarán de ([a-z ]+?) días naturales", lambda m: words_to_int(m.group(1)), "treinta y un días naturales"),
        "vac_unit": "naturales",
        "pagas": rule(base, vb, "Artículo 23.", r"distribuidas en (16) pagas", lambda m: int(m.group(1)), "16 pagas"),
        "hora_def": rule(base, vb, "Artículo 24.", r"(El salario hora se incluye el pago de las vacaciones)", lambda m: True, "vacaciones"),
        "factor": inc,
        "nocturnidad": noct,
        "nivel": rule(base, vb, "Artículo 20.", r"complemento del (3) % del salario base", lambda m: int(m.group(1)), "3 %"),
        "bolsa": rule(base, vb, "Artículo 36.", r"Su cuantía se fija en (450) euros", lambda m: int(m.group(1)), "450 euros"),
        "antiguedad": rule(base, vb, "Artículo 19.", r"(Se mantienen los importes de antigüedad de los cuatrienios ya perfeccionados)", lambda m: True, "cuatrienios"),
        "variable": rule(rev, vr, "", r"procede la aplicación de la garantía del (1)% anual", lambda m: int(m.group(1)), "1%", where="Acta de 4-05-2026, punto segundo"),
        "groups_src": def_src,
        "years": {"2026": {"src": stab, "rows": rows, "cols": [("anual", "Salario anual"), ("hora", "Salario hora")]}},
        "notes": [],
    }
    return data


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()).strip("-")


# ---------------------------------------------------------------- dependencia (residencias, ayuda a domicilio, teleasistencia)

def dependencia():
    d = Doc("BOE-A-2023-13742")
    v = Verifier(d)
    COLS = [("base", "Salario base mensual"), ("antig", "Trienio"), ("fest", "Domingo o festivo"), ("noct", "Hora nocturna"),
            ("disp", "Turno de disponibilidad"), ("hext", "Hora extra"), ("fesp", "Festivo especial")]
    HDR = ["Categoría profesional", "Sueldo base – Euros", "Antig. – Euros", "Fest/dom – Euros", "H. Noct – Euros",
           "Disponib. – Euros", "H. Extra – Euros", "Fest. Espec. – Euros"]
    tabs = {}  # year -> [(sector, [(label, cells, page)])] in document order
    for tb in d.tables:
        m = re.fullmatch(r"(?:20\d\d - )*(20\d\d)", tb["after"])
        rows, a, b = [], None, None
        for r in tb["rows"]:
            a, b = numeric_span(r)
            if a is None:
                continue
            page = v.row(r[0], r[a:b + 1])
            rows.append((r[0].rstrip("."), {k: num(c) for (k, _), c in zip(COLS, r[1:8])}, page))
        if not rows:
            continue
        if not m or tb["rows"][0] != HDR or b - a != 6:
            err(f"dependencia: unexpected table after {tb['after']!r}: {tb['rows'][0]}")
            continue
        tabs.setdefault(m.group(1), []).append((tb["caption"], rows))
    if sorted(tabs) != ["2021", "2022", "2023", "2024", "2025"] or [s for s, _ in tabs.get("2025", [])] != \
            ["Residencias personas mayores", "Ayuda a domicilio", "Teleasistencia"]:
        err(f"dependencia: tables {[(y, [s for s, _ in t]) for y, t in tabs.items()]}")
    # The tables of 2023, 2024 and 2025 each raise every amount of the year before by one factor; those yearly
    # increases must add up to the 9 % that the disposición final names as the increases agreed for 2023-2025.
    nine = rule(d, v, "Disposición final.", r"para los citados años \((9) ?%\)", lambda m: int(m.group(1)), "(9%)")
    steps = {}
    for y0, y1 in (("2022", "2023"), ("2023", "2024"), ("2024", "2025")):
        f = round(tabs[y1][0][1][0][1]["base"] / tabs[y0][0][1][0][1]["base"], 3)
        steps[y1] = f
        for (s0, r0), (s1, r1) in zip(tabs[y0], tabs[y1]):
            if s0 != s1 or len(r0) != len(r1):
                err(f"dependencia: {y0}/{y1} tables differ in shape ({s0}, {s1})")
            for (l0, c0, _), (l1, c1, _) in zip(r0, r1):
                if squash(l0) != squash(l1):
                    err(f"dependencia: {y0} {l0!r} vs {y1} {l1!r}")
                for k in c0:
                    factor_check(f"dependencia {s1} {l1} {k} {y1}", c0[k], c1[k], f)
    if abs(sum(f - 1 for f in steps.values()) * 100 - nine["v"]) > 0.001:
        err(f"dependencia: yearly increases {steps} do not add up to {nine['v']} %")
    # 2026: the guarantee of the disposición final applies only if the IPC of 2023 + 2024 + 2025 adds up to more
    # than 9 %. The three December IPC figures, as BOE acts of other convenios state them:
    ipc = []
    for bid, rx, shown in (("BOE-A-2024-3008", r"\+ (3,1) de diciembre de 2023", "3,1 de diciembre de 2023"),
                           ("BOE-A-2025-6079", r"a fecha 31 de diciembre de 2024 es del (2,8) %", "2,8 %"),
                           ("BOE-A-2026-3870", r"a fecha 31 de diciembre de 2025 es del (2,9) %", "2,9 %")):
        x = Doc(bid)
        yr = 2023 + len(ipc)
        r_ = rule(x, Verifier(x), "", rx, lambda m: float(m.group(1).replace(",", ".")), shown, where=f"IPC de diciembre de {yr}")
        r_["year"] = yr
        r_["doc"] = doc_meta(x, f"IPC de diciembre de {yr}, citado en un acta de la industria química")
        ipc.append(r_)
    garantia = rule(d, v, "Disposición final.", r"(exclusivamente desde el primero de enero de 2026)", lambda m: True, "2026")
    desde27 = rule(d, v, "Disposición final.", r"únicamente operará a partir del (ejercicio 2027)", lambda m: 2027, "ejercicio 2027")

    rows = []
    for sector, rs in tabs["2025"]:
        for label, cells, page in rs:
            key = slug(f"{sector.split()[0][:3]} {label}")
            a = round(cells["base"] * 14, 2)
            rows.append({"key": key, "label": label, "group": sector, "annual": a, "cells": cells, "page": page,
                         "opts": [{"key": key, "label": label, "a": a, "m": cells["base"], "x": cells["base"], "n": 2}]})
    if len({r["key"] for r in rows}) != len(rows):
        err("dependencia: duplicate keys")
    s25 = heading_src(d, v, "Se anexan al presente convenio las tablas salariales", "Artículo 43 y anexo I (tabla 2025)", "tablas")
    s25["page"] = rows[0]["page"]
    data = {
        "slug": "dependencia", "name": "Atención a la dependencia", "code": code(d),
        "title": "VIII Convenio colectivo marco estatal de servicios de atención a las personas dependientes y desarrollo de la promoción de la autonomía personal",
        "docs": [doc_meta(d, "convenio y tablas")] + [x.pop("doc") for x in ipc],
        "vigencia": {
            "desde": rule(d, v, "Artículo 4.", r"entrará en vigor el (1 de enero de 2019)", lambda m: "2019-01-01", "1 de enero de 2019"),
            "hasta": rule(d, v, "Artículo 4.", r"hasta el (31 de diciembre de 2025)", lambda m: "2025-12-31", "31 de diciembre de 2025"),
        },
        "jornada": rule(d, v, "Artículo 39.", r"^Resto de ámbitos: (1\.784) horas", lambda m: int(m.group(1).replace(".", "")), "1.784 horas"),
        "jornada_sad": rule(d, v, "Artículo 39.", r"^Ayuda a Domicilio: (1\.747) horas", lambda m: int(m.group(1).replace(".", "")), "1.747 horas"),
        "vacaciones": rule(d, v, "Artículo 41.", r"su duración será de (treinta) días naturales", lambda m: words_to_int(m.group(1)), "treinta días naturales"),
        "vac_unit": "naturales",
        "pagas": rule(d, v, "Artículo 42.", r"Se abonarán (dos) pagas extraordinarias", lambda m: 12 + words_to_int(m.group(1)), "dos pagas extraordinarias"),
        "antiguedad": rule(d, v, "Artículo 42.", r"por (cada tres años) de servicio", lambda m: 3, "cada tres años"),
        "nocturno": rule(d, v, "Artículo 42.", r"entre las (22 horas y las 7 horas)", lambda m: True, "22 horas y las 7 horas"),
        "smi": rule(d, v, "Artículo 42.", r"(percibirán, al menos, el SMI vigente)", lambda m: True, "SMI vigente"),
        "km": rule(d, v, "Artículo 42.", r"Abonando a (0,18) euros por km", lambda m: num(m.group(1)), "0,18 euros"),
        "festivos_especiales": rule(d, v, "Artículo 45.", r"(Navidad y Año Nuevo)", lambda m: True, "Navidad y Año Nuevo"),
        "increases": {"steps": steps, "nine": nine},
        "y2026": {"ipc": ipc, "garantia": garantia, "desde27": desde27, "ipc_sum": round(sum(x["v"] for x in ipc), 1)},
        "years": {"2025": {"src": s25, "rows": rows, "cols": COLS}},
        "notes": [],
    }
    return data


# ---------------------------------------------------------------- discapacidad (centros de atención especializada y centros especiales de empleo)

def discapacidad():
    d, acta = Doc("BOE-A-2025-7169"), Doc("BOE-A-2026-16076")
    v = Verifier(d)
    COLS = [("base", "Salario de entrada"), ("n1", "CD N1"), ("sbn1", "Base + N1"), ("n2", "CD N2"), ("ref", "Base + N1 + N2"),
            ("noct", "Hora nocturna")]
    p1 = rule(d, v, "Artículo 34.", r"será del (9´2) %", lambda m: float(m.group(1).replace("´", ".")) / 100, "9´2 %")
    p2 = rule(d, v, "Artículo 34.", r"N2 será del (7´2) %", lambda m: float(m.group(1).replace("´", ".")) / 100, "7´2 %")
    years = {}
    for tb in d.tables:
        m = re.fullmatch(r"Año (20\d\d)", tb["after"])
        if not m:
            err(f"discapacidad: table after {tb['after']!r}")
            continue
        if tb["rows"][0][2:4] != ["CD N1 (9,2 %)", "SB+N1"]:
            err(f"discapacidad: header {tb['rows'][0]}")
        rows, group, y = [], "", m.group(1)
        for r in tb["rows"]:
            a, b = numeric_span(r)
            if a is None:
                continue
            lab = [c for c in r[:a] if c]
            if len(lab) == 2:
                group = lab[0].rstrip(".")
            label = lab[-1].rstrip(".")
            page = v.row(label, r[a:b + 1])
            c = {k: num(x) for (k, _), x in zip(COLS, r[a:b + 1])}
            factor_check(f"discapacidad {y} {label} N1", c["base"], c["n1"], p1["v"], tol=0.006)
            factor_check(f"discapacidad {y} {label} N2", c["base"], c["n2"], p2["v"], tol=0.006)
            if abs(round(c["base"] + c["n1"], 2) - c["sbn1"]) > 0.011 or abs(round(c["sbn1"] + c["n2"], 2) - c["ref"]) > 0.011:
                err(f"discapacidad {y} {label}: SB+N1 {c['sbn1']} / SB+N1+N2 {c['ref']} are not the sum of {c['base']} + {c['n1']} + {c['n2']}")
            key = slug(label)
            rows.append({"key": key, "label": label, "group": group, "cells": c, "page": page, "annual": round(c["ref"] * 14, 2),
                         "opts": [{"key": f"{key}-{t}", "label": f"{label}: {name}", "a": round(c[k] * 14, 2), "m": c[k], "x": c[k], "n": 2}
                                  for t, k, name in (("e", "base", "salario de entrada"), ("n1", "sbn1", "con N1"), ("n2", "ref", "con N1 y N2"))]})
        years[y] = {"rows": rows, "cols": COLS, "src": src(d, f"Anexo II, año {y}", tb["after"], rows[0]["page"] if rows else None)}
    if sorted(years) != ["2025", "2026", "2027"] or any(len(Y["rows"]) != 6 for Y in years.values()):
        err(f"discapacidad: years {sorted(years)}")
    for Y in years.values():  # «Año 2026» is not unique in the text: point at the annex title instead
        Y["src"]["frag"] = frag(d, "Tablas salariales Centros de Atención Especializada y Centros Especiales de Empleo")
    data = {
        "slug": "discapacidad", "name": "Centros de atención a personas con discapacidad", "code": code(acta),
        "title": "XVI Convenio colectivo general de centros y servicios de atención a personas con discapacidad",
        "docs": [doc_meta(d, "convenio y tablas 2025-2027"), doc_meta(acta, "acta de 2026: complemento de Aragón y código del convenio")],
        "vigencia": {
            "desde": rule(d, v, "Artículo 6.", r"(será al día siguiente de su publicación)",
                          lambda m: (dt.date.fromisoformat(d.pub) + dt.timedelta(days=1)).isoformat(), "día siguiente"),
            "hasta": rule(d, v, "Artículo 6.", r"hasta el (31 de diciembre de 2027)", lambda m: "2027-12-31", "31 de diciembre de 2027"),
        },
        "ambito": rule(d, v, "Artículo 32.", r"(centros especiales de empleo y centros de atención especializada)", lambda m: True, "centros especiales de empleo"),
        "jornada": rule(d, v, "Artículo 92.", r"jornada laboral máxima anual de (1\.720) horas", lambda m: int(m.group(1).replace(".", "")), "1.720 horas"),
        "vacaciones": rule(d, v, "Artículo 51.", r"de (25) días laborables", lambda m: int(m.group(1)), "25 días laborables"),
        "vac_unit": "laborables",
        "pagas": rule(d, v, "Artículo 44.", r"Se establecen (dos) pagas extraordinarias", lambda m: 12 + words_to_int(m.group(1)), "dos pagas extraordinarias"),
        "n1": rule(d, v, "Artículo 34.", r"N1 se devengará una vez pasados (tres) años", lambda m: words_to_int(m.group(1)), "tres años"),
        "n2": rule(d, v, "Artículo 34.", r"N2 se devengará a los (tres) años siguientes", lambda m: words_to_int(m.group(1)), "tres años"),
        "pcts": {"n1": p1, "n2": p2},
        "smi": rule(d, v, "Disposición transitoria sexta.", r"(complemento personal y absorbible)", lambda m: True, "absorbible"),
        "solape": {k: rule(d, v, "Disposición transitoria cuarta.", rx, lambda m: True, shown) for k, rx, shown in (
            ("op", r"^a\) (Para el operario, el importe del complemento será de 15 euros tras alcanzar el N1 y de otros 30 euros tras alcanzar el N2)", "15 euros"),
            ("aux", r"^b\) (Para el auxiliar técnico, el importe será de 15 euros hasta alcanzar el N1 y de otros 15 euros adicionales tras alcanzar el N1)", "15 euros"),
            ("tec", r"^c\) (Para el técnico, el importe será de 40 euros hasta alcanzar el N1)", "40 euros"))},
        "years": {y: years[y] for y in ("2026", "2027") if y in years},
        "notes": [],
    }
    return data


# ---------------------------------------------------------------- banca

BANCA_REG = ["17,25", "17,00", "16,75", "16,50", "16,25", "16,00", "15,75"]
# One cell of the BOE table (XML and PDF agree) is 2 cents below 2025 + 2,75 %: 34.912,19 x 1,0275 = 35.872,28, the BOE
# says 35.872,26. The page publishes the BOE figure and says so under the table. Any other gap stops the run.
BANCA_ODD = {("17,25 pagas nivel 7", "2026"): (35872.28, 35872.26)}


def banca():
    d = Doc("BOE-A-2025-47")
    v = Verifier(d)
    inc = {y: rule(d, v, "Artículo 18.", rx, lambda m: 1 + float(m.group(1).replace(",", ".")) / 100, shown)
           for y, rx, shown in (("2024", r"en un (4,25) % para 2024", "4,25 %"), ("2025", r"; (4) % para 2025", "4 %"),
                                ("2026", r"y (2,75) % para 2026", "2,75 %"))}
    YRS = ["2024", "2025", "2026"]
    odd = []

    def steps(name, vals):
        """vals = {year: value}: 2025 = 2024 + the 2025 rise, 2026 = 2025 + the 2026 rise (art. 18.2)."""
        for a, b in (("2024", "2025"), ("2025", "2026")):
            if (name, b) in BANCA_ODD:
                want, boe = BANCA_ODD[(name, b)]
                if vals[b] != boe or round(vals[a] * inc[b]["v"], 2) != want:
                    err(f"banca {name} {b}: the known BOE rounding gap changed ({vals[a]} -> {vals[b]})")
                odd.append({"name": name, "year": b, "boe": boe, "calc": want})
                continue
            factor_check(f"banca {name} {b}", vals[a], vals[b], inc[b]["v"])

    T = d.tables
    # NAP (art. 11): its cells end with a full stop, so they are matched as PDF lines
    if T[0]["rows"][0] != ["NAP", "Durante 2024", "Durante 2025", "Durante 2026"]:
        err(f"banca: NAP header {T[0]['rows'][0]}")
    nap = []
    for r in T[0]["rows"][1:]:
        page = v.lines(r[0], r[1:4])
        vals = {y: num(x.rstrip(".")) for y, x in zip(YRS, r[1:4])}
        steps(f"NAP {r[0]}", vals)
        nap.append((r[0].rstrip("."), vals, page))
    # salario base de nivel (art. 18.2): one table per number of pagas
    reg = {}
    for tb in T[1:8]:
        m = re.search(r"con (\d\d,\d\d) (?:o más )?pagas devengadas", tb["after"])
        if not m or tb["rows"][0] != ["Nivel", "2024", "2025", "2026"]:
            err(f"banca: table {tb['n']} after {tb['after'][:60]!r}")
            continue
        lv = {}
        for r in tb["rows"][1:]:
            page = v.row(r[0], r[1:4])
            vals = {y: num(x) for y, x in zip(YRS, r[1:4])}
            steps(f"{m.group(1)} pagas nivel {r[0]}", vals)
            lv[int(r[0])] = (vals["2026"], page)
        reg[m.group(1)] = lv
    if list(reg) != BANCA_REG or any(sorted(x) != list(range(1, 12)) for x in reg.values()):
        err(f"banca: regimes {list(reg)}")
    for k in range(len(BANCA_REG) - 1):  # fewer pagas, lower salary, at every level
        for n in range(1, 12):
            if not reg[BANCA_REG[k]][n][0] > reg[BANCA_REG[k + 1]][n][0]:
                err(f"banca: nivel {n}, {BANCA_REG[k]} pagas is not above {BANCA_REG[k + 1]}")

    def one(tb, label, start, name, unit, where, check=True):
        r = next((r for r in tb["rows"] if r[0] == label), None)
        if r is None:
            err(f"banca: no row {label!r} in table {tb['n']}")
            return None
        page = v.lines(r[0], r[1:4])
        vals = {y: num(x) for y, x in zip(YRS, r[1:4])}
        if check:
            steps(name, vals)
        s = heading_src(d, v, start, where, "")
        s["page"] = page
        return {"name": name, "unit": unit, "v": vals["2026"], "src": s}

    trienio = one(T[8], "Por cada trienio", "3. Las cuantías de los aumentos por antigüedad", "Trienio de antigüedad en la empresa",
                  "€ al año por trienio (valor de tabla)", "Artículo 21.3", check=False)
    tec = []
    for r in T[9]["rows"][1:]:
        page = v.lines(r[0], r[1:4]) if " y " in r[0] else v.row(r[0], r[1:4])
        tec.append({"name": f"Trienio en el nivel {r[0]}", "unit": "€ al año por trienio (valor de tabla)", "v": num(r[3]), "page": page})
    if [t["name"][20:] for t in tec] != ["1", "2", "3 y 4", "5", "6 y 7", "8"]:
        err(f"banca: técnicos table {[t['name'] for t in tec]}")
    stec = heading_src(d, v, "1. Además de los trienios por antigüedad en la Empresa", "Artículo 22.1", "1 y el 8")
    for t in tec:
        t["src"] = dict(stec, page=t.pop("page"))
    sups = [trienio, *tec,
            one(T[12], "Plus transitorio.", "5. Plus transitorio.", "Plus transitorio (niveles 7 y 8 con poderes al frente de la operativa de una sucursal)",
                "€ al año, en 12 pagos", "Artículo 24.5"),
            one(T[13], "Plus de polivalencia funcional.", "6. Plus de polivalencia funcional.", "Plus de polivalencia funcional (niveles 9 a 11)",
                "€ al año, en 12 pagos", "Artículo 24.6"),
            one(T[14], "Teletrabajo.", "A partir de 2025 y durante la vigencia del convenio, la citada cantidad de 60,51",
                "Gastos de teletrabajo (máximo, según el % de jornada en remoto)", "€ al mes", "Artículo 27.5"),
            one(T[15], "Compensación días de Canarias.", "3. El personal de nuevo ingreso, el que se traslade a las Islas Canarias",
                "Compensación «vacaciones Canarias»", "€ al año (nómina de abril)", "Artículo 30.3", check=False)]
    # dietas (art. 39.4): the labels are rows of their own in the XML
    dt_ = T[16]["rows"]
    sd = heading_src(d, v, "4. Desde la entrada en vigor de este convenio, la cuantía diaria de las dietas", "Artículo 39.4", "")
    for lab, name in (("Pernoctando fuera del domicilio propio", "Dieta pernoctando fuera de casa"),
                      ("Cuando se pernocte en el domicilio propio", "Dieta durmiendo en casa")):
        k = dt_.index([lab])
        vals = {y: num(x) for y, x in zip(YRS, dt_[k + 1])}
        steps(name, vals)
        sups.append({"name": name, "unit": "€ por día de comisión de servicio", "v": vals["2026"],
                     "src": dict(sd, page=v.row(lab, dt_[k + 1]))})
    if None in sups:
        err("banca: a supplement is missing")

    rows = [{"key": f"nap{k + 1}", "label": f"Nivel de acceso, {lab.lower()}", "group": "Nivel de acceso", "annual": vals["2026"],
             "page": page, "cells": {"nap": vals["2026"]}, "opts": [{"key": f"nap{k + 1}", "label": f"Nivel de acceso, {lab.lower()}", "a": vals["2026"]}]}
            for k, (lab, vals, page) in enumerate(nap)]
    for n in range(1, 12):
        rows.append({"key": f"n{n}", "label": f"Nivel {n}", "group": "Niveles", "annual": reg["17,25"][n][0], "page": reg["17,25"][n][1],
                     "cells": {r: reg[r][n][0] for r in BANCA_REG}, "pages": {r: reg[r][n][1] for r in BANCA_REG},
                     "opts": [{"key": f"n{n}-{r.replace(',', '')}", "label": f"Nivel {n}", "reg": r, "a": reg[r][n][0]} for r in BANCA_REG]})
    s18 = heading_src(d, v, "Este salario será el que figura, para los años que se indican, en las siguientes tablas", "Artículo 18.2", "")
    s18["page"] = rows[2]["page"]
    s11 = heading_src(d, v, "f) Salario. El conjunto de las percepciones de convenio en cómputo anual", "Artículo 11.f", "catorceavas")
    s11["page"] = rows[0]["page"]
    data = {
        "slug": "banca", "name": "Banca", "code": code(d),
        "title": "XXV Convenio colectivo del sector de la banca",
        "docs": [doc_meta(d, "convenio y tablas 2024-2026")],
        "vigencia": {
            "desde": rule(d, v, "Artículo 4.", r"desde el (1 de enero de 2024)", lambda m: "2024-01-01", "1 de enero de 2024"),
            "hasta": rule(d, v, "Artículo 4.", r"hasta el (31 de diciembre de 2026)", lambda m: "2026-12-31", "31 de diciembre de 2026"),
        },
        "jornada": rule(d, v, "Artículo 26.", r"en cómputo anual, será de (1\.700) horas", lambda m: int(m.group(1).replace(".", "")), "1.700 horas"),
        "vacaciones": rule(d, v, "Artículo 30.", r"vacaciones retribuidas de (veinticuatro) días", lambda m: words_to_int(m.group(1)), "veinticuatro días"),
        "vac_unit": "hábiles (sin contar sábados, domingos ni festivos)",
        "pagas": rule(d, v, "Artículo 18.", r"se hará efectivo en (catorceavas) partes", lambda m: 14, "catorceavas partes"),
        "sbn_def": rule(d, v, "Disposición adicional primera", r"(Sueldo base de los cuartos de paga por Participación en beneficios)",
                        lambda m: True, "cuartos de paga"),
        "nuevas": rule(d, v, "Artículo 18.", r"(así como en las de nueva creación)", lambda m: True, "nueva creación"),
        "factor": inc,
        "ipc": rule(d, v, "Artículo 18.", r"con efectos económicos desde el 1 de enero de 2027 en el porcentaje equivalente a dicha diferencia con el tope del (2) %",
                    lambda m: int(m.group(1)), "tope del 2 %"),
        "trienio_calc": rule(d, v, "Artículo 21.", r"(multiplicar el importe de la doceava parte del valor del trienio por el número total de pagas)",
                             lambda m: True, "doceava parte"),
        "bai": rule(d, v, "Artículo 24.", r"una cantidad equivalente al (0,25) %", lambda m: 0.25, "0,25 %"),
        "rae": rule(d, v, "Artículo 23.", r"(los cuartos de paga que correspondan según la siguiente tabla)", lambda m: True, "cuartos de paga"),
        "nap_src": s11,
        "years": {"2026": {"src": s18, "rows": rows, "cols": [(r, f"{r} pagas") for r in BANCA_REG]}},
        "supplements": sups,
        "odd": odd,
        "notes": [],
    }
    return data


# ---------------------------------------------------------------- cajas y entidades financieras de ahorro

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII"]


def cajas():
    d = Doc("BOE-A-2024-11521")
    v = Verifier(d)
    inc = {y: rule(d, v, "Artículo 42.", rx, lambda m: 1 + int(m.group(1)) / 100, f"{p} %")
           for y, rx, p in (("2024", r"se incrementa en el (5) % con efectos a partir de 1 de enero de 2024", 5),
                            ("2025", r"se incrementa en el (3) % con efectos a partir de 1 de enero de 2025", 3),
                            ("2026", r"se incrementa en el (3) % con efectos a partir de 1 de enero de 2026", 3))}
    T = d.tables
    # plus convenio, variable part by level (art. 44.1.b): Grupo 1 and Grupo 2, 2024-2026
    plus = {}
    for tb, g in ((T[0], "1"), (T[1], "2")):
        if tb["after"] != f"Grupo {g}" or "Año 2026" not in tb["rows"][0][3]:
            err(f"cajas: plus convenio table {tb['n']}")
        for r in tb["rows"][1:]:
            page = v.row(r[0], r[1:4])
            vals = [num(x) for x in r[1:4]]
            for a, b, y in ((0, 1, "2025"), (1, 2, "2026")):
                factor_check(f"cajas plus convenio grupo {g} {r[0]} {y}", vals[a], vals[b], inc[y]["v"])
            plus[(g, r[0].rstrip("."))] = (vals[2], page)
    # salary scale (anexos 1-4, «12 pagas»): every year is the year before plus the rise of art. 42
    scale = {}
    for tb in T[8:12]:
        ps = [p for c, p, h in d.paras if h == tb["heading"]]
        m = re.fullmatch(r"Tabla salarial (?:año )?(20\d\d)", ps[1] if len(ps) > 1 else "")
        if not m or ps[2:3] != ["(12 pagas)"]:
            err(f"cajas: table {tb['n']} under {tb['heading']!r}: {ps[:3]}")
            continue
        g, out = None, {}
        for r in tb["rows"]:
            if r and r[0].startswith("Grupo "):
                g = r[0][6:]
                continue
            a, b = numeric_span(r)
            if a is None:
                continue
            key = ("limpieza", "") if r[0].lower().startswith("personal limpieza") else (g, r[0].rstrip("."))
            out[key] = (num(r[a]), v.row(r[0], r[a:b + 1]))
        scale[m.group(1)] = out
    if sorted(scale) != ["2023", "2024", "2025", "2026"]:
        err(f"cajas: scale years {sorted(scale)}")
    for y0, y in (("2023", "2024"), ("2024", "2025"), ("2025", "2026")):
        if list(scale[y0]) != list(scale[y]):
            err(f"cajas: rows of {y0} and {y} differ")
        for k, (val, _) in scale[y].items():
            factor_check(f"cajas {k} {y}", scale[y0][k][0], val, inc[y]["v"])
    want = [("1", f"Nivel {x}") for x in ROMAN] + [("2", f"Nivel {x}") for x in ROMAN[:5]] + [("limpieza", "")]
    if list(scale["2026"]) != want:
        err(f"cajas: 2026 rows {list(scale['2026'])}")

    # pagas: 12 mensualidades (anexos), 2 extra (art. 50), 2 de estímulo (art. 49.1), 1,5 fixed (art. 49.3)
    p50 = rule(d, v, "Artículo 50.", r"(una cantidad equivalente a un sueldo mensual)", lambda m: 2, "un sueldo mensual")
    p491 = rule(d, v, "Artículo 49.", r"percibirá (dos) mensualidades", lambda m: words_to_int(m.group(1)), "dos mensualidades")
    p493 = rule(d, v, "Artículo 49.", r"se abonará (una mensualidad y media) cualesquiera que sean los resultados", lambda m: 1.5,
                "una mensualidad y media")
    p492 = rule(d, v, "Artículo 49.", r"^– (Una mensualidad y media), si fueran iguales o superiores al 2 %", lambda m: 1.5, "Una mensualidad y media")
    n_extra = p50["v"] + p491["v"] + p493["v"]
    lineal = rule(d, v, "Artículo 44.", r"y (581,84) euros para el año 2026", lambda m: num(m.group(1)), "581,84")
    rows = []
    for (g, lab), (val, page) in scale["2026"].items():
        if g == "limpieza":
            rows.append({"key": "limpieza", "label": "Personal de limpieza (valor hora)", "group": "Personal de limpieza", "annual": val,
                         "adp": True, "page": page, "cells": {"base": val, "plus": plus[("2", "Personal limpieza (por horas)")][0]},
                         "pages": {"plus": plus[("2", "Personal limpieza (por horas)")][1]}, "opts": []})
            continue
        m = round(val / 12, 2)
        key = f"g{g}-{ROMAN.index(lab[6:]) + 1}"
        rows.append({"key": key, "label": lab, "group": f"Grupo {g}", "annual": round(m * (12 + n_extra), 2), "page": page,
                     "cells": {"base": val, "plus": plus[(g, lab[6:])][0]}, "pages": {"plus": plus[(g, lab[6:])][1]},
                     "opts": [{"key": key, "label": f"Grupo {g} · {lab}", "a": round(m * (12 + n_extra), 2), "m": m, "x": m, "n": n_extra}]})
    s_an = heading_src(d, v, "Tabla salarial 2026", "Anexo 4", "2026")
    s_an["page"] = rows[0]["page"]
    s_plus = heading_src(d, v, "b) Una cuantía variable por nivel retributivo para los años 2024, 2025 y 2026", "Artículo 44.1.b", "2026")
    s_plus["page"] = rows[0]["pages"]["plus"]

    def tline(tb, label, name, unit, where, start):
        r = next(r for r in T[tb]["rows"] if r[0] == label)
        s = heading_src(d, v, start, where, "")
        s["page"] = v.lines(r[0], r[1:2])
        return {"name": name, "unit": unit, "v": num(r[1]) if "," in r[1] else float(r[1].replace(".", "")), "src": s}

    def sent(label, rx, name, unit, shown):
        x = rule(d, v, label, rx, lambda m: num(m.group(1)), shown)
        if x["src"]["frag"] == "El personal del Grupo 2":  # those words also open a table cell earlier in the BOE page
            x["src"]["frag"] = "El personal del Grupo 2 que realice funciones de ventanilla"
        return {"name": name, "unit": unit, "v": x["v"], "src": x["src"]}

    sups = [{"name": "Plus convenio: parte igual para todos", "unit": "€ al año (primer trimestre)", "v": lineal["v"], "src": lineal["src"]},
            sent("Artículo 46.", r"cuya cuantía es de (415,13) euros/año", "Plus de ventanilla (grupo 2)", "€ al año", "415,13"),
            sent("Artículo 47.", r"es de (451,26) euros/año", "Plus de chóferes", "€ al año", "451,26"),
            tline(4, "Tipo 1. Saldo de ahorro medio anual inferior a 300.506,05 €.", "Quebranto de moneda, oficina tipo 1", "€ al año",
                  "Artículo 53", "Salvo en las Instituciones en que las diferencias de efectivo"),
            tline(4, "Tipo 2. Saldo de ahorro medio anual de 300.506,05 a 601.012,1 €.", "Quebranto de moneda, oficina tipo 2", "€ al año",
                  "Artículo 53", "Salvo en las Instituciones en que las diferencias de efectivo"),
            tline(4, "Tipo 3. Saldo de ahorro medio anual de más de 601.012,1 €.", "Quebranto de moneda, oficina tipo 3", "€ al año",
                  "Artículo 53", "Salvo en las Instituciones en que las diferencias de efectivo"),
            tline(5, "Dieta Completa.", "Dieta completa", "€ por día", "Artículo 54", "Dietas: Las cuantías durante toda la vigencia"),
            tline(5, "Media Dieta.", "Media dieta", "€ por día", "Artículo 54", "Dietas: Las cuantías durante toda la vigencia"),
            sent("Artículo 54.", r"queda establecida en (0,35) euros", "Kilometraje", "€ por km", "0,35"),
            sent("Artículo 56.", r"será de (925) euros/año", "Ayuda de guardería (por hijo o hija menor de tres años)", "€ al año", "925"),
            tline(6, "Régimen general.", "Ayuda de formación de hijos e hijas", "€ al año", "Artículo 57", "7. Los importes a abonar por estos conceptos"),
            tline(6, "Ayuda para personas con discapacidad.", "Ayuda de formación, hijos o hijas con discapacidad", "€ al año", "Artículo 57",
                  "7. Los importes a abonar por estos conceptos")]
    data = {
        "slug": "cajas-ahorros", "name": "Cajas y entidades financieras de ahorro", "code": code(d),
        "title": "Convenio colectivo para las cajas y entidades financieras de ahorro 2024-2026",
        "docs": [doc_meta(d, "convenio y tablas 2024-2026")],
        "vigencia": {
            "desde": rule(d, v, "Artículo 3.", r"(entrará en vigor el día siguiente a su publicación)",
                          lambda m: (dt.date.fromisoformat(d.pub) + dt.timedelta(days=1)).isoformat(), "día siguiente"),
            "hasta": rule(d, v, "Artículo 3.", r"finalizando su vigencia el (31 de diciembre de 2026)", lambda m: "2026-12-31", "31 de diciembre de 2026"),
        },
        "jornada": rule(d, v, "Artículo 32.", r"jornada anual de (1\.650) horas de trabajo efectivo, más (30) para formación",
                        lambda m: int(m.group(1).replace(".", "")) + int(m.group(2)), "1.650 horas"),
        "vacaciones": rule(d, v, "Artículo 36.", r"disfrutará de (25) días hábiles", lambda m: int(m.group(1)), "25 días hábiles"),
        "vac_unit": "hábiles (los sábados no cuentan)",
        "vac_canarias": rule(d, v, "Artículo 36.", r"tendrá (dos) días hábiles más", lambda m: words_to_int(m.group(1)), "dos días hábiles más"),
        "pagas": {"v": 12 + n_extra, "src": p491["src"], "parts": {"50": p50, "49.1": p491, "49.3": p493, "49.2": p492}},
        "factor": inc,
        "trienio": rule(d, v, "Artículo 43.", r"aplicando el coeficiente del (3) %", lambda m: int(m.group(1)), "3 %"),
        "trienio_max": rule(d, v, "Artículo 43.", r"suponer más del (45) %", lambda m: int(m.group(1)), "45 %"),
        "nocturnidad": rule(d, v, "Artículo 45.", r"cuantificado en el (10) %", lambda m: int(m.group(1)), "10 %"),
        "residencia": rule(d, v, "Artículo 48.", r"(al 100 % en las dos primeras y del cincuenta y treinta por ciento)", lambda m: True, "100 %"),
        "mejora": rule(d, v, "Artículo 44 bis.", r"(el Plus se incrementará en el mismo porcentaje que se establezca para el salario base)",
                       lambda m: True, "mismo porcentaje"),
        "ipc": rule(d, v, "Disposición adicional séptima.", r"(la tabla salarial de 2026 se actualizará)", lambda m: True, "2026"),
        "lineal": lineal,
        "plus_src": s_plus,
        "years": {"2026": {"src": s_an, "rows": rows, "cols": [("base", "Salario base anual (12 mensualidades)"), ("plus", "Plus convenio variable")]}},
        "supplements": sups,
        "notes": [],
    }
    return data


# ---------------------------------------------------------------- ocio educativo y animación sociocultural

def ocio():
    d = Doc("BOE-A-2026-5694")
    v = Verifier(d)
    T = d.tables
    HEAD = {"A": ["", "1/1/2024 a 31/12/2024", "Desde 1/1/2025 hasta publicación BOE (**)", "Desde publicación BOE a 30/9/2026", "1/10/2026 a 30/9/2027"],
            "B": ["", "1/1/2024 a 30/9/2025", "Desde 1/1/2025 hasta Publicación BOE (**)", "Desde publicación BOE a 30/9/2026", "1/10/2026 a 30/9/2027"],
            "C": ["", "A partir del 1/10/2027"]}

    def read(tb, t):
        """[(group, category, {col: value}, page)] in table order. A and B: 2024, 2025, publication-30/9/2026, 1/10/2026-30/9/2027."""
        if tb["caption"] != f"TABLAS {t}" or tb["rows"][0] != HEAD[t]:
            err(f"ocio: table {tb['n']} caption {tb['caption']!r} header {tb['rows'][0]}")
        out, g = [], ""
        for r in tb["rows"][2 if t != "C" else 2:]:
            a, b = numeric_span(r)
            if a is None:
                continue
            txt = [x for x in r[:len(r) - (6 if t != "C" else 1)]]
            if len(txt) == 2:
                g = txt[0].rstrip(".")
            cat = txt[-1].rstrip(".")
            page = v.row(cat, r[a:b + 1])
            cells = r[-6:] if t != "C" else r[-1:]
            vals = {"c": num(cells[0])} if t == "C" else {"pub": num(cells[4]), "oct": num(cells[5])}
            out.append((g, cat, vals, page))
        return out

    A, B, Cc = read(T[0], "A"), read(T[1], "B"), read(T[2], "C")
    # «Recepcionista / Telefonista» and «Recepcionista/Telefonista», «Experto» and «Experto/a»: the same category
    names = lambda X: [re.sub(r"/a\b", "", re.sub(r"\s*/\s*", "/", c)) for _, c, _, _ in X]  # noqa: E731
    if not (names(A) == names(B) == names(Cc)) or len(A) != 32:
        err(f"ocio: the three tables do not list the same 32 categories ({len(A)}, {len(B)}, {len(Cc)})")
    for (g, cat, a, _), (_, _, b, _), (_, _, c, _) in zip(A, B, Cc):
        factor_check(f"ocio B {cat} 1/10/2026", b["pub"], b["oct"], 1.015)  # table B: every row +1,5 % on 1/10/2026
        if not (a["oct"] >= a["pub"] >= b["pub"] and a["oct"] >= b["oct"] and c["c"] >= a["oct"]):
            err(f"ocio {cat}: A {a}, B {b}, C {c} are not in the expected order")
    rows = []
    for k, ((g, cat, a, pa), (_, _, b, pb)) in enumerate(zip(A, B), 1):
        key = f"c{k}"
        rows.append({"key": key, "label": cat, "group": g, "annual": b["oct"], "page": pb,
                     "cells": {"a1": a["pub"], "a2": a["oct"], "b1": b["pub"], "b2": b["oct"]}, "pages": {"a": pa, "b": pb},
                     "opts": [{"key": f"{key}-b", "label": cat, "tabla": "B", "a": b["oct"]},
                              {"key": f"{key}-a", "label": cat, "tabla": "A", "a": a["oct"]}]})
    if len({r["key"] for r in rows}) != len(rows):
        err("ocio: duplicate category keys")
    s44 = heading_src(d, v, "La aplicación de las tablas salariales A. B o C", "Anexo 3", "artículo 44")
    s44["page"] = rows[0]["pages"]["a"]
    sA = dict(s44, where="Anexo 3, tablas A")
    sB = dict(s44, where="Anexo 3, tablas B", page=rows[0]["pages"]["b"])
    data = {
        "slug": "ocio-educativo", "name": "Ocio educativo y animación sociocultural", "code": code(d),
        "title": "IV Convenio colectivo marco estatal de ocio educativo y animación sociocultural",
        "docs": [doc_meta(d, "convenio y tablas 2024-2027")],
        "vigencia": {
            "desde": rule(d, v, "Artículo 3.", r"(entra en vigor desde la fecha de su publicación en el BOE)", lambda m: d.pub, "publicación"),
            "hasta": rule(d, v, "Artículo 3.", r"hasta el (31 de diciembre de 2027)", lambda m: "2027-12-31", "31 de diciembre de 2027"),
        },
        "jornada": rule(d, v, "Artículo 48.", r"será de (1742) horas de tiempo máximo de trabajo efectivo", lambda m: int(m.group(1)), "1742 horas"),
        "jornada_semana": rule(d, v, "Artículo 48.", r"jornadas semanales de (38 horas y 30 minutos)", lambda m: "38,5", "38 horas y 30 minutos"),
        "vacaciones": rule(d, v, "Artículo 52.", r"vacaciones retribuidas de (30) días naturales", lambda m: int(m.group(1)), "30 días naturales"),
        "vac_unit": "naturales",
        "pagas": rule(d, v, "Artículo 47.", r"el importe de (2) gratificaciones extraordinarias", lambda m: 12 + int(m.group(1)), "2 gratificaciones"),
        "pagas_fechas": rule(d, v, "Artículo 47.", r"(Deben hacerse efectivas antes del 1 de julio y del 23 de diciembre)", lambda m: True, "23 de diciembre"),
        "tabla_a": rule(d, v, "Artículo 44.", r"(cuyo inicio del expediente de contratación se haya iniciado con posterioridad a la publicación del convenio)",
                        lambda m: True, "contratación"),
        "tabla_b": rule(d, v, "Artículo 44.", r"(no incluidos en el párrafo anterior)", lambda m: True, "párrafo anterior"),
        "tabla_c": rule(d, v, "Artículo 44.", r"A partir del día (1 de octubre de 2027)", lambda m: "2027-10-01", "1 de octubre de 2027"),
        "transit": rule(d, v, "Artículo 43.", r"(queda integrado en el Salario Base)", lambda m: True, "integrado"),
        "festivo": rule(d, v, "Artículo 39.", r"equivalente al incremento del (40) % del salario base", lambda m: int(m.group(1)), "40 %"),
        "nocturnidad": rule(d, v, "Artículo 40.", r"con el incremento del (15) % del salario base", lambda m: int(m.group(1)), "15 %"),
        "responsabilidad": rule(d, v, "Artículo 41.", r"en cuantía del (10) % de su salario base", lambda m: int(m.group(1)), "10 %"),
        "pernocta": rule(d, v, "Artículo 42.", r"Su retribución será de (22) euros brutos por cada día", lambda m: int(m.group(1)), "22 euros"),
        "extra": rule(d, v, "Artículo 50.", r"compensación equivalente en ambos supuestos del (45) % de incremento", lambda m: int(m.group(1)), "45 %"),
        "srcA": sA, "srcB": sB,
        "years": {"2026": {"src": sB, "rows": rows, "cols": [("a1", "A"), ("a2", "A"), ("b1", "B"), ("b2", "B")]}},
        "notes": [],
    }
    # the footnote under tables A and B starts with the same words: point at the article's own wording
    data["transit"]["src"]["frag"] = "A partir de la publicación del presente IV convenio"
    return data


# discapacidad() is not enabled: in the BOE tables of BOE-A-2025-7169 (XML and PDF agree) three «SB+N1» or
# «SB+N1+N2» cells are not the sum of their parts: 2026 Técnico Superior nivel 1 (1.651,52, the parts give 1.651,72),
# 2026 Operario (1.181,96, the parts give 1.181,46) and 2027 Operario (1.125,01, the parts give 1.125,03). Enable it
# when a correction is published.
BUILDERS = [tic, seguridad, contact_center, quimica, grandes_almacenes, dependencia, banca, cajas, ocio]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = []
    for b in BUILDERS:
        print("·", b.__name__)
        out.append(b())
    if ERRORS:
        print(f"\n{len(ERRORS)} mismatches: nothing written")
        sys.exit(1)
    n = sum(len(y["rows"]) for c in out for y in c["years"].values())
    updated = dt.date.today().isoformat()
    if OUT.exists():  # same numbers and sources as last time: keep the date (it is the visible "Actualizado")
        old = json.loads(OUT.read_text("utf-8"))
        if old.get("convenios") == json.loads(json.dumps(out)):
            updated = old["updated"]
    payload = {"updated": updated, "convenios": out}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    print(f"ok · {len(out)} convenios · {n} published table rows · {CHECKED[0]} BOE table rows matched in the PDF · 0 mismatches · {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
