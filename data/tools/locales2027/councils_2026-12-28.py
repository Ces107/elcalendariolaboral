"""Municipalities that their bulletin leaves without days, whose council publishes them itself (28-12-2026): ten of the
DOGC 9816 (Ordre EMT/252/2026) and Pedrola (BOA 230).

python -I councils_2026-12-28.py <W>   writes <W>/parsed/councils-2026-12-28.json; then merge.py <W> --base --write

Only days the council's own site calls local holidays of 2027 (page, council minutes or municipal calendar). Not taken: Berga (its
calendar highlights 27 May and 8 September but does not call them local holidays), Castelldefels (nothing for 2027 on its site).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def d(md, name=None):
    return {"date": f"2027-{md}", "name": name}


ROWS = [
    ("08298", "Vic", "Ajuntament de Vic. Calendari escolar 2026-2027, amb les festes locals del 2027", "2026-07-31",
     "https://www.vic.cat/serveis/educacio/regidoria-deducacio-1/calendari-escolar-2026-27/calendari-escolar-26_27-1.pdf",
     [d("05-17", "Dilluns de Pasqua Granada"), d("07-05", "Sant Miquel dels Sants")]),
    ("08112", "Manlleu", "Ajuntament de Manlleu. Aprovat el calendari de festius del 2027 (22-07-2026)", "2026-07-22",
     "https://www.manlleu.cat/ope/actualitat/pln48/aprovat-el-calendari-de-festius-del-2027",
     [d("03-25", "Dijous Sant"), d("05-17", "Dilluns de Pasqua Granada")]),
    ("08110", "Malgrat de Mar", "Ajuntament de Malgrat de Mar. Seu electrònica, calendari de dies festius 2027", None,
     "https://www.ajmalgrat.cat/informacio-oficial/informacio-de-la-seu-electronica", [d("08-16"), d("12-07")]),
    ("08001", "Abrera", "Ajuntament d'Abrera. Festius locals per a l'any 2027", None,
     "https://www.ajuntamentabrera.cat/serveis/promocio-economica-comerc-i-turisme/festius-amb-obertura-comercial-autoritzada",
     [d("05-17"), d("06-29")]),
    ("08262", "Sant Vicenç de Castellet", "Ajuntament de Sant Vicenç de Castellet. Acta del Ple d'1 de juliol de 2026", "2026-07-01",
     "https://www.svc.cat/media/uploaded_files/normativa/ACTA_LOPD_PLE06-2026_1_JULIOL.pdf",
     [d("01-22", "Festa Major d'Hivern"), d("07-12", "Festa Major d'Estiu")]),
    ("08138", "Moià", "Ajuntament de Moià. Acta del Ple de 17 de juny de 2026", "2026-06-17",
     "https://www.moia.cat/web/wp-content/uploads/2026/10/20260819_Acta_Acta-ple_ACTA-DE-PLE-2026-0008-20260710_Acta-PLN_2026_6-de-17-de-juny-de-2026_.pdf",
     [d("01-20"), d("08-17")]),
    ("08902", "Vilanova del Vallès", "Ajuntament de Vilanova del Vallès. Festius locals, any 2027", "2026-07-30",
     "https://www.vilanovadelvalles.cat/municipi/turisme/festius/locals",
     [d("05-17", "Aplec de Santa Quitèria"), d("08-23", "Dilluns de Festa Major")]),
    ("08044", "Capellades", "Ajuntament de Capellades. El Ple aprova les festes locals per al 2027", None,
     "https://www.capellades.cat/actualitat/noticies/el-ple-aprova-les-festes-locals-per-al-2027.html",
     [d("02-06", "Santa Dorotea"), d("08-16", "Festa Major")]),
    ("08029", "Cabrera de Mar", "Ajuntament de Cabrera de Mar. Resultats de les votacions del Ple de 23-07-2026", "2026-07-23",
     "https://www.cabrerademar.cat/actualitat/noticies/resultats-votacions-ple-corporatiu-del-23-7-2026.html",
     [d("02-08"), d("05-17")]),
    ("50204", "Pedrola", "Ayuntamiento de Pedrola. Acta del Pleno de 29 de septiembre de 2026", "2026-09-29",
     "https://www.pedrola.es/wp-content/uploads/2026/10/29-09-2026.pdf", [d("01-20"), d("10-11")]),
    ("08086", "Les Franqueses del Vallès", "Ajuntament de les Franqueses del Vallès. Calendari de dies festius 2027", None,
     "https://www.lesfranqueses.cat/municipi/calendari-de-dies-festius", [d("05-07", "L'Ascensió")]),
]
VILLAGES = [("Bellavista", "07-02"), ("Corró d'Amunt", "07-10"), ("Marata", "07-31"), ("Llerona", "09-08"), ("Corró d'Avall", "09-17")]


def main():
    W = common.workdir_from_argv()
    rows = []
    for ine, name, title, pub, url, days in ROWS:
        r = {"ine": ine, "name": name, "holidays": days, "status": "ayuntamiento", "source_title": title, "source_url": url, "published": pub}
        if ine == "08086":
            r["localities"] = [{"name": v, "holidays": [d(md, "Festa Major")]} for v, md in VILLAGES]
        rows.append(r)
    common.save_parsed(W, "councils-2026-12-28", {"title": "Acords i calendaris dels ajuntaments", "url": ROWS[0][4], "published": None},
                       rows, "each page or minutes read on 28-12-2026", {})


if __name__ == "__main__":
    main()
