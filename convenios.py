"""Convenios colectivos: /convenios/ (hub) and /convenios/<slug>/ (one per convenio), Spanish only.

Data: data/convenios.json, written by data/tools/convenios_boe.py from the BOE XML and checked against the BOE PDF.
Every number on the pages comes from that file and links to its place in the BOE: the HTML text of the document with a
text fragment (#:~:text=, Chrome/Edge/Safari jump to the sentence; other browsers open the document) and the PDF page
(#page=N). Derived numbers (monthly pay = annual / 14, part time) say how they are computed.

Integration (build.py, Spanish build, after pages.write_pages, like analisis.py and datos.py):

    pages_written += convenios.write(sys.modules[__name__], data, fix)      # [(path, lastmod, ["es"])]

Standalone preview (real head/footer, assets hashed like the last full build): python convenios.py
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
HUB = "convenios/"
B = None
OUT = None
E = None

# Plain titles and intros, one per convenio slug. Numbers inside the intros are filled from the data.
TXT = {
    "contact-center": {
        "short": "Contact center",
        "h1": "Convenio de contact center: tablas salariales {years}",
        "title": "Convenio de contact center {years}: tablas salariales y pluses",
        "desc": "Salario de cada nivel del convenio estatal de contact center en {years}, jornada, vacaciones y pluses, con enlace al BOE de cada cifra y calculadora.",
        "intro": "El convenio estatal de contact center (antes telemarketing) fija el sueldo mínimo de quien trabaja en atención "
                 "telefónica y centros de contacto: teleoperadores, gestores telefónicos, coordinadores, supervisores y personal "
                 "técnico y de oficina. Estas son las tablas de {years} que publicó el BOE, con la jornada, las vacaciones y los pluses.",
        "who": "teleoperador/a",
    },
    "seguridad-privada": {
        "short": "Seguridad privada",
        "h1": "Convenio de seguridad privada: tablas salariales {years}",
        "title": "Convenio de seguridad privada {years}: tablas salariales",
        "desc": "Salario de vigilantes y demás categorías del convenio estatal de seguridad privada en {years}: pluses, jornada y vacaciones, con enlace al BOE.",
        "intro": "El convenio estatal de empresas de seguridad cubre a vigilantes, escoltas, personal de transporte de fondos, "
                 "operadores de central, técnicos de sistemas y personal de oficina. El convenio actual va de 2026 a 2030 y trae "
                 "las tablas de cada año; aquí están las de {years}, con los pluses, la jornada y las vacaciones.",
        "who": "vigilante",
    },
    "consultoria-tic": {
        "short": "Consultoría y TIC",
        "h1": "Convenio de consultoría y TIC: tablas salariales {years}",
        "title": "Convenio de consultoría y TIC {years}: tablas salariales",
        "desc": "Salario por área, grupo y nivel del convenio estatal de consultoría, tecnologías de la información y estudios de mercado en {years}, con enlace al BOE.",
        "intro": "El convenio estatal de consultoría, tecnologías de la información y estudios de mercado se aplica a consultoras, "
                 "empresas de servicios informáticos y de programación, centros de atención a usuarios (CAU) y empresas de estudios "
                 "de mercado. El sueldo depende del área, el grupo y el nivel que figuren en tu contrato o tu nómina. Estas son las "
                 "tablas de {years}.",
        "who": "programador/a",
    },
}
TXT.update({
    "industria-quimica": {
        "short": "Industria química",
        "h1": "Convenio de la industria química: tablas salariales {years}",
        "title": "Convenio de la industria química {years}: tablas salariales",
        "desc": "Salario mínimo garantizado de cada grupo del convenio general de la industria química en {years}, turnos, pluses y dietas, con enlace al BOE.",
        "intro": "El convenio general de la industria química se aplica a las empresas químicas de toda España: química básica, "
                 "farmacia, pinturas, plásticos, cosmética, detergentes, gases y otras ramas. El sueldo depende del grupo "
                 "profesional (del 1 al 8) que figure en tu contrato o tu nómina. Estas son las tablas de {years} que publicó el BOE, "
                 "con la jornada, las vacaciones, los pluses y las dietas.",
        "who": "operario/a de planta",
    },
    "grandes-almacenes": {
        "short": "Grandes almacenes",
        "h1": "Convenio de grandes almacenes: tablas salariales {years}",
        "title": "Convenio de grandes almacenes {years}: tablas salariales",
        "desc": "Salario anual y por hora de cada grupo del convenio estatal de grandes almacenes en {years}, 16 pagas, jornada y vacaciones, con enlace al BOE.",
        "intro": "El convenio estatal de grandes almacenes se aplica a las grandes empresas de distribución que lo firman a través "
                 "de su patronal: grandes almacenes, hipermercados y cadenas de tiendas. El sueldo depende de uno de cuatro "
                 "grupos profesionales: base, profesionales, coordinación y técnicos. Estas son las tablas de {years} que publicó el BOE.",
        "who": "dependiente/a",
    },
    "dependencia": {
        "short": "Dependencia",
        "h1": "Convenio de dependencia: tablas salariales que se aplican en 2026",
        "title": "Convenio de dependencia 2026: tablas salariales",
        "desc": "Salario de gerocultores, auxiliares de ayuda a domicilio, teleoperadores y demás categorías del convenio estatal de dependencia, con enlace al BOE.",
        "intro": "El convenio marco estatal de atención a las personas dependientes se aplica a residencias de personas mayores, "
                 "centros de día y de noche, viviendas tuteladas, ayuda a domicilio y teleasistencia. Sus últimas tablas en el BOE "
                 "son las de 2025, y en 2026 se siguen aplicando sin subida: abajo está el porqué.",
        "who": "gerocultor/a",
    },
    "banca": {
        "short": "Banca",
        "h1": "Convenio de banca: tablas salariales {years}",
        "title": "Convenio de banca {years}: tablas salariales por nivel",
        "desc": "Salario base de nivel del convenio de banca en {years}, por nivel y por número de pagas, con nivel de acceso, trienios y pluses. Enlace al BOE.",
        "intro": "El convenio colectivo de banca se aplica en toda España a los bancos y a las cámaras de compensación bancaria, "
                 "salvo a la alta dirección. Hay un solo grupo profesional, «Técnico de banca», con un nivel de acceso y once "
                 "niveles de sueldo. Lo que cobras depende de tu nivel y del número de pagas que tenga tu banco. Estas son las "
                 "tablas de {years} del BOE, con la jornada, las vacaciones, la antigüedad y los pluses.",
        "who": "gestor/a comercial",
    },
    "cajas-ahorros": {
        "short": "Cajas de ahorros",
        "h1": "Convenio de cajas de ahorros: tablas salariales {years}",
        "title": "Convenio de cajas de ahorros {years}: tablas salariales",
        "desc": "Salario base de cada nivel del convenio de cajas y entidades financieras de ahorro en {years}, 17,5 pagas, plus convenio y ayudas. Enlace al BOE.",
        "intro": "El convenio de cajas y entidades financieras de ahorro se aplica a las cajas de ahorros que quedan y a los bancos a "
                 "los que una caja traspasó su negocio financiero. Hay dos grupos profesionales: el grupo 1, con trece niveles, y el "
                 "grupo 2, con cinco. Estas son las tablas de {years} del BOE, con las pagas, la jornada, las vacaciones y los pluses.",
        "who": "gestor/a de oficina",
    },
    "ocio-educativo": {
        "short": "Ocio educativo",
        "h1": "Convenio de ocio educativo: tablas salariales {years}",
        "title": "Convenio de ocio educativo {years}: tablas salariales",
        "desc": "Salario de monitores de tiempo libre, animadores y demás categorías del convenio de ocio educativo en {years}, tablas A y B, con enlace al BOE.",
        "intro": "El convenio marco estatal de ocio educativo y animación sociocultural se aplica a las empresas privadas de "
                 "extraescolares, comedor y patio escolar, campamentos, ludotecas, centros cívicos, bibliotecas, museos y albergues. "
                 "Tiene dos tablas de sueldos: la A, para los contratos públicos nuevos, y la B, para todo lo demás. Estas son las "
                 "de {years} del BOE, con la jornada, las vacaciones y los pluses.",
        "who": "monitor/a de tiempo libre",
    },
})
ORDER = ["consultoria-tic", "seguridad-privada", "contact-center", "industria-quimica", "grandes-almacenes", "dependencia", "banca",
         "cajas-ahorros", "ocio-educativo"]
GENERIC = {"industria-quimica", "grandes-almacenes", "dependencia", "banca", "cajas-ahorros", "ocio-educativo"}
HUB_NAMES = {"consultoria-tic": "TIC", "seguridad-privada": "seguridad", "contact-center": "contact center",
             "industria-quimica": "química", "grandes-almacenes": "grandes almacenes", "dependencia": "dependencia",
             "discapacidad": "discapacidad", "banca": "banca", "cajas-ahorros": "cajas de ahorros", "ocio-educativo": "ocio educativo"}


def load():
    return json.loads((ROOT / "data" / "convenios.json").read_text("utf-8"))


def eur(v, cents=True):
    s = f"{v:,.2f}" if cents else f"{v:,.0f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def dmy_num(iso):
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


MON = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def dlong(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} de {MON[int(m) - 1]} de {y}"


class Links:
    def __init__(self, conv):
        self.docs = {d["id"]: d for d in conv["docs"]}

    def frag_url(self, s):
        d = self.docs[s["doc"]]
        f = quote(s["frag"], safe="").replace("-", "%2D")
        return f'{d["html"]}#:~:text={f}'

    def pdf_url(self, s, page=None):
        p = page or s.get("page")
        return f'{self.docs[s["doc"]]["pdf"]}#page={p}' if p else self.docs[s["doc"]]["pdf"]

    def cite(self, s):
        """'Artículo 22 · pág. 13' as two links: the sentence in the HTML text, the page of the PDF."""
        out = f'<a href="{E(self.frag_url(s))}" rel="noopener">{E(s["where"])}</a>'
        if s.get("page"):
            out += f' · <a href="{E(self.pdf_url(s))}" rel="noopener">PDF pág. {s["page"]}</a>'
        return f'<span class="cv-src">{out} <span class="m">({E(s["doc"])})</span></span>'

    def num(self, v, s, page=None, cents=True, unit=" €"):
        txt = eur(v, cents)[:-2] + unit if unit != " €" else eur(v, cents)
        return f'<a class="cv-n" href="{E(self.pdf_url(s, page))}" rel="noopener">{txt}</a>'


def years_of(c):
    return sorted(c["years"])


def years_txt(c):
    ys = years_of(c)
    return " y ".join(ys)


def short_doc(d):
    return f'{d["id"]}, publicado el {dmy_num(d["pub"])}'


# ---------------------------------------------------------------- per convenio

def basics(c, L):
    rows = []
    v = c["vigencia"]
    rows.append(("Vigencia", f'Del {dlong(v["desde"]["v"])} al {dlong(v["hasta"]["v"])}',
                 L.cite(v["desde"]["src"]) + (" · " + L.cite(v["hasta"]["src"]) if v["hasta"]["src"]["where"] != v["desde"]["src"]["where"] else "")))
    j = c["jornada"]
    extra = ""
    if "jornada_semana" in c:
        extra = f' ({c["jornada_semana"]["v"]} horas a la semana)'
    if "jornada_mes" in c:
        extra = f' ({c["jornada_mes"]["v"]} horas al mes)'
    if "intensiva" in c:
        extra = ", con jornada intensiva en agosto"
    jt = JORNADA_TXT[c["slug"]](c) if c["slug"] in JORNADA_TXT else f'{j["v"]:,} horas al año'.replace(",", ".") + extra
    rows.append(("Jornada máxima", jt, L.cite(j["src"])))
    va = c["vacaciones"]
    vt = f'{va["v"]} días {c["vac_unit"]}'
    if "vac_lab" in c:
        vt += f' o {c["vac_lab"]["v"]} días laborables'
    if "vac22" in c:
        vt += f' ({c["vac22"]["v"]} si la empresa da dos o más meses de jornada intensiva o dos o más días libres además de los festivos)'
    rows.append(("Vacaciones", vt, L.cite(va["src"])))
    pa = c["pagas"]
    pv = pa["v"] if pa["v"] == int(pa["v"]) else fnum(pa["v"], 1)
    rows.append(("Pagas al año", f'{pv}. {c.get("pagas_note") or PAGAS_NOTE[c["slug"]]}', L.cite(pa["src"])))
    if c["slug"] == "consultoria-tic":
        rows.append(("Antigüedad", "Trienios: los cinco primeros, del 5 % del salario base cada uno; después tres del 10 % y uno último del 5 %.",
                     L.cite(c["antiguedad"]["src"])))
    if c["slug"] == "seguridad-privada":
        rows.append(("Antigüedad", "Quinquenios desde 1997 (los trienios anteriores a 1997 se mantienen congelados). El importe de cada "
                     "quinquenio depende de la categoría y está en la tabla de pluses de abajo.", L.cite(c["antiguedad"]["src"])))
        rows.append(("Trabajo nocturno", "El que se hace entre las 22:00 y las 6:00.", L.cite(c["jornada_nocturna"]["src"])))
    if c["slug"] == "contact-center":
        rows.append(("Festivos especiales", c["festivos_especiales"]["quote"].capitalize() + ".", L.cite(c["festivos_especiales"]["src"])))
    rows += BASICS_EXTRA.get(c["slug"], lambda c, L: [])(c, L)
    trs ="".join(f'<tr><th scope="row">{E(a)}</th><td>{b}<br>{s}</td></tr>' for a, b, s in rows)
    return f'<table class="tbl cv-basic"><tbody>{trs}</tbody></table>'


def monthly_note(c, L):
    p = c["pagas"]["src"]
    return f'Mensual = anual ÷ {c["pagas"]["v"]} pagas ({L.cite(p)}).'


def calc_data(c):
    """{year: {key: [annual, ordinary month, extra pay, n extras]}} and the option list."""
    out = {}
    if c["slug"] in GENERIC:
        n = c["pagas"]["v"]
        for y, Y in c["years"].items():
            out[y] = {o["key"]: [o["a"], o.get("m", round(o["a"] / n, 2)), o.get("x", round(o["a"] / n, 2)), o.get("n", n - 12)]
                      for r in Y["rows"] for o in r["opts"]}
        return out
    for y, Y in c["years"].items():
        d = {}
        for r in Y["rows"]:
            if c["slug"] == "seguridad-privada":
                d[r["key"]] = [r["annual"], r["cells"]["mes"], r["extra"], 3]
            else:
                m = round(r["annual"] / c["pagas"]["v"], 2)
                d[r["key"]] = [r["annual"], m, m, c["pagas"]["v"] - 12]
        out[y] = d
    return out


def calc_options(c):
    first = c["years"][years_of(c)[0]]["rows"]
    if c["slug"] in GENERIC and "options" in CALC[c["slug"]]:
        return CALC[c["slug"]]["options"](c, first)
    if c["slug"] in GENERIC:
        dflt, out, g = CALC[c["slug"]]["default"], "", None
        for r in first:
            if not r["opts"]:  # a row the calculator cannot use (an hourly rate)
                continue
            if r["group"] != g:
                out += ("</optgroup>" if g else "") + (f'<optgroup label="{E(r["group"])}">' if r["group"] else "")
                g = r["group"]
            out += "".join(f'<option value="{o["key"]}"{" selected" if o["key"] == dflt else ""}>{E(o["label"])}</option>' for o in r["opts"])
        return out + ("</optgroup>" if g else "")
    if c["slug"] == "contact-center":
        lv = {r["level"]: r["key"] for r in first}
        opts = sorted(c["categories"], key=lambda x: (x["level"], x["name"]))
        sel = next((o["name"] for o in opts if o["name"].startswith("Teleoperador")), None)
        return "".join(f'<option value="{lv[o["level"]]}"{" selected" if o["name"] == sel else ""}>{E(o["name"])} (nivel {o["level"]})</option>' for o in opts)
    if c["slug"] == "seguridad-privada":
        groups, out = [], ""
        for r in first:
            if not groups or groups[-1][0] != r["group"]:
                groups.append((r["group"], []))
            groups[-1][1].append(r)
        for g, rs in groups:
            out += f'<optgroup label="{E(g)}">' + "".join(
                f'<option value="{r["key"]}"{" selected" if r["label"] == "Vigilante de Seguridad" else ""}>{E(r["label"])}</option>' for r in rs) + "</optgroup>"
        return out
    out = ""
    for a, name in c["areas"].items():
        rs = [r for r in first if r.get("area") == int(a)]
        out += f'<optgroup label="Área {a}: {E(name[0].upper() + name[1:])}">' + "".join(
            f'<option value="{r["key"]}"{" selected" if r["key"] == "a3c1" else ""}>Área {a} · grupo {r["group"]} · nivel {r["level"]}</option>' for r in rs) + "</optgroup>"
    adp = [r for r in first if r.get("adp")]
    if adp:
        out += '<optgroup label="Categorías «ad personam»">' + "".join(f'<option value="{r["key"]}">{E(r["label"])}</option>' for r in adp) + "</optgroup>"
    return out


CALC_JS = """<script>(function(){var D=JSON.parse(document.getElementById('cv-d').textContent),f=document.getElementById('cv-f'),
o=document.getElementById('cv-o'),x=f.querySelector('.cv-x');function e(v){var s=v.toFixed(2).split('.');
return s[0].replace(/\\B(?=(\\d{3})+(?!\\d))/g,'.')+','+s[1]+' \\u20ac'}function q(k){return f.querySelector('['+k+']')}
function run(){var r=D[f.y.value][f.c.value],p=Math.min(100,Math.max(1,parseFloat(String(f.p.value).replace(',','.'))||100))/100;
if(!r){o.hidden=x.hidden=true;return}var a=r[0]*p,n=r[3];o.hidden=x.hidden=false;q('data-a').textContent=e(a);
q('data-m').textContent=e(r[1]*p);q('data-p').textContent=e(a/12);q('data-x').textContent=String(n).replace('.',',')+' paga'+(n>1?'s':'')+' extra de '+e(r[2]*p)}
f.addEventListener('input',run);f.addEventListener('change',run);f.addEventListener('submit',function(ev){ev.preventDefault();run()});run()})();</script>"""


def calculator(c, L):
    ys = years_of(c)
    ysel = (f'<div class="field"><label for="cv-y">Año</label><select id="cv-y" name="y">'
            + "".join(f'<option{" selected" if y == ys[0] else ""}>{y}</option>' for y in ys) + "</select></div>") if len(ys) > 1 else \
        f'<input type="hidden" name="y" value="{ys[0]}">'
    lab = {"contact-center": "Categoría", "seguridad-privada": "Categoría", "consultoria-tic": "Área, grupo y nivel"}.get(c["slug"]) \
        or CALC[c["slug"]]["label"]
    data = json.dumps(calc_data(c), separators=(",", ":"))
    extra_lbl = "Más" if c["slug"] == "seguridad-privada" else "Más"
    ord_lbl = "Cada mes (12 mensualidades)"
    form = (f'<form class="panel cv-calc" id="cv-f"><div class="pickers">'
            f'<div class="field"><label for="cv-c">{lab}</label><select id="cv-c" name="c">{calc_options(c)}</select></div>{ysel}'
            f'<div class="field"><label for="cv-p">Jornada (%)</label><input id="cv-p" name="p" type="number" min="1" max="100" step="1" value="100" inputmode="decimal"></div>'
            f'</div><ul class="stats cv-o" id="cv-o" hidden aria-live="polite">'
            f'<li><b data-a></b>Bruto al año</li><li><b data-m></b>{ord_lbl}</li><li><b data-p></b>Prorrateado en 12 meses</li></ul>'
            f'<p class="m cv-x" hidden>{extra_lbl}: <span data-x></span></p>'
            f'<noscript><p class="m">La calculadora necesita JavaScript; las cifras están en las tablas de abajo.</p></noscript></form>'
            f'<script type="application/json" id="cv-d">{data}</script>')
    if c["slug"] in GENERIC:
        how = CALC[c["slug"]]["how"](c)
    elif c["slug"] == "seguridad-privada":
        how = ("Usa el «total mensual» y el «total anual» de la tabla del BOE. Cada paga extra es el salario base más los pluses de "
               "peligrosidad y actividad, sin transporte ni vestuario. No suma la antigüedad, la nocturnidad, los fines de semana ni "
               "otros pluses que dependen de tu servicio.")
    elif c["slug"] == "contact-center":
        how = ("Usa el salario base anual de la tabla del BOE, que ya lleva las dos pagas extra, y lo reparte en 14 pagas. No suma los "
               "pluses de idioma, festivos, domingos, nocturnidad o transporte, que dependen de tus turnos.")
    else:
        how = ("Usa el total anual de la tabla del BOE (salario base más plus convenio) y lo reparte en 14 pagas. No suma la "
               "antigüedad ni los complementos que pague tu empresa por encima del convenio.")
    how += " Con jornada parcial, el salario es proporcional a las horas de tu contrato: pon el porcentaje (por ejemplo, 50 para media jornada)."
    return form + f'<p class="m">{how}</p>' + CALC_JS


def table_html(c, L, y):
    Y = c["years"][y]
    s = Y["src"]
    if c["slug"] in GENERIC:
        head, body, foot = TABLE[c["slug"]](c, L, y)
    elif c["slug"] == "contact-center":
        cats = {}
        for x in c["categories"]:
            cats.setdefault(x["level"], []).append(x["name"])
        head = "<tr><th>Nivel</th><th>Categorías</th><th>Salario base anual</th><th>Mensual (14 pagas)</th><th>Recargo festivo</th><th>Festivo especial</th><th>Domingo</th></tr>"
        body = ""
        for r in Y["rows"]:
            cl = r["cells"]
            body += (f'<tr><th scope="row">{r["level"]}</th><td class="m">{E(", ".join(cats.get(r["level"], [])))}</td>'
                     f'<td class="num"><b>{L.num(cl["base"], s, r["page"])}</b></td><td class="num">{eur(round(r["annual"] / 14, 2))}</td>'
                     f'<td class="num">{L.num(cl["fest"], s, r["page"])}</td><td class="num">{L.num(cl["fesp"], s, r["page"])}</td>'
                     f'<td class="num">{L.num(cl["dom"], s, r["page"])}</td></tr>')
        foot = (f'Fuente: {L.cite(s)}. Categorías de cada nivel: {L.cite(c["categories_src"])}. '
                f'{monthly_note(c, L)} {E(c["recargo_note"]["quote"])} {L.cite(c["recargo_note"]["src"])}')
    elif c["slug"] == "seguridad-privada":
        cols = Y["cols"]
        head = ("<tr><th>Categoría</th>" + "".join(f"<th>{E(n)}</th>" for _, n in cols) + "<th>Cada paga extra</th></tr>")
        body, g = "", None
        for r in Y["rows"]:
            if r["group"] != g:
                g = r["group"]
                body += f'<tr class="cv-g"><th colspan="{len(cols) + 2}" scope="rowgroup">{E(g)}</th></tr>'
            cl = r["cells"]
            tds = "".join(f'<td class="num">{L.num(cl[k], s, r["page"]) if cl[k] else "—"}</td>' if k != "anual" else
                          f'<td class="num"><b>{L.num(cl[k], s, r["page"])}</b></td>' for k, _ in cols)
            body += f'<tr><th scope="row">{E(r["label"])}</th>{tds}<td class="num">{eur(r["extra"])}</td></tr>'
        foot = (f'Fuente: {L.cite(s)}. El total mensual suma salario base y pluses de la fila; el total anual son 12 mensualidades '
                f'más 3 pagas extra. «Cada paga extra» = salario base + peligrosidad + actividad ({L.cite(c["pagas"]["src"])}).')
    else:
        head = "<tr><th>Grupo</th><th>Nivel</th><th>Salario base</th><th>Plus convenio</th><th>Total anual</th><th>Mensual (14 pagas)</th></tr>"
        body, a = "", None
        for r in Y["rows"]:
            cl = r["cells"]
            if r.get("adp"):
                first = f'<th scope="row" colspan="2">{E(r["label"])} <span class="m">(ad personam)</span></th>'
            else:
                if r["area"] != a:
                    a = r["area"]
                    nm = c["areas"][str(a)]
                    body += f'<tr class="cv-g"><th colspan="6" scope="rowgroup">Área {a}: {E(nm[0].upper() + nm[1:])}</th></tr>'
                first = f'<th scope="row">{r["group"]}</th><td>{r["level"]}</td>'
            body += (f'<tr>{first}<td class="num">{L.num(cl["base"], s, r["page"])}</td><td class="num">{L.num(cl["plus"], s, r["page"])}</td>'
                     f'<td class="num"><b>{L.num(cl["total"], s, r["page"])}</b></td><td class="num">{eur(round(r["annual"] / 14, 2))}</td></tr>')
        foot = (f'Fuente: {L.cite(s)}. Nombres de las áreas: {L.cite(c["areas_src"])}. {monthly_note(c, L)} '
                f'Las categorías «ad personam» solo valen para quien ya las tenía (disposición transitoria primera del convenio).')
    return (f'<div class="tscroll"><table class="tbl cv-t"><caption class="vh">Tabla salarial {y}</caption><thead>{head}</thead>'
            f'<tbody>{body}</tbody></table></div><p class="m cv-f">{foot}</p>')


def supp_table(c, L, sups, y, intro):
    trs = "".join(f'<tr><th scope="row">{E(s["name"])}</th><td class="num">{L.num(s["v"], s["src"])}</td><td class="m">{E(s["unit"])}</td>'
                  f'<td>{L.cite(s["src"])}</td></tr>' for s in sups)
    return (f'<p>{intro}</p><div class="tscroll"><table class="tbl"><thead><tr><th>Concepto</th>'
            f'<th>{y}</th><th>Unidad</th><th>Fuente</th></tr></thead><tbody>{trs}</tbody></table></div>')


def supplements_html(c, L):
    if c["slug"] in GENERIC:
        return SUPP[c["slug"]](c, L)
    if c["slug"] == "contact-center":
        y = years_of(c)[-1]
        trs = "".join(f'<tr><th scope="row">{E(s["name"])}</th><td class="num">{L.num(s["v"], s["src"])}</td><td class="m">{E(s["unit"])}</td>'
                      f'<td>{L.cite(s["src"])}</td></tr>' for s in c["supplements"])
        return (f'<p>Importes de {y}, de la misma acta que la tabla salarial.</p><div class="tscroll"><table class="tbl"><thead><tr><th>Plus</th>'
                f'<th>{y}</th><th>Unidad</th><th>Fuente</th></tr></thead><tbody>{trs}</tbody></table></div>')
    if c["slug"] == "seguridad-privada":
        ys = years_of(c)
        trs = "".join(f'<tr><th scope="row">{E(s["name"])}</th>' + "".join(f'<td class="num">{L.num(s[y], s["src"])}</td>' for y in ys)
                      + f'<td class="m">{E(s["unit"])}</td><td>{L.cite(s["src"])}</td></tr>' for s in c["supplements_by_year"])
        t1 = (f'<div class="tscroll"><table class="tbl"><thead><tr><th>Plus</th>' + "".join(f"<th>{y}</th>" for y in ys)
              + f'<th>Unidad</th><th>Fuente</th></tr></thead><tbody>{trs}</tbody></table></div>')
        ns, qs = c["nocturno"]["src"], c["quinquenio"]["src"]
        body, g = "", None
        for r in c["years"][ys[0]]["rows"]:
            r2 = next(x for x in c["years"][ys[-1]]["rows"] if x["key"] == r["key"])
            if r["group"] != g:
                g = r["group"]
                body += f'<tr class="cv-g"><th colspan="5" scope="rowgroup">{E(g)}</th></tr>'
            cell = lambda v, s_: f'<td class="num">{L.num(v, s_)}</td>' if v is not None else '<td class="num">—</td>'  # noqa: E731
            body += f'<tr><th scope="row">{E(r["label"])}</th>{cell(r["noct"], ns)}{cell(r2["noct"], ns)}{cell(r["quin"], qs)}{cell(r2["quin"], qs)}</tr>'
        t2 = (f'<h3 class="h3">Nocturnidad y quinquenios por categoría</h3><div class="tscroll"><table class="tbl cv-t"><thead><tr><th>Categoría</th>'
              f'<th>Nocturno {ys[0]} (€/hora)</th><th>Nocturno {ys[-1]} (€/hora)</th><th>Quinquenio {ys[0]}</th><th>Quinquenio {ys[-1]}</th></tr></thead>'
              f'<tbody>{body}</tbody></table></div><p class="m cv-f">Nocturnidad: {L.cite(ns)}. Quinquenios: {L.cite(qs)}. '
              f'«—»: el BOE no da importe para esa categoría.</p>')
        return t1 + t2
    return ("<p>El convenio no tiene pluses de nocturnidad ni de festivos en sus tablas: el salario es el salario base más el plus "
            "convenio. Las horas extra se compensan, salvo pacto, con descanso, y la antigüedad se cobra en trienios sobre el salario base.</p>"
            f'<p>{L.cite(c["antiguedad"]["src"])}</p>')


# ---------------------------------------------------------------- batch 2: one small renderer set per convenio

def fnum(v, dec=2):
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def lnum(L, v, s, page=None, dec=2, unit=" €"):
    """A BOE number with `dec` decimals, linked to its PDF page."""
    return f'<a class="cv-n" href="{E(L.pdf_url(s, page))}" rel="noopener">{fnum(v, dec)}{unit}</a>'


def factor_txt(f):
    return fnum((f - 1) * 100, 0) + " %"


def pct2(f):
    """1.0425 -> '4,25 %', 1.04 -> '4 %'."""
    return fnum((f - 1) * 100, 2).rstrip("0").rstrip(",") + " %"


PAGAS_NOTE = {
    "industria-quimica": "Doce mensualidades y dos pagas extra, la de verano (hasta el 15 de julio) y la de Navidad (hasta el 15 de "
                         "diciembre), salvo que la empresa tenga otro reparto pactado.",
    "dependencia": "Doce mensualidades y dos pagas extra (15 de junio y 15 de diciembre), cada una de un mes de salario base más "
                   "antigüedad. Solo se prorratean en contratos de menos de seis meses o si se pacta con la representación de la plantilla.",
    "grandes-almacenes": "El salario anual del convenio se reparte en 16 pagas: 12 mensualidades y cuatro pagas extra, que cada "
                         "empresa paga según su costumbre o pacto. También se pueden prorratear en las mensualidades si se acuerda.",
    "banca": "El salario base de nivel es anual y se cobra en 14 partes: 12 mensualidades y las pagas extra de junio y diciembre. "
             "Por acuerdo colectivo, la empresa puede prorratear las extra en las 12 mensualidades.",
    "cajas-ahorros": "Fijas: las 12 mensualidades de la tabla, las gratificaciones de julio y Navidad (una mensualidad cada una), dos "
                     "mensualidades de «estímulo a la producción» y una y media de participación en beneficios que se paga siempre. "
                     "Además, según los resultados de la caja, una o una y media más.",
    "ocio-educativo": "Doce mensualidades y dos pagas extra de una mensualidad de salario base cada una, que se cobran antes del 1 de "
                      "julio y del 23 de diciembre. Se pueden prorratear en las 12 mensualidades si las dos partes lo acuerdan.",
}

JORNADA_TXT = {
    "industria-quimica": lambda c: f'{fnum(c["jornada"]["v"], 0)} horas de trabajo efectivo al año desde el 1 de enero de 2026 (1.752 en 2024 y 2025)',
    "grandes-almacenes": lambda c: f'{fnum(c["jornada"]["v"], 0)} horas de trabajo efectivo al año',
    "dependencia": lambda c: (f'{fnum(c["jornada"]["v"], 0)} horas de trabajo efectivo al año desde 2024; en ayuda a domicilio, '
                              f'{fnum(c["jornada_sad"]["v"], 0)}'),
    "banca": lambda c: (f'{fnum(c["jornada"]["v"], 0)} horas al año, con los 15 minutos de descanso diario contados como trabajo. '
                        'El horario general es de 8:00 a 15:00 de lunes a viernes'),
    "cajas-ahorros": lambda c: (f'{fnum(c["jornada"]["v"], 0)} horas al año: {fnum(c["jornada"]["v"] - 30, 0)} de trabajo efectivo más '
                                '30 de formación, que también cuentan como trabajo. De mayo a septiembre, de 8:00 a 15:00 de lunes a viernes'),
}


def _basics_quimica(c, L):
    f = c["factor"]
    return [("Qué es el SMG", "El salario mínimo garantizado (SMG) es lo menos que puedes cobrar al año a jornada completa, sumando todo lo "
             "que la empresa paga en actividad normal. No cuentan para llegar a él la antigüedad, los pluses de turnicidad, nocturnidad y "
             "festivos, los complementos de puesto, las comisiones ni los incentivos variables.", L.cite(c["smg_def"]["src"])),
            ("Subida de 2026", f'{factor_txt(f["smg"]["v"])} sobre las tablas de SMG, el teletrabajo y las dietas; '
             f'{factor_txt(f["plus"]["v"])} sobre los pluses de nocturnidad, turnicidad y festivos. Si el IPC de 2026 supera el 3 %, '
             'el convenio prevé una revisión en 2027.', L.cite(f["smg"]["src"])),
            ("Antigüedad", "Congelada: se mantiene lo que ya se cobraba por trienios o quinquenios, sin nuevas subidas de su base.",
             L.cite(c["antiguedad"]["src"]))]


def _basics_ga(c, L):
    return [("Antigüedad", "Ya no se generan cuatrienios nuevos: se mantienen los importes de los ya cumplidos.", L.cite(c["antiguedad"]["src"])),
            ("Pago variable en 2026", f'{c["variable"]["v"]} % de las tablas de 2025, no consolidable: es la garantía mínima del convenio '
             'porque las ventas del sector en 2025 no dieron para más. Se paga en los dos meses siguientes al mes en que el BOE publicó '
             'el acta (junio de 2026), o cuando la empresa lo pague por costumbre, y como tarde el 31 de diciembre de 2026.', L.cite(c["variable"]["src"]))]


def _basics_dep(c, L):
    y = c["y2026"]
    ipc = " + ".join(f'{fnum(x["v"], 1)} ({L.cite(x["src"])})' for x in y["ipc"])
    return [("¿Y en 2026?", f'El convenio venció el {dlong(c["vigencia"]["hasta"]["v"])} y se sigue aplicando mientras se negocia otro. '
             f'Para 2026 solo habría subida si el IPC de diciembre de 2023, 2024 y 2025 sumara más del {c["increases"]["nine"]["v"]} % '
             f'({L.cite(y["garantia"]["src"])}). Sumó {fnum(y["ipc_sum"], 1)} %: {ipc}. Así que no hay subida y siguen las tablas de 2025. '
             f'La subida anual por IPC de la prórroga empieza a contar en {y["desde27"]["v"]} ({L.cite(y["desde27"]["src"])}).', ""),
            ("Antigüedad", "Un trienio por cada tres años en la empresa; su importe mensual está en la tabla y es el mismo para todas las categorías.",
             L.cite(c["antiguedad"]["src"])),
            ("Nocturnidad", "Las horas entre las 22:00 y las 7:00 se pagan aparte, con el importe por hora de la tabla.", L.cite(c["nocturno"]["src"])),
            ("Salario mínimo", "Nadie puede cobrar menos que el salario mínimo interprofesional (SMI) en cómputo anual. Varias categorías "
             "quedan por debajo con la tabla de 2025: en ese caso la empresa completa la diferencia hasta el SMI.", L.cite(c["smi"]["src"]))]


def _basics_banca(c, L):
    f = c["factor"]
    sup = {s["name"]: s for s in c["supplements"]}
    tri = sup["Trienio de antigüedad en la empresa"]
    return [("Qué tabla se aplica", "Hay siete tablas, según las pagas que tenía tu banco (de 15,75 a 17,25). Esas pagas de más ya están "
             "sumadas en el salario base de nivel, que siempre se cobra en 14 partes. Los bancos nuevos y los que se adhieren al convenio "
             f'aplican la de 17,25.', L.cite(c["nuevas"]["src"]) + " · " + L.cite(c["sbn_def"]["src"])),
            ("Subidas", f'{pct2(f["2024"]["v"])} en 2024, {pct2(f["2025"]["v"])} en 2025 y {pct2(f["2026"]["v"])} en 2026. Si el IPC de 2024 a 2026 sube más que las tablas, la de 2026 se '
             f'actualiza desde el 1 de enero de 2027 con la diferencia, hasta un {c["ipc"]["v"]} % como mucho.', L.cite(c["ipc"]["src"])),
            ("Antigüedad", f'Un trienio por cada tres años en la empresa: {eur(tri["v"])} en 2026. Al año se cobra la doceava parte de '
             'ese importe por cada paga de tu banco (hasta 17,25), repartido en 14 partes. Los niveles 1 a 8 suman trienios propios por '
             'cada tres años en el mismo nivel (los niveles 1 a 6, solo con poderes): están en la tabla de pluses.',
             L.cite(c["trienio_calc"]["src"])),
            ("Pagos variables", "En abril, cuartos de paga de participación en beneficios si el resultado del banco en España crece más "
             f'del 5 %. Y si el banco gana dinero o reparte dividendos, un {fnum(c["bai"]["v"], 2)} % del salario base de nivel y los '
             'pluses, en el primer semestre del año siguiente. Ninguno de los dos se consolida.',
             L.cite(c["rae"]["src"]) + " · " + L.cite(c["bai"]["src"]))]


def _basics_cajas(c, L):
    f, p = c["factor"], c["pagas"]["parts"]
    return [("Cómo se cobra", "La tabla da el sueldo de 12 mensualidades. Las gratificaciones de julio y Navidad son una "
             "mensualidad cada una; el estímulo a la producción, dos (en el cuarto trimestre); la participación en beneficios, una y "
             "media siempre y otra más (una o una y media) según los resultados.",
             " · ".join(L.cite(p[k]["src"]) for k in ("50", "49.1", "49.3", "49.2"))),
            ("Subidas", f'{pct2(f["2024"]["v"])} en 2024, {pct2(f["2025"]["v"])} en 2025 y {pct2(f["2026"]["v"])} en 2026. Si el IPC de '
             '2024 a 2026 sube más que las tablas, la de 2026 se actualiza desde el 1 de enero de 2027.', L.cite(c["ipc"]["src"])),
            ("Vacaciones en Canarias", f'{c["vac_canarias"]["v"]} días hábiles más.', L.cite(c["vac_canarias"]["src"])),
            ("Antigüedad", f'Trienios del {c["trienio"]["v"]} % del sueldo de tu nivel en el grupo 1 (niveles I a VIII), en el grupo 2 '
             f'(niveles I y II) y en limpieza. Todos juntos no pueden pasar del {c["trienio_max"]["v"]} %.',
             L.cite(c["trienio"]["src"]) + " · " + L.cite(c["trienio_max"]["src"])),
            ("Plus convenio", f'Se cobra una vez al año, en el primer trimestre: {eur(c["lineal"]["v"])} iguales para todos en 2026 más la '
             'parte de tu nivel (columna de la tabla). Hay además un «plus mejora convenio» por nivel, con tabla de 2024 en el BOE que '
             'sube cada año lo mismo que el salario base.', L.cite(c["lineal"]["src"]) + " · " + L.cite(c["mejora"]["src"]))]


def _basics_ocio(c, L):
    return [("Qué tabla se aplica", "La A, si trabajas en un servicio público (contrato, subvención, concierto…) cuyo expediente de "
             "contratación empezó después de publicarse el convenio, desde que arranca ese contrato. La B, en todo lo demás, también "
             f'en las prórrogas de contratos anteriores que no revisan el precio. Desde el {dlong(c["tabla_c"]["v"])}, la C para todos.',
             " · ".join(L.cite(c[k]["src"]) for k in ("tabla_a", "tabla_b", "tabla_c"))),
            ("Antes de marzo de 2026", "Hasta que el BOE publicó el convenio se pagaban los sueldos de 2025. Desde entonces, el "
             "complemento de dedicación que cobraban algunas categorías queda dentro del salario base.", L.cite(c["transit"]["src"])),
            ("Salario mínimo", "Algunos importes de las tablas son bajos: si el de tu categoría queda por debajo del salario mínimo "
             "interprofesional, la empresa tiene que pagarte al menos el SMI.", "")]


BASICS_EXTRA = {"industria-quimica": _basics_quimica, "grandes-almacenes": _basics_ga, "dependencia": _basics_dep,
                "banca": _basics_banca, "cajas-ahorros": _basics_cajas, "ocio-educativo": _basics_ocio}

CALC = {
    "dependencia": {
        "label": "Categoría", "default": "res-gerocultor",
        "how": lambda c: ("Usa el salario base mensual de tu categoría y le suma las dos pagas extra (14 pagas). No suma la antigüedad, "
                          "los domingos y festivos, la nocturnidad ni otros pluses. Si el total del año queda por debajo del salario "
                          "mínimo interprofesional, la empresa tiene que completarlo hasta el SMI."),
    },
    "industria-quimica": {
        "label": "Grupo profesional", "default": "g4",
        "how": lambda c: ("Usa el salario mínimo garantizado (SMG) anual de tu grupo y lo reparte en 14 pagas, como dice el "
                          "artículo 30 (tu empresa puede tener otro reparto pactado). Es un mínimo: la antigüedad, los turnos, la "
                          "nocturnidad, los festivos y los complementos de puesto se cobran aparte."),
    },
    "banca": {
        "label": "Nivel y pagas de tu banco", "default": "n10-1725",
        "options": lambda c, rows: (
            '<optgroup label="Nivel de acceso (todas las empresas)">'
            + "".join(f'<option value="{o["key"]}">{E(o["label"])}</option>' for r in rows if r["group"] == "Nivel de acceso" for o in r["opts"])
            + "</optgroup>"
            + "".join(f'<optgroup label="Banco con {reg} pagas">'
                      + "".join(f'<option value="{o["key"]}"{" selected" if o["key"] == "n10-1725" else ""}>{E(o["label"])} · {reg} pagas</option>'
                                for r in rows if r["group"] == "Niveles" for o in r["opts"] if o["reg"] == reg)
                      + "</optgroup>" for reg in [x for x, _ in c["years"]["2026"]["cols"]])),
        "how": lambda c: ("Usa el salario base de nivel anual de tu tabla y lo reparte en 14 pagas. No suma la antigüedad, el plus de "
                          "polivalencia de los niveles 9 a 11, el plus transitorio ni los pagos variables por beneficios."),
    },
    "ocio-educativo": {
        "label": "Categoría y tabla",
        "options": lambda c, rows: "".join(
            f'<optgroup label="{lab}">'
            + "".join(f'<option value="{o["key"]}"{" selected" if o["key"] == _ocio_default(rows) else ""}>{E(o["label"])}</option>'
                      for r in rows for o in r["opts"] if o["tabla"] == t)
            + "</optgroup>" for t, lab in (("B", "Tabla B (la general)"), ("A", "Tabla A (contratos públicos nuevos)"))),
        "how": lambda c: ("Usa el salario base anual de tu categoría desde el 1 de octubre de 2026 y lo reparte en 14 pagas. No suma "
                          "festivos, nocturnidad, responsabilidad ni pernocta. Si sale menos que el salario mínimo interprofesional, "
                          "te corresponde el SMI."),
    },
    "cajas-ahorros": {
        "label": "Grupo y nivel", "default": "g1-10",
        "how": lambda c: (f'Usa el sueldo de la tabla (12 mensualidades) y le suma las {fnum(c["pagas"]["v"] - 12, 1)} mensualidades '
                          'extra que se cobran siempre. No suma el plus convenio, la antigüedad, la participación en beneficios que '
                          'depende de los resultados ni los demás pluses.'),
    },
    "grandes-almacenes": {
        "label": "Grupo profesional", "default": "profesional",
        "how": lambda c: ("Usa el salario anual de tu grupo y lo reparte en 16 pagas: 12 mensualidades y cuatro pagas extra. No suma la "
                          "antigüedad, el complemento de nivel, la nocturnidad ni el pago variable."),
    },
}


def _table_quimica(c, L, y):
    Y = c["years"][y]
    s, s2, n = Y["src"], Y["src2"], c["pagas"]["v"]
    head = (f"<tr><th>Grupo</th><th>Salario mínimo garantizado anual</th><th>Mensual ({n} pagas)</th>"
            f"<th>Turnos en proceso continuo (anual)</th><th>Mensual ({n} pagas)</th></tr>")
    body = "".join(f'<tr><th scope="row" class="nw">{E(r["label"])}</th><td class="num"><b>{L.num(r["cells"]["smg"], s, r["page"])}</b></td>'
                   f'<td class="num">{eur(round(r["cells"]["smg"] / n, 2))}</td>'
                   f'<td class="num">{L.num(r["cells"]["turnos"], s2, r["pages"]["turnos"])}</td>'
                   f'<td class="num">{eur(round(r["cells"]["turnos"] / n, 2))}</td></tr>' for r in Y["rows"])
    f = c["factor"]["smg"]
    foot = (f'Fuente: {L.cite(s)} (SMG) y {L.cite(s2)} (turnos en proceso continuo: las 24 horas, todos los días del año). '
            f'{monthly_note(c, L)} Cada importe de {y} es el de 2025 más el {factor_txt(f["v"])} que fija el acta ({L.cite(f["src"])}); '
            f'el programa lo comprueba con la tabla de 2025 del BOE.')
    return head, body, foot


def _table_ga(c, L, y):
    Y = c["years"][y]
    s, n = Y["src"], c["pagas"]["v"]
    head = (f"<tr><th>Grupo</th><th>Formación que pide el convenio</th><th>Salario anual</th><th>Mensual ({n} pagas)</th>"
            f"<th>Salario hora</th><th>Nocturnidad (€/hora)</th></tr>")
    body = "".join(f'<tr><th scope="row">{E(r["name"])}</th><td class="m">{E(r["def"])}.</td>'
                   f'<td class="num"><b>{L.num(r["cells"]["anual"], s, r["page"])}</b></td>'
                   f'<td class="num">{eur(round(r["annual"] / n, 2))}</td>'
                   f'<td class="num">{lnum(L, r["cells"]["hora"], s, r["page"], dec=5)}</td>'
                   f'<td class="num">{eur(r["noct"])}</td></tr>' for r in Y["rows"])
    f, nc = c["factor"], c["nocturnidad"]
    foot = (f'Fuente: {L.cite(s)}. Formación de cada grupo: {L.cite(c["groups_src"])}. {monthly_note(c, L)} '
            f'El salario hora ya incluye las vacaciones y es el anual dividido entre las {fnum(c["jornada"]["v"], 0)} horas de la jornada '
            f'({L.cite(c["hora_def"]["src"])}). Nocturnidad: {fnum(nc["v"] * 100, 0)} % del salario hora por cada hora trabajada de noche '
            f'({L.cite(nc["src"])}); esa columna está calculada aquí. Cada importe de {y} es el de 2025 más el {factor_txt(f["v"])} del acta '
            f'({L.cite(f["src"])}), y el programa lo comprueba con la tabla de 2025 del BOE.')
    return head, body, foot


def _table_dep(c, L, y):
    Y = c["years"][y]
    s, n = Y["src"], c["pagas"]["v"]
    cols = Y["cols"]
    head = (f'<tr><th>Categoría</th><th>{E(cols[0][1])}</th><th>Anual ({n} pagas)</th>'
            + "".join(f"<th>{E(name)}</th>" for _, name in cols[1:]) + "</tr>")
    body, g = "", None
    for r in Y["rows"]:
        if r["group"] != g:
            g = r["group"]
            body += f'<tr class="cv-g"><th colspan="{len(cols) + 2}" scope="rowgroup">{E(g)}</th></tr>'
        cl = r["cells"]
        body += (f'<tr><th scope="row">{E(r["label"])}</th><td class="num"><b>{L.num(cl["base"], s, r["page"])}</b></td>'
                 f'<td class="num">{eur(r["annual"])}</td>'
                 + "".join(f'<td class="num">{L.num(cl[k], s, r["page"])}</td>' for k, _ in cols[1:]) + "</tr>")
    st = c["increases"]["steps"]
    pct = lambda f: fnum((f - 1) * 100, 1).replace(",0", "") + " %"  # noqa: E731
    foot = (f'Fuente: {L.cite(s)}. Anual = salario base × {n}: 12 mensualidades y dos pagas extra de salario base '
            f'({L.cite(c["pagas"]["src"])}), sin antigüedad ni pluses. Trienio: al mes, por cada tres años. Domingo o festivo: por jornada '
            f'trabajada. Disponibilidad: por turno. Festivo especial: Navidad y Año Nuevo ({L.cite(c["festivos_especiales"]["src"])}). '
            f'Comprobación: cada importe de 2025 es el de 2024 más un {pct(st["2025"])}, el de 2024 el de 2023 más un {pct(st["2024"])} '
            f'y el de 2023 el de 2022 más un {pct(st["2023"])}; suman el {c["increases"]["nine"]["v"]} % que cita el convenio '
            f'({L.cite(c["increases"]["nine"]["src"])}).')
    return head, body, foot


def _table_banca(c, L, y):
    Y = c["years"][y]
    s, n, regs = Y["src"], c["pagas"]["v"], [k for k, _ in Y["cols"]]
    odd = {(o["name"], o["year"]): o for o in c.get("odd", [])}
    head = (f'<tr><th>Nivel</th><th>{regs[0]} pagas</th><th>Mensual ({regs[0]}, {n} pagas)</th>'
            + "".join(f"<th>{r} pagas</th>" for r in regs[1:]) + "</tr>")
    body, g, marks = "", None, []
    for r in Y["rows"]:
        if r["group"] != g:
            g = r["group"]
            gl = "Nivel de acceso (igual en todas las empresas)" if g == "Nivel de acceso" else "Niveles 1 a 11, según las pagas de tu banco"
            body += f'<tr class="cv-g"><th colspan="{len(regs) + 2}" scope="rowgroup">{E(gl)}</th></tr>'
        if g == "Nivel de acceso":
            body += (f'<tr><th scope="row" class="nw">{E(r["label"][17:].capitalize())}</th><td class="num"><b>{L.num(r["annual"], c["nap_src"], r["page"])}</b></td>'
                     f'<td class="num">{eur(round(r["annual"] / n, 2))}</td><td colspan="{len(regs) - 1}" class="m">—</td></tr>')
            continue
        tds = ""
        for k, reg in enumerate(regs):
            o = odd.get((f'{reg} pagas nivel {r["label"][6:]}', y))
            cell = L.num(r["cells"][reg], s, r["pages"][reg]) + ("*" if o else "")
            if o:
                marks.append(o)
            tds += f'<td class="num">{"<b>" + cell + "</b>" if k == 0 else cell}</td>'
            if k == 0:
                tds += f'<td class="num">{eur(round(r["cells"][reg] / n, 2))}</td>'
        body += f'<tr><th scope="row" class="nw">{E(r["label"])}</th>{tds}</tr>'
    f = c["factor"][y]
    foot = (f'Fuente: {L.cite(s)}; nivel de acceso: {L.cite(c["nap_src"])}. Importes anuales de salario base de nivel. {monthly_note(c, L)} '
            f'El nivel de acceso es para quien entra con contrato indefinido; como mucho a los 24 meses pasa al nivel 11. Cada importe de '
            f'{y} es el de 2025 más el {pct2(f["v"])} ({L.cite(f["src"])}), y el programa lo comprueba con la tabla de 2025 del mismo BOE.')
    for o in marks:
        foot += (f' *El BOE dice {fnum(o["boe"])} €; el de 2025 más el {pct2(f["v"])} daría {fnum(o["calc"])} €. Aquí sale la cifra '
                 f'del BOE, que es la que vale.')
    return head, body, foot


def _table_cajas(c, L, y):
    Y = c["years"][y]
    s, ps, n = Y["src"], c["plus_src"], c["pagas"]["v"]
    head = (f'<tr><th>Nivel</th><th>Sueldo anual de tabla (12 mensualidades)</th><th>Mensualidad</th>'
            f'<th>Al año con las pagas fijas ({fnum(n, 1)} mensualidades)</th><th>Plus convenio, parte del nivel</th></tr>')
    body, g = "", None
    for r in Y["rows"]:
        if r["group"] != g:
            g = r["group"]
            body += f'<tr class="cv-g"><th colspan="5" scope="rowgroup">{E(g)}</th></tr>'
        cl = r["cells"]
        if r.get("adp"):
            body += (f'<tr><th scope="row" class="nw">Valor hora</th><td class="num"><b>{L.num(cl["base"], s, r["page"])}</b></td>'
                     f'<td class="m">—</td><td class="m">—</td><td class="num">{L.num(cl["plus"], ps, r["pages"]["plus"])} por hora</td></tr>')
            continue
        body += (f'<tr><th scope="row" class="nw">{E(r["label"])}</th><td class="num"><b>{L.num(cl["base"], s, r["page"])}</b></td>'
                 f'<td class="num">{eur(round(cl["base"] / 12, 2))}</td><td class="num">{eur(r["annual"])}</td>'
                 f'<td class="num">{L.num(cl["plus"], ps, r["pages"]["plus"])}</td></tr>')
    f = c["factor"][y]
    foot = (f'Fuente: {L.cite(s)}; plus convenio: {L.cite(ps)}. La mensualidad es el sueldo de tabla entre 12, y la columna «al año» '
            f'es la mensualidad por {fnum(n, 1)}: las dos cuentas están hechas aquí. Al plus convenio de cada nivel se suman '
            f'{eur(c["lineal"]["v"])} iguales para todos. Cada importe de {y} es el de 2025 más el {pct2(f["v"])} '
            f'({L.cite(f["src"])}); el programa lo comprueba con las tablas de 2023, 2024 y 2025 del mismo BOE.')
    return head, body, foot


def _ocio_default(rows):
    return next(f'{r["key"]}-b' for r in rows if r["label"].startswith("Monitor/a de ocio educativo y Tiempo Libre"))


def _table_ocio(c, L, y):
    Y = c["years"][y]
    sA, sB, n = c["srcA"], c["srcB"], c["pagas"]["v"]
    head = ("<tr><th>Categoría</th><th>B, del 11/3 al 30/9/2026</th><th>B, desde el 1/10/2026</th>"
            f"<th>Mensual B ({n} pagas)</th><th>A, del 11/3 al 30/9/2026</th><th>A, desde el 1/10/2026</th></tr>")
    body, g = "", None
    for r in Y["rows"]:
        if r["group"] != g:
            g = r["group"]
            body += f'<tr class="cv-g"><th colspan="6" scope="rowgroup">{E(g)}</th></tr>'
        cl, pg = r["cells"], r["pages"]
        body += (f'<tr><th scope="row">{E(r["label"])}</th><td class="num">{L.num(cl["b1"], sB, pg["b"])}</td>'
                 f'<td class="num"><b>{L.num(cl["b2"], sB, pg["b"])}</b></td><td class="num">{eur(round(cl["b2"] / n, 2))}</td>'
                 f'<td class="num">{L.num(cl["a1"], sA, pg["a"])}</td><td class="num">{L.num(cl["a2"], sA, pg["a"])}</td></tr>')
    foot = (f'Fuente: {L.cite(sB)} y {L.cite(sA)}. Salario base anual. Mensual = anual ÷ {n} pagas: 12 mensualidades y dos extra '
            f'({L.cite(c["pagas"]["src"])}). Del 1 de enero al 10 de marzo de 2026 se aplicaban los sueldos de 2025. En la tabla B, todas '
            'las categorías suben un 1,5 % el 1 de octubre de 2026; el programa lo comprueba fila a fila, y también que las tablas A, B '
            'y C traen las mismas 32 categorías.')
    return head, body, foot


TABLE = {"industria-quimica": _table_quimica, "grandes-almacenes": _table_ga, "dependencia": _table_dep, "banca": _table_banca,
         "cajas-ahorros": _table_cajas, "ocio-educativo": _table_ocio}


def _supp_quimica(c, L):
    t = supp_table(c, L, c["supplements"], "2026", "Importes mínimos de 2026, de la misma acta que la tabla salarial. El kilometraje "
                   "también está en esa acta (artículo 28.4), pero no se copia aquí porque el BOE lo da con otro formato y el "
                   "programa no lo puede comprobar en el PDF.")
    return t + ('<p>Los pluses de turnicidad y festivo de la tabla son para turnos rotativos que no son de proceso continuo. Quien '
                'trabaja en proceso continuo (las 24 horas, todos los días del año) tiene su propia tabla de SMG, la de la columna de '
                'turnos de arriba.</p>')


def _supp_ga(c, L):
    return (f'<ul class="notes"><li><b>Nocturnidad</b>: el {fnum(c["nocturnidad"]["v"] * 100, 0)} % del salario hora de tu grupo por cada '
            f'hora de noche (columna de la tabla). {L.cite(c["nocturnidad"]["src"])}</li>'
            f'<li><b>Complemento personal de nivel</b>: un {c["nivel"]["v"]} % del salario base del grupo para quien alcanza el nivel de '
            f'desarrollo profesional que regula el artículo 20. {L.cite(c["nivel"]["src"])}</li>'
            f'<li><b>Bolsa de vacaciones</b>: {c["bolsa"]["v"]} € si, por necesidades del servicio, no puedes coger 21 días de vacaciones '
            f'en los periodos que marca el convenio (la parte proporcional si son 15 días). {L.cite(c["bolsa"]["src"])}</li>'
            f'<li><b>Pago variable</b>: depende cada año de las ventas de las grandes superficies (índice del INE); en 2026 se paga la '
            f'garantía mínima del {c["variable"]["v"]} %. {L.cite(c["variable"]["src"])}</li></ul>'
            '<p>Las tablas no traen un plus fijo por domingo o festivo: el convenio limita cuántos domingos y festivos se pueden pedir '
            'a cada persona (artículo 31) y fija los fines de semana de descanso al año (artículo 30).</p>')


def _supp_dep(c, L):
    return ('<p>Los pluses de domingos y festivos, nocturnidad, disponibilidad, horas extra y festivos especiales están en la tabla de '
            'arriba, con el importe de cada categoría. Las horas extra se compensan preferentemente con tiempo libre.</p>'
            f'<ul class="notes"><li><b>Kilometraje</b>: {L.num(c["km"]["v"], c["km"]["src"])} por km si usas tu coche para el servicio; '
            f'si no, la empresa paga el transporte público o pone un vehículo. {L.cite(c["km"]["src"])}</li></ul>')


def _supp_banca(c, L):
    return supp_table(c, L, c["supplements"], "2026", "Importes de 2026, del mismo BOE que las tablas. Los trienios son el valor de "
                      "tabla: lo que se cobra al año depende de las pagas de tu banco (arriba, en «Lo básico»).")


def _supp_cajas(c, L):
    t = supp_table(c, L, c["supplements"], "2026", "Importes del mismo BOE. Salvo el plus convenio, son los mismos durante toda la "
                   "vigencia del convenio (2024 a 2026).")
    return t + (f'<ul class="notes"><li><b>Nocturnidad</b>: un plus del {c["nocturnidad"]["v"]} % de tus conceptos salariales si todo '
                f'tu horario cae entre las 22:00 y las 6:00; si solo una parte, en proporción. {L.cite(c["nocturnidad"]["src"])}</li>'
                f'<li><b>Residencia</b>: como mínimo, el 100 % del salario base en Ceuta y Melilla, el 50 % en Canarias y el 30 % en '
                f'Baleares. {L.cite(c["residencia"]["src"])}</li></ul>')


def _supp_ocio(c, L):
    return (f'<ul class="notes"><li><b>Festivos y descanso semanal</b>: si trabajas en ellos, un {c["festivo"]["v"]} % más del salario '
            f'base por día, y además un día de descanso. {L.cite(c["festivo"]["src"])}</li>'
            f'<li><b>Nocturnidad</b>: las horas entre las 22:00 y las 6:00 se pagan con un {c["nocturnidad"]["v"]} % más. '
            f'{L.cite(c["nocturnidad"]["src"])}</li>'
            f'<li><b>Responsabilidad</b>: un {c["responsabilidad"]["v"]} % del salario base para monitores con hasta cinco monitores a su '
            f'cargo o quien hace tareas de más responsabilidad que las suyas. {L.cite(c["responsabilidad"]["src"])}</li>'
            f'<li><b>Pernocta</b>: {c["pernocta"]["v"]} € brutos por día en campamentos, colonias y similares donde duermen los '
            f'usuarios; no se cobra junto con la nocturnidad. {L.cite(c["pernocta"]["src"])}</li>'
            f'<li><b>Horas extra</b>: voluntarias, con un {c["extra"]["v"]} % más, en descanso o en dinero. {L.cite(c["extra"]["src"])}</li></ul>')


SUPP = {"industria-quimica": _supp_quimica, "grandes-almacenes": _supp_ga, "dependencia": _supp_dep, "banca": _supp_banca,
        "cajas-ahorros": _supp_cajas, "ocio-educativo": _supp_ocio}


def sources_html(c, L, updated):
    lis = "".join(f'<li><b>{E(d["id"])}</b>, publicado el {dmy_num(d["pub"])} ({E(d["role"])}): {E(d["title"])} '
                  f'<a href="{E(d["html"])}" rel="noopener">texto</a> · <a href="{E(d["pdf"])}" rel="noopener">PDF</a></li>' for d in c["docs"])
    return (f'<ul class="notes">{lis}</ul><p class="m">Código del convenio en el registro REGCON del Ministerio de Trabajo: {E(c["code"] or "")}.</p>')


def note_html(updated):
    return (f'<p>Esta página es informativa. Lo que vale es el texto publicado en el BOE: si algo no coincide, manda el BOE, y tu '
            f'empresa puede pagar más de lo que dice el convenio. Si tu empresa tiene convenio propio, o hay un convenio de tu provincia o '
            f'comunidad, puede que se aplique ese.</p>'
            f'<p>Cómo están hechas las tablas: un programa lee el texto oficial del BOE (su versión XML) y saca cada cifra; otro, distinto, '
            f'relee el PDF del mismo BOE y compara fila por fila. Además se comprueban las sumas que el propio BOE hace. Solo se publica '
            f'lo que coincide en las tres comprobaciones. Si ves un error, escribe a {E(B.EMAIL)} con el enlace al BOE.</p>')


def convenio_page(c, updated, hub_items):
    L = Links(c)
    T = TXT[c["slug"]]
    yt = years_txt(c)
    path = f"{HUB}{c['slug']}/"
    title, desc, h1 = T["title"].format(years=yt), T["desc"].format(years=yt), T["h1"].format(years=yt)
    tdoc = next(d for d in c["docs"] if d["role"].startswith("tablas")) if any(d["role"].startswith("tablas") for d in c["docs"]) else c["docs"][0]
    lead = f'<p class="lead">{E(T["intro"].format(years=yt))} Cada cifra enlaza al punto del BOE de donde sale.</p>'
    upd = (f'<p class="upd">Actualizado el {dlong(updated)} · Fuente: <a href="{E(tdoc["html"])}" rel="noopener">{E(short_doc(tdoc))}</a>'
           + "".join(f' · <a href="{E(d["html"])}" rel="noopener">{E(short_doc(d))}</a>' for d in c["docs"] if d is not tdoc and not d["role"].endswith("(comprobación)"))
           + "</p>")
    hasta = c["vigencia"]["hasta"]
    after = ""
    if hasta["v"] <= f"{int(updated[:4])}-12-31":
        vv = "venció" if hasta["v"] < updated else "vence"
        after = (f'<p>El convenio {vv} el {dlong(hasta["v"])}. Si nadie lo denuncia se prorroga año a año, y si se denuncia sigue '
                 f'aplicándose hasta que se firme otro ({L.cite(hasta["src"])}).</p>')
    sections = [B.section("basico", "Lo básico", basics(c, L) + after),
                B.section("calculadora", "¿Cuánto me corresponde?", calculator(c, L))]
    for y in years_of(c):
        sections.append(B.section(f"tabla-{y}", f"Tabla salarial {y}", table_html(c, L, y)))
    sections += [B.section("pluses", "Pluses y complementos", supplements_html(c, L)),
                 B.section("fuentes", "Fuentes oficiales", sources_html(c, L, updated)),
                 B.section("aviso", "Antes de usar estas cifras", note_html(updated))]
    others = " · ".join(f'<a href="{B.BASE}{HUB}{s}/">{E(n)}</a>' for s, n in hub_items if s != c["slug"])
    sections.append(f'<p class="more-l">Otros convenios: {others} · <a href="{B.BASE}{HUB}">Todos</a></p>')
    import pages as P
    crumbs = [("España", ""), ("Convenios", HUB), (T["short"], path)]
    lds = [P.crumbs_ld(crumbs), P.webpage_ld(title, path, updated)]
    style = ("<style>.cv-src{font-size:13px;color:var(--mut)}.cv-src a{color:var(--mut)}.cv-n{color:inherit;text-decoration:none;"
             "border-bottom:1px dotted var(--line)}.cv-n:hover{border-bottom-color:var(--brand)}.cv-t td,.cv-t th{padding:7px 9px}"
             ".cv-g th{background:var(--bg2);font-weight:600}.cv-f{margin-top:8px}.cv-basic th{width:28%}.cv-o li b{font-size:20px}"
             ".cv-x{margin:0}.cv-t .nw{white-space:nowrap}#cv-p{height:44px;width:120px;padding:0 10px;border:1px solid #a9b1bc;border-radius:4px;font-size:15px}"
             "@media(max-width:640px){.cv-o{grid-template-columns:1fr}}</style>")
    head = B.head_html(title, desc, path, f"{B.SITE}{B.ASSETS}og/espana.png", style + P.ld(*lds), langs=["es"], ads=True)
    hero = f'<div class="hero wrap">{B.crumbs_html(crumbs)}<h1>{E(h1)}</h1>{lead}{upd}</div>'
    main = f'{hero}<div class="wrap body narrow">{"".join(sections)}</div>'
    return path, B.page(head, "pg cv", "util", main, DATA, js=False)


def hub_page(conv, updated):
    import pages as P
    items = []
    for c in conv:
        T = TXT[c["slug"]]
        ys = years_of(c)
        rows = c["years"][ys[0]]["rows"]
        lo, hi = min(r["annual"] for r in rows if not r.get("adp")), max(r["annual"] for r in rows if not r.get("adp"))
        L = Links(c)
        s = c["years"][ys[0]]["src"]
        h = c["vigencia"]["hasta"]["v"]
        yl = f"2026 (tablas de {ys[0]})" if ys[0] < updated[:4] else ys[0]
        vig = f"vigente hasta el {dlong(h)}" if h >= updated else f"vencido el {dlong(h)}, sigue aplicándose en prórroga"
        items.append(f'<li><a href="{B.BASE}{HUB}{c["slug"]}/"><b>{E(T["h1"].format(years=years_txt(c)))}</b></a><br>'
                     f'Salario anual de convenio en {yl}: de {L.num(lo, s, cents=False)} a {L.num(hi, s, cents=False)} · '
                     f'{c["jornada"]["v"]:,} horas al año · {c["vacaciones"]["v"]} días {c["vac_unit"]} de vacaciones · '.replace(",", ".")
                     + f'{vig}</li>')
    title = "Tablas salariales de convenios colectivos 2026 (BOE)"
    names = [HUB_NAMES[c["slug"]] for c in conv]
    desc = f'Tablas salariales 2026 de {len(conv)} convenios estatales: {", ".join(names)}. Cada cifra con enlace al BOE.'
    while len(desc) > 155:  # the description has a 155-character budget: name fewer convenios, say there are more
        names.pop()
        desc = f'Tablas salariales 2026 de {len(conv)} convenios estatales: {", ".join(names)} y más. Cada cifra con enlace al BOE.'
    lead = ("<p class=\"lead\">Tablas salariales de convenios colectivos estatales, sacadas del BOE y comprobadas cifra a cifra. Cada "
            "importe enlaza a la página del BOE de donde sale, y cada convenio tiene una calculadora del sueldo según tu categoría "
            "y tu jornada.</p>")
    upd = f'<p class="upd">Actualizado el {dlong(updated)} · Fuente: Boletín Oficial del Estado</p>'
    body = (B.section("lista", "Convenios", f'<ul class="notes">{"".join(items)}</ul>')
            + B.section("como", "Cómo se comprueban",
                        "<p>Un programa descarga cada documento del BOE en XML y extrae las tablas y los artículos de jornada, vacaciones "
                        "y pagas. Un segundo programa, distinto, lee el PDF oficial del mismo documento y rehace las tablas por su cuenta: "
                        "cada fila tiene que coincidir número a número y en el mismo orden. También se comprueban las sumas del propio BOE "
                        "(salario base más pluses igual al total) y, cuando el BOE da un porcentaje de subida, que la tabla nueva sea la "
                        "anterior con esa subida. Si algo no coincide, no se publica.</p>"
                        "<p>Cuando el BOE publica una revisión de tablas, se vuelve a lanzar el mismo programa y la página se actualiza.</p>")
            + B.section("aviso", "Aviso", "<p>Es información, no asesoramiento. Manda el texto del BOE. El convenio marca el mínimo: tu "
                                          "empresa puede pagar más, y algunas empresas tienen convenio propio o se rigen por uno provincial.</p>"))
    crumbs = [("España", ""), ("Convenios", HUB)]
    lds = [P.crumbs_ld(crumbs), P.webpage_ld(title, HUB, updated),
           {"@type": "ItemList", "name": "Convenios colectivos", "numberOfItems": len(conv),
            "itemListElement": [{"@type": "ListItem", "position": k + 1, "name": TXT[c["slug"]]["short"], "url": f'{B.SITE}{B.BASE}{HUB}{c["slug"]}/'}
                                for k, c in enumerate(conv)]}]
    head = B.head_html(title, desc, HUB, f"{B.SITE}{B.ASSETS}og/espana.png", P.ld(*lds), langs=["es"], ads=False)
    hero = f'<div class="hero wrap">{B.crumbs_html(crumbs)}<h1>Convenios colectivos: tablas salariales</h1>{lead}{upd}</div>'
    return B.page(head, "pg cv", "util", f'{hero}<div class="wrap body narrow">{body}</div>', DATA, js=False)


DATA = None


def write(b, data, fix):
    """Write /convenios/ and one page per convenio. Returns [(path, lastmod, ['es'])] for the sitemap."""
    global B, DATA, OUT, E
    B, DATA, E = b, data, b.E
    if B.LANG != "es":
        return []
    import pages as P
    OUT = OUT or B.OUT
    J = load()
    conv = sorted(J["convenios"], key=lambda c: ORDER.index(c["slug"]))
    updated = J["updated"]
    hub_items = [(c["slug"], TXT[c["slug"]]["short"]) for c in conv]
    out = []
    for c in conv:
        path, page = convenio_page(c, updated, hub_items)
        _write(P, path, page, fix)
        out.append((path, updated, ["es"]))
    _write(P, HUB, hub_page(conv, updated), fix)
    return [(HUB, updated, ["es"])] + out


def _write(P, path, page, fix):
    page = P.no_thin_ads(path, page)
    d = OUT / path
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(fix(page), "utf-8", newline="\n")


def _standalone(argv):
    """Same setup as analisis.py: real head/header/footer, assets hashed like the last full build."""
    global OUT
    sys.path.insert(0, str(ROOT))
    import build as b
    sys.modules.setdefault("build", b)
    import pages as P
    data = b.localize(b.load())
    b.REGIONS = data["regions"]
    fonts = {w: b.short_hash(ROOT / "fonts" / f"public-sans-{w}.woff2") for w in ("400", "600", "700")}
    cssv, jsv = b.short_hash(ROOT / "app.css"), b.short_hash(ROOT / "app.min.js")
    m = re.search(r'data-sidx="(\w+)"', (ROOT / "index.html").read_text("utf-8"))
    sidxv = m.group(1) if m else "0"
    fix = lambda s: (s.replace("{CSSV}", cssv).replace("{JSV}", jsv).replace("{SIDXV}", sidxv)  # noqa: E731
                     .replace("{F400}", fonts["400"]).replace("{F600}", fonts["600"]).replace("{F700}", fonts["700"]))
    P.DATA, P._fix = data, fix
    if "--out" in argv:
        OUT = Path(argv[argv.index("--out") + 1]).resolve()
    for p, lm, _ in write(b, data, fix):
        f = (OUT or b.OUT) / p / "index.html"
        print(f"  {p}  {P.main_words(f.read_text('utf-8'))} words  {f.stat().st_size // 1024} KB  lastmod {lm}")
    if P.thin_no_ads:
        print("  no ads (< 250 words):", P.thin_no_ads)


if __name__ == "__main__":
    _standalone(sys.argv[1:])
