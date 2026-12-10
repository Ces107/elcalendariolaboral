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
                self.tables.append({"rows": rows, "heading": heading, "after": last, "n": len(self.tables)})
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
            if NUM.match(s):
                if not vals:
                    page = pi
                vals.append(s)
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
                return page
        err(f"{self.doc.id}: row {label!r} {values} not found in the PDF in this order")
        return None

    def quote(self, quote, value_txt):
        """The XML sentence must be in the PDF text (lines joined, hyphenation undone) and contain value_txt."""
        full = squash(quote)
        q = full[:160]
        for pi, t in enumerate(self.doc.pdf, 1):
            nxt = self.doc.pdf[pi] if pi < len(self.doc.pdf) else ""
            joined = squash(re.sub(r"-\n", "", t + "\n" + "\n".join(nxt.split("\n")[:12])))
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


BUILDERS = [tic, seguridad, contact_center]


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
    print(f"ok · {len(out)} convenios · {n} table rows checked against the PDF · {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
