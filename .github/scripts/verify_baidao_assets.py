# -*- coding: utf-8 -*-
"""在 GitHub runner 内校验百道定制是否真正进入二进制（权威校验）。

两类来源：
1) Release 资产（deb/apk 可直接解包）
2) 构建产物 artifact（Windows 的 librustdesk.dll、macOS 的 dylib、Android 的 .so
   在 artifact 里是未压缩的，可绕过 NSIS/安装包压缩直接扫描）

用法：python3 verify_baidao_assets.py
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
    "no_startup_check": b"startup update check disabled",
    "no_auto_update": b"update check disabled",
}
PW = {"default_pw": b"Rectrl#1109"}
TITLE_CN = "\u676d\u5dde\u767e\u9053\u6b22\u8fce\u60a8".encode("utf-8")
TITLE_SOS = "\u676d\u5dde\u767e\u9053 SOS\u7248".encode("utf-8")
OLD = {"old_server": b"rs-ny.rustdesk.com"}
NOT_CN = {"no_sos_title": TITLE_SOS}

# (label, kind, ref, expect, optional)
CASES = [
    # Linux 发行包（完整桌面二进制）
    ("custom/deb", "release", ("baidao-custom", "rustdesk-1.5.5-x86_64.deb"),
     dict(COMMON, **PW, title_cn=TITLE_CN), {}),
    ("sos/deb", "release", ("baidao-custom-sos", "rustdesk-1.5.5-x86_64.deb"),
     dict(COMMON, **PW, title_sos=TITLE_SOS), {}),
    # Android 安装包（desktop-only 的默认密码不在其中，故列为 optional）
    ("custom/apk", "release", ("baidao-custom", "rustdesk-1.5.5-x86_64.apk"),
     dict(COMMON, title_cn=TITLE_CN), dict(**PW)),
    ("sos/apk", "release", ("baidao-custom-sos", "rustdesk-1.5.5-aarch64.apk"),
     dict(COMMON, title_sos=TITLE_SOS), dict(**PW)),
    # Windows 未签名二进制（artifact 内为未压缩 dll）
    ("custom/win-x64-dll", "artifact", 16512668364,
     dict(COMMON, **PW, title_cn=TITLE_CN), {}),
    ("custom/win-x86-dll", "artifact", 16511996918,
     dict(COMMON, **PW, title_cn=TITLE_CN), {}),
    ("sos/win-x64-dll", "artifact", 16532157781,
     dict(COMMON, **PW, title_sos=TITLE_SOS), {}),
    ("sos/win-arm64-dll", "artifact", 16535247298,
     dict(COMMON, **PW, title_sos=TITLE_SOS), {}),
    # macOS dylib
    ("sos/macos-dylib", "artifact", 16537161641,
     dict(COMMON, **PW, title_sos=TITLE_SOS), {}),
    # macOS dmg（7z 解镜像）
    ("sos/macos-dmg", "release", ("baidao-custom-sos", "rustdesk-1.5.5-x86_64.dmg"),
     dict(COMMON, **PW, title_sos=TITLE_SOS), {}),
    ("custom/macos-dmg", "release", ("baidao-custom", "rustdesk-1.5.5-x86_64.dmg"),
     dict(COMMON, **PW, title_cn=TITLE_CN), {}),
    # Android .so（直接是库文件）
    ("sos/android-aarch64-so", "artifact", 16532760421,
     dict(COMMON, title_sos=TITLE_SOS), dict(**PW)),
]
RESULTS = []


class _StripAuth(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new:
            for h in ("Authorization", "Accept", "User-Agent", "Content-Type"):
                new.remove_header(h)
        return new


_OPENER = urllib.request.build_opener(_StripAuth)


def api(path, accept="application/vnd.github+json", raw=False):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": "Bearer " + TOKEN, "User-Agent": "wb", "Accept": accept})
    with _OPENER.open(req, timeout=600) as r:
        b = r.read()
    return b if raw else json.loads(b or b"{}")


def fetch_release(tag, name, dest):
    rel = api(f"/repos/{REPO}/releases/tags/{tag}")
    asset = next(a for a in rel["assets"] if a["name"] == name)
    data = api(f"/repos/{REPO}/releases/assets/{asset['id']}", "application/octet-stream", raw=True)
    open(dest, "wb").write(data)
    return len(data)


def fetch_artifact(aid, dest):
    data = api(f"/repos/{REPO}/actions/artifacts/{aid}/zip", "application/vnd.github+json", raw=True)
    open(dest, "wb").write(data)
    return len(data)


def _7z_extract(path, tmp):
    out = []
    try:
        r = subprocess.run(["7z", "x", "-y", f"-o{tmp}", path],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("   7z failed:", (r.stdout + r.stderr).strip().splitlines()[-1][:140], flush=True)
            return out
    except FileNotFoundError:
        print("   7z missing", flush=True)
        return out
    for root, _, files in os.walk(tmp):
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                if os.path.islink(fp) or not os.path.isfile(fp):
                    continue
                if os.path.getsize(fp) > 150 * 1024 * 1024:
                    continue
                with open(fp, "rb") as f:
                    out.append((os.path.relpath(fp, tmp), f.read()))
            except Exception:
                continue
    return out


def collect(path):
    """把压缩包展开成 (name, bytes)，zip 递归一层；deb 手动解 ar；dmg 用 7z。"""
    out = []
    low = path.lower()
    if low.endswith(".dmg"):
        return _7z_extract(path, tempfile.mkdtemp())
    if low.endswith((".zip", ".apk")):
        with zipfile.ZipFile(path) as z:
            for e in z.infolist():
                if e.is_dir():
                    continue
                try:
                    data = z.read(e)
                except Exception:
                    continue
                if e.filename.lower().endswith((".zip", ".apk")):
                    try:
                        with zipfile.ZipFile(io.BytesIO(data)) as z2:
                            for e2 in z2.infolist():
                                try:
                                    out.append((e.filename + "!" + e2.filename, z2.read(e2)))
                                except Exception:
                                    pass
                    except Exception:
                        out.append((e.filename, data))
                else:
                    out.append((e.filename, data))
        return out
    if low.endswith(".deb"):
        data = open(path, "rb").read()
        pos, n = 8, len(data)
        while pos < n:
            hdr = data[pos:pos + 60]
            if len(hdr) < 60:
                break
            nm = hdr[0:16].decode("ascii", "replace").strip().rstrip("/")
            size = int((hdr[48:58].decode("ascii", "replace").strip() or "0"))
            body = data[pos + 60:pos + 60 + size]
            pos += 60 + size + (size % 2)
            if not nm.startswith("data.tar"):
                continue
            raw = None
            if nm.endswith(".xz"):
                raw = lzma.decompress(body)
            elif nm.endswith(".gz"):
                import gzip
                raw = gzip.decompress(body)
            elif nm.endswith(".zst"):
                raw = subprocess.run(["zstd", "-dc"], input=body, capture_output=True).stdout
            if not raw:
                continue
            t = tarfile.open(fileobj=io.BytesIO(raw), mode="r:")
            for m in t.getmembers():
                if m.isfile() and 0 < m.size < 80 * 1024 * 1024:
                    out.append((nm + ":" + m.name, t.extractfile(m).read()))
        return out
    out.append((os.path.basename(path), open(path, "rb").read()))
    return out


def run_case(label, kind, ref, expect, optional):
    print(f"\n=== {label} ===", flush=True)
    tmp = tempfile.mkdtemp()
    try:
        if kind == "release":
            tag, name = ref
            dest = os.path.join(tmp, name)
            size = fetch_release(tag, name, dest)
        else:
            dest = os.path.join(tmp, f"artifact-{ref}.zip")
            size = fetch_artifact(ref, dest)
    except Exception as e:
        print("  FETCH FAILED:", type(e).__name__, str(e)[:140], flush=True)
        RESULTS.append((label, "ERROR"))
        return

    parts = collect(dest)
    total = sum(len(b) for _, b in parts)
    print(f"  fetched {size/1048576:.1f}MB -> {len(parts)} entries / {total/1048576:.1f}MB decompressed", flush=True)

    where = {}
    hits = {k: False for k in expect}
    opt = {k: False for k in optional}
    neg = {k: False for k in OLD}
    # 主控版不应含 SOS 标题，用于反向确认分支来源
    neg_sos_src = NOT_CN if label.startswith("custom/") else {}
    neg_sos = {}
    for nm, b in parts:
        for k, v in expect.items():
            if not hits[k] and v in b:
                hits[k] = True
                where[k] = nm
        for k, v in optional.items():
            if not opt[k] and v in b:
                opt[k] = True
        for k, v in OLD.items():
            if v in b:
                neg[k] = True
        for k, v in neg_sos_src.items():
            if v in b and k not in neg_sos:
                neg_sos[k] = nm

    ok = True
    for k in expect:
        s = "YES" if hits[k] else "MISSING"
        if not hits[k]:
            ok = False
        loc = ("  <- " + where[k][:70]) if hits[k] else ""
        print(f"    {k:18s} {s}{loc}", flush=True)
    for k in optional:
        print(f"    {k:18s} {'YES' if opt[k] else 'n/a'}", flush=True)
    for k in OLD:
        bad = neg[k]
        if bad:
            ok = False
        print(f"    {k:18s} {'PRESENT(bad)' if bad else 'absent(good)'}", flush=True)
    for k in neg_sos_src:
        loc = neg_sos.get(k, "")
        print(f"    {k:18s} {'INFO present in ' + loc[:60] if loc else 'absent'}", flush=True)
    print(f"  VERDICT: {'PASS' if ok else 'FAIL'}", flush=True)
    RESULTS.append((label, "PASS" if ok else "FAIL"))


def main():
    for label, kind, ref, expect, optional in CASES:
        run_case(label, kind, ref, expect, optional)
    print("\n=== SUMMARY ===", flush=True)
    for label, st in RESULTS:
        print(f"  {label:24s} {st}", flush=True)
    bad = [r for r in RESULTS if r[1] != "PASS"]
    if bad:
        print(f"\n{len(bad)} case(s) failed", flush=True)
        sys.exit(1)
    print("\nALL CASES PASS", flush=True)


if __name__ == "__main__":
    main()
