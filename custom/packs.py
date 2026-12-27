"""Build data-only language packs for the pinned Via release using its resource IDs."""
import gzip
import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_STORED, ZipInfo

PACKAGE = "org.lidf1x.via.crh"
FILES = ("strings.xml", "plurals.xml")


def entries(file):
    if not file.exists():
        return {}
    return {x.get("name"): x for x in ET.parse(file).getroot()}


def write(path, entries):
    root = ET.Element("resources")
    root.extend(entries.values())
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def generate(res, out, tool):
    langs = [x.get("{http://schemas.android.com/apk/res/android}name")
             for x in ET.parse(res / "xml/d.xml").getroot() if not x.get("{http://schemas.android.com/apk/res/android}name").startswith("crh")]
    assert len(langs) == 38
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        public = ET.parse(res / "values/public.xml").getroot()
        ids = "".join(f"{PACKAGE}:{x.get('type')}/{x.get('name')} = {x.get('id')}\n"
                      for x in public if x.get("type") in ("string", "plurals"))
        (tmp / "ids").write_text(ids)
        (tmp / "AndroidManifest.xml").write_text(f'<manifest package="{PACKAGE}"/>')
        for lang in langs:
            values = "values-" + lang.replace("-", "-r")
            directory = tmp / lang / values
            directory.mkdir(parents=True)
            for filename in FILES:
                # Match the upstream fallback for incomplete community translations.
                data = entries(res / "values" / filename)
                if "-" in lang:
                    data.update(entries(res / values.split("-r")[0] / filename))
                data.update(entries(res / values / filename))
                if filename == "strings.xml":
                    for key in ("am", "google_app_id", "ar", "mn"):
                        data.pop(key, None)
                write(directory / filename, data)
            subprocess.run([tool, "compile", "--dir", directory.parent, "-o", tmp / "compiled.zip"], check=True)
            subprocess.run([tool, "link", "--manifest", tmp / "AndroidManifest.xml",
                            "--stable-ids", tmp / "ids", "--no-resource-removal",
                            "--no-auto-version", "-o", tmp / "linked.apk", tmp / "compiled.zip"], check=True)
            with ZipFile(tmp / "linked.apk") as src, ZipFile(tmp / "pack.apk", "w", ZIP_STORED) as pack:
                assert set(src.namelist()) == {"AndroidManifest.xml", "resources.arsc"}
                for name in ("resources.arsc", "AndroidManifest.xml"):
                    # 30-byte local header + 14-byte resources.arsc name gives 4-byte alignment.
                    pack.writestr(ZipInfo(name), src.read(name))
            payload = (tmp / "pack.apk").read_bytes()
            (out / (lang + ".pack")).write_bytes(gzip.compress(payload, mtime=0))
            print(lang, hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    import sys
    generate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
