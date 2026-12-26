"""Build the .difypkg from the files Dify needs at run time: python pack.py"""

import pathlib
import zipfile

ROOT = pathlib.Path(__file__).parent
FILES = ["main.py", "manifest.yaml", "requirements.txt", "README.md", "PRIVACY.md", "LICENSE"]
version = (ROOT / "manifest.yaml").read_text().split("\n", 1)[0].split()[1]
paths = [ROOT / f for f in FILES]
for folder in ("_assets", "models", "provider"):
    paths += [p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
with zipfile.ZipFile(ROOT / f"droprouter-{version}.difypkg", "w", zipfile.ZIP_DEFLATED) as package:
    for path in sorted(paths):
        package.write(path, path.relative_to(ROOT).as_posix())
