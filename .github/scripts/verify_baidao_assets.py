# -*- coding: utf-8 -*-
"""在 GitHub runner 内下载 release 资产并扫描定制标记（权威二进制校验）。

用法：python3 verify_baidao_assets.py
仓库为 private 时使用 GITHUB_TOKEN 走 API 下载，public 时走 release URL。
"""
import io
import json
import lzma
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
import zipfile

REPO = os.environ.get("GITHUB_REPOSITORY", "hzllxj/rustdesk-baidao")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

COMMON = {
    "new_server": b"wf.zonespace.dpdns.org",
    "pubkey": b"PZJirHNjsTBQZXeTwYjuWrgaHQnJAzbpBEH+e+mBnkU=",
    "default_pw": b"Rectrl#1109",
    "no_startup_check": b"startup update check disabled",
    "no_auto_update": b"update check disabled",
}
MUST = {
    "baidao-custom": dict(COMMON, title_cn="\u676d\u5dde\u767e\u9053\u6b22\u8fce\u60a8".encode("utf-8")),
    "baidao-custom-sos": dict(COMMON, title_sos="\u676d\u5dde\u767e\u9053 SOS\u7248".encode("utf-8")),
}
MUST_NOT = {"old_server": b"rs-ny.rustdesk.com"}

ASSETS = [
    ("baidao-custom", "rustdesk-1.5.5-x86_64.apk"),
    ("baidao-custom", "rustdesk-1.5.5-x86_64.deb"),
    ("baidao-custom", "rustdesk-1.5.5-x86_64.exe"),
    ("baidao-custom-sos", "rustdesk-1.5.5-aarch64.apk"),
    ("baidao-custom-sos", "rustdesk-1.5.5-x86_64.deb"),
    ("baidao-custom-sos", "rustdesk-1.5.5-x86-sciter.exe"),
]


def download(tag, name, dest):
    if TOKEN:
        api = f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"
        req = urllib.request.Request(api, headers={
            "Authorization": "Bearer " + TOKEN, "User-Agent": "wb",
            "Accept": "application/vnd.github+json"})
        rel = json.loads(urllib.request.urlopen(req, timeout=120).read())
        asset = next(a for a in rel["assets"] if a["name"] == name)
        url = f"https://api.github.com/repos/{REPO}/releases/assets/{asset['id']}"
        req = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + TOKEN, "User-Agent": "wb",
            "Accept": "application/octet-stream"})
    else:
        url = f"https://github.com/{REPO}/releases/download/{tag}/{urllib.parse.quote(name)}"
        req = urllib.request.Request(url, headers={"User-Agent": "wb"})
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    return os.path.getsize(dest)


def blobs_from_zip(path):
    out = []
    with zipfile.ZipFile(path) as z:
        for e in z.infolist():
            try:
                out.append((e.filename, z.read(e)))
            except Exception:
                pass
    return out


def blobs_from_deb(path):
    """apt 环境无 dpkg-deb 时用 ar + tar 手工解，兼容 xz/zst/gz。"""
    out = []
    try:
        with open(path, "rb") as f:
            data = f.read()
        pos, n = 8, len(data)
        while pos < n:
            hdr = data[pos:pos + 60]
            if len(hdr) < 60:
                break
            name = hdr[0:16].decode("ascii", "replace").strip().rstrip("/")
            size = int((hdr[48:58].decode("ascii", "replace").strip() or "0"))
            body = data[pos + 60:pos + 60 + size]
            pos += 60 + size + (size % 2)
            if not name.startswith("data.tar"):
                continue
            raw = None
            if name.endswith(".xz"):
                raw = lzma.decompress(body)
            elif name.endswith(".gz"):
                import gzip
                raw = gzip.decompress(body)
            elif name.endswith(".zst"):
                raw = subprocess.run(["zstd", "-dc"], input=body,
                                     capture_output=True).stdout
            if not raw:
                continue
            t = tarfile.open(fileobj=io.BytesIO(raw), mode="r:")
            for m in t.getmembers():
                if m.isfile() and 0 < m.size < 60 * 1024 * 1024:
                    out.append((name + ":" + m.name, t.extractfile(m).read()))
    except Exception as e:
        print("   deb extract error:", repr(e)[:150])
    return out


def blobs_from_7z(path):
    """NSIS exe / dmg 用 7z 解包后扫描（7z 缺失则退回原始字节扫描）。"""
    out = []
    tmp = tempfile.mkdtemp()
    try:
        r = subprocess.run(["7z", "x", "-y", f"-o{tmp}", path],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("   7z extract failed:", (r.stdout + r.stderr)[-200:].replace("\n", " ")[:180])
            return out
        for root, _, files in os.walk(tmp):
            for fn in files:
                fp = os.path.join(root, fn)
                if os.path.getsize(fp) > 120 * 1024 * 1024:
                    continue
                with open(fp, "rb") as f:
                    out.append((os.path.relpath(fp, tmp), f.read()))
    except FileNotFoundError:
        print("   7z not available")
    return out


def main():
    results = []
    for tag, name in ASSETS:
        print(f"\n=== {tag} / {name} ===", flush=True)
        tmp = tempfile.mkdtemp()
        dest = os.path.join(tmp, name)
        try:
            size = download(tag, name, dest)
        except Exception as e:
            print("  DOWNLOAD FAILED:", type(e).__name__, str(e)[:120], flush=True)
            results.append((tag, name, "ERROR"))
            continue
        print(f"  downloaded {size/1048576:.1f}MB", flush=True)

        low = name.lower()
        if low.endswith((".apk", ".zip")):
            parts = blobs_from_zip(dest)
        elif low.endswith(".deb"):
            parts = blobs_from_deb(dest)
        elif low.endswith((".exe", ".msi", ".dmg", ".rpm", ".appimage", ".flatpak")):
            parts = blobs_from_7z(dest) or [("raw", open(dest, "rb").read())]
        else:
            parts = [("raw", open(dest, "rb").read())]
        print(f"  entries scanned: {len(parts)}", flush=True)

        hits = {k: False for k in MUST[tag]}
        neg = {k: False for k in MUST_NOT}
        for _, b in parts:
            for k, v in MUST[tag].items():
                if not hits[k] and v in b:
                    hits[k] = True
            for k, v in MUST_NOT.items():
                if v in b:
                    neg[k] = True
        for k in MUST[tag]:
            print(f"    {k:18s} {'YES' if hits[k] else 'MISSING'}", flush=True)
        for k in MUST_NOT:
            print(f"    {k:18s} {'PRESENT(bad)' if neg[k] else 'absent(good)'}", flush=True)
        ok = all(hits.values()) and not any(neg.values())
        print(f"  VERDICT: {'PASS' if ok else 'FAIL'}", flush=True)
        results.append((tag, name, "PASS" if ok else "FAIL"))

    print("\n=== SUMMARY ===", flush=True)
    for tag, name, st in results:
        print(f"  {tag:18s} {name:34s} {st}", flush=True)
    bad = [r for r in results if r[2] != "PASS"]
    if bad:
        print(f"\n{len(bad)} asset(s) not verified", flush=True)
        sys.exit(1)
    print("\nALL ASSETS PASS", flush=True)


if __name__ == "__main__":
    main()
