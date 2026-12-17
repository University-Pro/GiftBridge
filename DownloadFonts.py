"""Install self-hosted variable WOFF2 fonts and licenses using only Python 3."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent / "Static" / "Fonts"
FAMILIES = ("lora", "noto-serif-sc", "jetbrains-mono")


def fetch(url):
    with urlopen(url, timeout=120) as response:
        return response.read()


def install(family, stage):
    package = f"@fontsource-variable/{family}"
    meta = json.loads(fetch(f"https://registry.npmjs.org/{package}/latest"))
    print(package, meta["version"], flush=True)
    dist = meta["dist"]
    data = fetch(dist["tarball"])
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if dist["integrity"] != "sha512-" + digest:
        raise ValueError(f"Integrity check failed for {package}")

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        def read(name):
            member = archive.getmember("package/" + name)
            if not member.isfile():
                raise ValueError(name)
            return archive.extractfile(member).read()

        css = read("index.css").decode()
        files = set(re.findall(r"files/([\w.-]+\.woff2)", css))
        if not files or re.search(r"url\(\s*['\"]?https?://|@import", css):
            raise ValueError(f"Unexpected stylesheet in {package}")
        for name in files:
            font = read("files/" + name)
            if not font.startswith(b"wOF2"):
                raise ValueError(name)
            (stage / name).write_bytes(font)
        license_name = next(n for n in ("LICENSE", "LICENSE.md", "LICENSE.txt")
                            if "package/" + n in archive.getnames())
        (stage / (family + "-LICENSE.txt")).write_bytes(read(license_name))
        return css.replace("./files/", "").replace("files/", "")


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    # Publish the stylesheet only after all three packages have been verified.
    with TemporaryDirectory(dir=ROOT.parent) as tmp:
        stage = Path(tmp)
        css = "\n".join(install(family, stage) for family in FAMILIES)
        for item in stage.iterdir():
            item.replace(ROOT / item.name)
        (stage / "Fonts.css").write_text(css, encoding="utf-8")
        (stage / "Fonts.css").replace(ROOT / "Fonts.css")
    print("Installed fonts in", ROOT)


if __name__ == "__main__":
    try:
        main()
    except (OSError, URLError, ValueError) as error:
        raise SystemExit(f"Font installation failed: {error}") from error
