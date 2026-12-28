"""The municipalities that no 2027 list gives days to, with the reason their bulletin shows (checked 28-12-2026).

python -I mark_no_dates.py <W>   writes <W>/parsed/<source>.json with no rows and `no_dates`; then merge.py <W> --base --write

Every list of these provinces was read again and each name looked for in its text. Reasons: "no_proposal" = printed as "No comunicado/a"
(Palencia, Valladolid) or with an asterisk, "no remitidas" (Campo de San Pedro); "blank" = printed as "SIN DETERMINAR" (Muro de Alcoy); "old_year" = printed with days of 2026
(Pinarejo); "absent" = in none of the lists of its province. Later lists were looked for up to 28-12-2026 in
the BOJA (211-248), the BOA, and the BOP of Avila, Burgos, Palencia and Zamora: none.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

MAIN = {"03": "bop-alicante-210", "04": "boja-2026-210", "05": "bop-avila-129", "09": "bop-burgos-145", "11": "boja-2026-210",
        "16": "bop-cuenca-130", "18": "boja-2026-210", "19": "bop-guadalajara-221", "21": "boja-2026-210", "22": "boa-230",
        "24": "bop-leon-144", "26": "bor-160", "34": "bop-palencia-83", "37": "bop-salamanca-129", "40": "bop-segovia-80",
        "41": "boja-2026-210", "42": "bop-soria-81", "44": "boa-230", "45": "bop-toledo-203", "47": "bop-valladolid-129",
        "49": "bop-zamora-88", "50": "boa-230"}
PRINTED = {"03092": "blank", "16159": "old_year", "40039": "no_proposal"}


def main():
    W = common.workdir_from_argv()
    a = json.load(open(os.path.join(common.REPO, "data", "locales-2027-all.json"), encoding="utf-8"))
    out = {}
    for m in json.load(open(os.path.join(common.REPO, "data", "municipios.json"), encoding="utf-8"))["municipios"]:
        c = m["ine"]
        if c in a["municipios"] or c in a["no_dates"]:
            continue
        why = PRINTED.get(c) or ("no_proposal" if c[:2] in ("34", "47") else "absent")
        out.setdefault(MAIN[c[:2]], {})[c] = why
        if c in PRINTED:
            print(c, m["name"], why)
    for s, d in out.items():
        q = a["sources"][s]
        common.save_parsed(W, s, {k: q[k] for k in ("title", "url", "published")}, [], "names looked for in the text of the lists", {"no_dates": d})
        print(s, len(d))


if __name__ == "__main__":
    main()
