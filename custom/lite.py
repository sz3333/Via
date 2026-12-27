"""Trim packaged translations and integrate the optional language downloader."""
import gzip
import hashlib
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from .packs import entries, write, FILES

REMOTE = "https://raw.githubusercontent.com/sz3333/Via/5daa1e46bb907a8167e29d86a473f8cf7cf7199f/lang/770/"
API = "Lorg/lidf1x/via/crh/Packs;"
CALLBACK = API[:-1] + "$Callback;"


def replace(file, anchor, replacement):
    data = file.read_text(encoding="utf-8")
    if data.count(anchor) != 1:
        raise ValueError(f"Cannot patch {file}: {anchor}")
    file.write_text(data.replace(anchor, replacement), encoding="utf-8")


def strip(res):
    # The unqualified table is Android's mandatory fallback. Make it Latin.
    for name in FILES:
        base = res / "values" / name
        localized = entries(res / "values-b+crh+Latn" / name)
        data = entries(base)
        data.update(localized)
        if name == "strings.xml":
            assert set(data) - set(localized) == {"da", "mn", "google_app_id", "am"}
            data["da"].text = "%1$s içün Google Play hızmetlerinde hata oldı. Tekrar deñeñiz."
            cyrillic = res / "values-b+crh+Cyrl" / name
            cy = entries(cyrillic)
            cy["da"] = data["da"]
            write(base, data)
            cy["da"].text = "%1$s ичюн Google Play хызметлеринде хата олды. Текрар денъенъиз."
            write(cyrillic, cy)
        else:
            write(base, data)
    for directory in res.glob("values-*"):
        if re.fullmatch(r"values-(?:[a-z]{2,3}(?:-r[A-Z]{2})?|b\+sr\+Latn)", directory.name):
            for name in FILES:
                (directory / name).unlink(missing_ok=True)
    (res / "xml/d.xml").write_text("""<?xml version="1.0" encoding="utf-8"?>
<locale-config xmlns:android="http://schemas.android.com/apk/res/android">
    <locale android:name="crh-Latn"/>
    <locale android:name="crh-Cyrl"/>
</locale-config>
""", encoding="utf-8")


def integrate(work):
    replace(work / "apktool.yml", "versionCode: 20261222", "versionCode: 20261223")
    replace(work / "apktool.yml", "versionName: 7.7.0", "versionName: 7.7.0-crh.2")
    strip(work / "res")
    registry = [REMOTE]
    for pack in sorted(Path("lang/770").glob("*.pack")):
        checksum = hashlib.sha256(gzip.decompress(pack.read_bytes())).hexdigest()
        registry.append(pack.stem + " " + checksum)
    if len(registry) != 39:
        raise ValueError("Expected all 38 language packs")
    (work / "assets/crh-packs.txt").write_text("\n".join(registry) + "\n", encoding="ascii")
    smali = work / "smali"
    app = smali / "mark/via/BrowserApp.smali"
    anchor = "    invoke-super {p0}, Landroid/app/Application;->onCreate()V"
    replace(app, anchor, anchor + "\n    invoke-static {p0}, " + API + "->init(Landroid/content/Context;)V")
    for screen in ("Shell", "CustomTab"):
        path = smali / ("mark/via/" + screen + ".smali")
        anchor = "    invoke-super {p0, p1}, Landroid/app/Activity;->attachBaseContext(Landroid/content/Context;)V"
        data = path.read_text(encoding="utf-8")
        method = data.split(" attachBaseContext(Landroid/content/Context;)V")[1].split(".end method")[0]
        if method.count(anchor) != 2 or "->G0()Ljava/lang/String;" not in method:
            raise ValueError(screen)
        replace(path, method, method.replace(anchor, "    invoke-static {p1, v0}, " + API +
                "->attach(Landroid/content/Context;Ljava/lang/String;)V\n" + anchor, 1))
    prefs = smali / "o82.smali"
    getter = prefs.read_text(encoding="utf-8").split(".method public G0()Ljava/lang/String;")[1].split(".end method")[0]
    replace(prefs, getter, getter.replace("    return-object v0", "    invoke-static {v0}, " + API +
            "->active(Ljava/lang/String;)Ljava/lang/String;\n    move-result-object v0\n    return-object v0"))
    settings = smali / "t91.smali"
    method = settings.read_text(encoding="utf-8").split(".method public final k4(")[1].split(".end method")[0]
    keyset = "    invoke-interface {v0}, Ljava/util/Map;->keySet()Ljava/util/Set;"
    selection = "    invoke-static {v6}, Ljava/util/Arrays;->sort([Ljava/lang/Object;)V"
    if method.count(keyset) != 1 or method.count(selection) != 1:
        raise ValueError("Unknown language picker")
    replace(settings, method, method.replace(keyset, "    invoke-static {v0}, " + API +
            "->label(Ljava/util/Map;)V\n" + keyset).replace(selection,
            "    invoke-static {v6}, " + API + "->order([Ljava/lang/String;)V"))
    listener = smali / "t81.smali"
    marker = ".implements Lcom/tuyafeng/support/dialog/a$a;"
    replace(listener, marker, marker + "\n.implements " + CALLBACK)
    original = ".method public final a(Landroid/view/View;IJ)V"
    bridge = original + """
    .locals 2
    iget-object v0, p0, Lt81;->a:Lt91;
    invoke-virtual {v0}, Landroidx/fragment/app/Fragment;->v0()Landroid/content/Context;
    move-result-object v0
    iget-object v1, p0, Lt81;->c:[Ljava/lang/String;
    aget-object v1, v1, p2
    invoke-static {v0, v1, p2, p0}, """ + API + "->choose(Landroid/content/Context;Ljava/lang/String;I" + CALLBACK + """)V
    return-void
.end method

.method public final apply(I)V
    .locals 3
    const/4 v0, 0x0
    const-wide/16 v1, 0x0
    invoke-direct {p0, v0, p1, v1, v2}, Lt81;->selected(Landroid/view/View;IJ)V
    return-void
.end method

.method private selected(Landroid/view/View;IJ)V"""
    replace(listener, original, bridge)
    with TemporaryDirectory() as d:
        tmp = Path(d)
        subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-source", "8",
                        "-target", "8", "-cp", "android.jar", "-d", tmp, "custom/Packs.java"], check=True)
        subprocess.run(["java", "-cp", "r8-8.3.8.jar", "com.android.tools.r8.D8", "--lib",
                        "android.jar", "--min-api", "21", "--output", tmp, *tmp.rglob("*.class")], check=True)
        (work / "classes2.dex").write_bytes((tmp / "classes.dex").read_bytes())
