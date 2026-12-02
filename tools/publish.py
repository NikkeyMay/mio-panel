# -*- coding: utf-8 -*-
"""用一个临时 token 推送（token 不落盘、不进 git config）。

用法（PowerShell）：
    $env:GITHUB_TOKEN = 'github_pat_xxx'
    python tools/publish.py NikkeyMay/mio-panel
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git(*args: str, auth: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", *args]
    if auth:
        cmd = ["git", "-c", "http.extraHeader=" + auth, *args]
    return subprocess.run(cmd, cwd=ROOT, check=check, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def api(path: str, token: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload else None
    req = urllib.request.Request(
        "https://api.github.com" + path, data=data, method=method,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json",
                 "User-Agent": "mio-publisher"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "{}")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not token:
        print("缺少 GITHUB_TOKEN")
        return 2
    if not repo or "/" not in repo:
        print("用法：python tools/publish.py <owner>/<repo>")
        return 2

    me = api("/user", token)
    print("身份:", me.get("login"))
    try:
        info = api("/repos/" + repo, token)
        print("仓库:", info.get("full_name"), "private=", info.get("private"))
    except Exception:
        print("仓库不存在，尝试创建…")
        payload = {"name": repo.split("/")[1],
                   "description": "澪 · 可自己长大的桌面伴侣面板",
                   "private": False}
        created = api("/user/repos", token, "POST", payload)
        print("已创建:", created.get("html_url"))

    auth = "AUTHORIZATION: basic " + base64.b64encode(
        ("x-access-token:" + token).encode()).decode()

    git("remote", "remove", "origin", check=False)
    git("remote", "add", "origin", "https://github.com/%s.git" % repo)
    print(git("push", "-u", "origin", "HEAD:main", auth=auth, check=False).stderr.strip())

    # 生成 release（如果本地有 zip）
    zip_path = ROOT / "dist" / "Mio-win64.zip"
    if zip_path.exists():
        tag = "v" + __import__("time").strftime("%Y%m%d-%H%M")
        git("tag", tag, check=False)
        git("push", "origin", tag, auth=auth, check=False)
        rel = api("/repos/%s/releases" % repo, token, "POST",
                  {"tag_name": tag, "name": "澪 " + tag, "draft": False,
                   "prerelease": False,
                   "body": "Windows 免安装版，下载 Mio-win64.zip 解压后双击 Mio.exe。"})
        print("Release:", rel.get("html_url"))

        upload_url = (rel.get("upload_url") or "").split("{")[0]
        if upload_url:
            data = zip_path.read_bytes()
            req = urllib.request.Request(
                upload_url + "?name=Mio-win64.zip", data=data, method="POST",
                headers={"Authorization": "Bearer " + token,
                         "Accept": "application/vnd.github+json",
                         "Content-Type": "application/zip",
                         "Content-Length": str(len(data)),
                         "User-Agent": "mio-publisher"})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    asset = json.loads(r.read().decode() or "{}")
                print("已上传:", asset.get("browser_download_url"))
            except Exception as exc:  # noqa: BLE001
                print("上传失败（可手动传）:", exc)
    else:
        print("没有 dist/Mio-win64.zip，跳过 release 资源")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
