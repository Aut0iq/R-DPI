import io
for path, subs in [
    (r"F:\Proto\Cargo.toml", [("version = \"0.4.1\"", "version = \"0.4.2\"")]),
    (r"F:\Proto\android\app\build.gradle.kts", [("versionCode = 11", "versionCode = 12"), ("versionName = \"0.4.1\"", "versionName = \"0.4.2\"")]),
]:
    txt = io.open(path, encoding="utf-8").read()
    for old, new in subs:
        assert old in txt, (path, old)
        txt = txt.replace(old, new, 1)
    io.open(path, "w", encoding="utf-8", newline="").write(txt)
    print("ok", path)
