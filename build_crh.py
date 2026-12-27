"""Build an unsigned, side-by-side Via CRH test APK. Run from the repo root:
python3 build_crh.py via-release.apk apktool.jar
Place Android API 33 android.jar and r8-8.3.8.jar in this directory.
Requires Via Global 7.7.0 (20261222), Apktool 3.0.3, Java 21 and Python 3.10+.
Align and sign Via-CRH-unsigned.apk with your personal Android test key.
"""
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def check(path, digest):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected version or checksum for {path}")


def norm(text):
    return re.sub(r"\s+", " ", text.replace("\\u2026", "…").replace('\\"', '"')
                  .replace("\\'", "'").replace("\\n", " ").strip('"')).strip()


def index(path, tag):
    table = {}
    for node in ET.parse(path).findall(tag):
        if node.get("translatable") == "false":
            continue
        key = norm(node.text) if tag == "string" else node.find("item[@quantity='other']").text
        table.setdefault(key, []).append(node.get("name"))
    return table


def translate(res):
    project = Path("app/src/main/res")
    for script in ("Latn", "Cyrl"):
        folder = "values-b+crh+" + script
        target = res / folder
        target.mkdir()
        data = ET.parse(project / folder / "strings.xml")
        for tag, count in (("string", 952), ("plurals", 8)):
            name = tag + ("s" if tag == "string" else "") + ".xml"
            keys = index(project / "values/strings.xml", tag)
            ids = index(res / "values" / name, tag)
            localized = {x.get("name"): x for x in data.findall(tag)}
            root = ET.Element("resources")
            for key, names in keys.items():
                if key not in ids:
                    print("Not present in APK:", names)
                    continue
                if len(names) != len(ids[key]):
                    raise ValueError(names)
                # The two separators differ only in quoted whitespace.
                if key == ",":
                    names = ["delimiter", "sync_type_separator"]
                    if ids[key] != ["fe", "va"]:
                        raise ValueError(ids[key])
                elif len(names) > 1 and len({localized[k].text for k in names}) != 1:
                    raise ValueError(f"Ambiguous resource: {names}")
                for k, rid in zip(names, ids[key]):
                    node = localized[k]
                    node.set("name", rid)
                    if k == "app_name":
                        node.text = "Via CRH"
                    root.append(node)
            if len(root) != count:
                raise ValueError((name, len(root)))
            ET.indent(root, space="    ")
            ET.ElementTree(root).write(target / name, encoding="utf-8", xml_declaration=True)


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(f"Unexpected layout of {path}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def customize(work):
    res = work / "res"
    smali = work / "smali"
    translate(res)
    for file in [work / "AndroidManifest.xml", *res.glob("xml*/f.xml"), *smali.rglob("*.smali")]:
        text = file.read_text(encoding="utf-8")
        if "mark.via.gp" in text:
            # Keep links to the publisher's Play Store listing intact.
            text = re.sub(r"(?<!id=)mark\.via\.gp\b", "org.lidf1x.via.crh", text)
            file.write_text(text, encoding="utf-8")
    for file in res.glob("values*/strings.xml"):
        text = file.read_text(encoding="utf-8")
        text = re.sub(r'<string name="ar">[^<]+</string>', '<string name="ar">Via CRH</string>', text)
        file.write_text(text, encoding="utf-8")
    edit(res / "xml/d.xml", "</locale-config>",
         '    <locale android:name="crh-Latn" />\n    <locale android:name="crh-Cyrl" />\n</locale-config>')
    menu = smali / "qk1.smali"
    insert = ""
    display = ""
    for tag, title in [("crh-Latn", "Qırımtatarca (Latin)"), ("crh-Cyrl", "Къырымтатарджа (Кирилл)")]:
        label = tag.replace("-", "_")
        insert += f'''
    const-string v1, "{tag}"
    const-string v2, "{title}"
    invoke-interface {{v0, v1, v2}}, Ljava/util/Map;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;
'''
        display += f'''
    const-string v0, "{tag}"
    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v0
    if-eqz v0, :skip_{label}
    const-string v0, "{title}"
    return-object v0
    :skip_{label}
'''
    anchor = '    const-string v1, "en"'
    edit(menu, anchor, insert + anchor)
    anchor = '    const-string v0, "zh-"'
    edit(menu, anchor, display + anchor)
    prefs = smali / "o82.smali"
    method = prefs.read_text(encoding="utf-8").split(".method public G0()Ljava/lang/String;")[1].split(".end method")[0]
    if '"language"' not in method or method.count("const/4 v1, 0x0") != 1:
        raise ValueError("Unexpected language preference")
    edit(prefs, method, method.replace("const/4 v1, 0x0", 'const-string v1, "crh-Latn"'))


if __name__ == "__main__":
    apk, jar = sys.argv[1:]
    check(apk, "d248ff8afd545b75747ecfa03a12eb7805c475620cf9cbb5fd536af39eee1d1d")
    check(jar, "dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "via"
        subprocess.run(["java", "-jar", jar, "d", apk, "-o", folder], check=True)
        customize(folder)
        from custom.lite import integrate
        integrate(folder)
        subprocess.run(["java", "-jar", jar, "b", folder, "-o", "Via-CRH-unsigned.apk"], check=True)
