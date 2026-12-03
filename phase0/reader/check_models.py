"""Run the contents reader on the real models and the fixtures; print per table what was read.

Usage: python check_models.py [model.esa ...]   (default: the five real models and three fixtures)"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from llsm.scia.esa_contents import read_contents  # noqa: E402

WORK = Path(__file__).resolve().parent / "work"
DEFAULT = [
    r"C:\Development\LLSM\phase0\xml_route\work\geert_brug_n01\model_ontwerpwijzigingv3.esa",
    r"C:\Development\Viktor\LBG_N1c_c0.1_kademuur (+1,94)_gem eindfase.esa",
    r"C:\Development\Viktor\LBG_N1c_c0.1_kademuur (+1,94)_laag eindfase.esa",
    r"C:\Development\Viktor\Houtmanskade\Houtmankade (+1.0) eindfase-laag.esa",
    r"C:\Development\Viktor\Houtmanskade\Houtmankade (+1.0) eindfase-hoog.esa",
    str(WORK / "kinds_fixture.esa"), str(WORK / "objects_fixture.esa"), str(WORK / "variation_fixture.esa"),
]
for path in sys.argv[1:] or DEFAULT:
    if not Path(path).exists():
        print("MISSING", path)
        continue
    t = time.time()
    m = read_contents(Path(path))
    print(f"== {Path(path).name}  saved by {m.saved_by}  {time.time() - t:.1f} s")
    for r in m.tables:
        if r.status != "absent":
            print(f"   {r.label:30} {r.status:12} declared {r.declared:4} found {r.found:4} decoded {r.decoded:4} {r.reason}")
    print(f"   members {len(m.members)}, line supports {len(m.line_supports)}, generated loads {m.generated_loads}")
    for w in m.warnings:
        print("   !", w[:220])
