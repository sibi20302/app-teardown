"""Called by android_decompile.sh: copy the APK bundle's text assets (remote-config defaults, ad-unit maps, bundled JS/HTML that
jadx --no-res leaves out) into <out>/assets/<apk>/ and write <out>/meta.json. Reads the zip as data; nothing in it is executed.
Usage: python3 -I android_assets.py <apk|xapk> <out_dir> <package> <java_file_count>"""
import hashlib, io, json, os, sys, time, zipfile

EXT = (".json", ".xml", ".txt", ".js", ".html", ".htm", ".properties", ".cfg", ".conf", ".yaml", ".yml", ".csv")


def main(src, out, pkg, njava):
    raw = open(src, "rb").read(); top = zipfile.ZipFile(io.BytesIO(raw))
    meta = {"package": pkg, "file": os.path.basename(src), "sha256": hashlib.sha256(raw).hexdigest(), "java_files": int(njava),
            "decompiled_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "assets": 0}
    if "manifest.json" in top.namelist():  # XAPK metadata carries the store version
        m = json.loads(top.read("manifest.json"))
        meta.update(version_name=m.get("version_name"), version_code=m.get("version_code"), name=m.get("name"))

    def take(z, label):
        for i in z.infolist():
            n = i.filename
            if n.endswith(".apk"):
                take(zipfile.ZipFile(io.BytesIO(z.read(n))), os.path.basename(n)[:-4]); continue
            if (n.startswith("assets/") or n.startswith("res/raw/")) and n.lower().endswith(EXT) and i.file_size < 2_000_000 and ".." not in n:
                p = os.path.join(out, "assets", label, n); os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "wb").write(z.read(n)); meta["assets"] += 1

    take(top, "base" if src.endswith(".apk") else "xapk")
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=1)
    return meta


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:5])))
