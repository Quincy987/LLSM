"""B1/A4 probe: export the member table with SCIA's own property GUIDs (Configuration/Metadata/1D_Member_meta.xml):
Type, FEM type, the buckling fields. Nothing is written to the model: an empty update, -x export only."""
import json, sys, shutil
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from llsm.scia import esa_xml
from llsm.scia.xmlio import parse_xmlio

PROPS = [  # (name, type, GUID) from SCIA's 1D_Member_meta.xml
    ("Name", "string", "{4364BC01-AAB7-11D4-B3D9-00104BC3B531}"),
    ("Type", "enum", "{7ACE87D0-E095-11D4-AE45-000000000000}"),
    ("FEM type", "enum", "{7ACE87D1-E095-11D4-AE45-000000000000}"),
    ("System lengths and buckling settings", "VAR", "{B6C52261-B161-462A-807D-98CEBB7500DB}"),
    ("Material and no. of parts", "string", "{F80D877F-200E-49F6-9548-4F85E95B1848}"),
    ("Cached buckling group", "string", "{E61707BD-CC70-4AFD-9E85-9EF9745DF963}"),
    ("Secondary member", "bool", "{1B4CAD92-4815-402D-91EA-038F82A53974}"),
    ("Cross-section", "ref", "{BAE6D941-E0C7-11D4-AE46-000000000000}"),
]


def definition(buckling_type: str) -> str:
    cells = []
    for x, (name, kind, guid) in enumerate(PROPS):
        kind = buckling_type if kind == "VAR" else kind
        inner = "<def_enum size=\"0\"/>" if kind == "enum" else ""
        cells.append(f'<def_property x="{x}" name="{name}" type="{kind}" id="{guid}">{inner}</def_property>')
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<def_project xmlns="http://www.scia.cz">
 <def_container id="{{ECB5D684-7357-11D4-9F6C-00104BC3B443}}" clsid="{{ECB5D684-7357-11D4-9F6C-00104BC3B443}}" progid="EP_DSG_Elements.EP_Beam.1">
  <def_table id="C0A38299-A246-4843-AECC-EBEE7CEFD582" name="XML\\default" type="vertical" clsid="{{ECB5D684-7357-11D4-9F6C-00104BC3B443}}" progid="EP_DSG_Elements.EP_Beam.1" size="{len(PROPS)}">
   {"".join(cells)}
  </def_table>
 </def_container>
</def_project>
"""


def probe(model: str, label: str, buckling_type: str = "enum") -> dict:
    folder = (HERE / "work" / label).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "members.xml.def").write_text(definition(buckling_type), encoding="utf-8")
    update = folder / "empty.xml"
    update.write_text('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<project xmlns="http://www.scia.cz">\n'
                      '   <def uri="members.xml.def"/>\n</project>\n', encoding="utf-8")
    out = folder / "members.export.xml"
    run = esa_xml.run_on_copy(Path(model), folder, "NONE", [str(update), f"-x{out}"], 900)
    rows = []
    if out.exists():
        for t in parse_xmlio(out):
            rows.append({"table": t.name, "columns": t.columns, "rows": t.rows[:40], "n": len(t.rows)})
    r = {"run": run.message, "exit": run.exit_code, "seconds": round(run.seconds, 1), "export": out.exists(),
         "tables": rows, "log_tail": run.log[-800:]}
    (folder / "probe.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    return r


if __name__ == "__main__":
    r = probe(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "enum")
    print(json.dumps({k: r[k] for k in ("run", "exit", "seconds", "export")}))
    for t in r["tables"]:
        print(t["table"], t["n"], t["columns"])
        for row in t["rows"][:6]:
            print("   ", row)
    if not r["tables"]:
        print(r["log_tail"])
