import sys
from importlib.metadata import distributions
from pathlib import Path
from shutil import copyfile

dest = Path(sys.argv[1]) / "licenses"
dest.mkdir(exist_ok=True, parents=True)
lines = []
for dist in distributions():
    name = dist.metadata["Name"]
    license_name = dist.metadata.get("License-Expression") or dist.metadata.get("License", "")
    lines.append(f"{name} {dist.version}  {str(license_name)[:180]}")
    for i, f in enumerate(dist.files or []):
        if (
            f.name.upper().startswith(("LICENCE", "LICENSE", "COPYING", "NOTICE"))
            and f.locate().is_file()
        ):
            copyfile(f.locate(), dest / f"{name}-{i}-{f.name}")
(dest / "Inventory.txt").write_text("\n".join(sorted(lines)), encoding="utf8")
