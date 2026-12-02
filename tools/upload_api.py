# -*- coding: utf-8 -*-
"""通过 GitHub API 推送整个仓库（绕开 github.com:443 不可达）。

用法：
    $env:GITHUB_TOKEN = '...'
    python tools/upload_api.py NikkeyMay/mio-panel
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"


def req(method: str, path: str, token: str, payload: dict | None = None,
        raw: bytes | None = None, ctype: str = "application/json") -> tuple[int, dict]:
    url = path if path.startswith("http") else API + path
    data = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
    r = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "Content-Type": ctype,
        "User-Agent": "mio-uploader",
    })
    try:
        with urllib.request.urlopen(r, timeout=180) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(body)
        except Exception:
            return exc.code, {"message": body[:300]}


def tracked_files() -> list[str]:
    # -z + quotepath=false：中文文件名保持原样，不被改成 \345\216\273 这种转义
    out = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files", "-z"],
                         cwd=ROOT, capture_output=True, check=True).stdout
    return [x for x in out.decode("utf-8").split("\0") if x.strip()]


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not token or "/" not in repo:
        print("用法：GITHUB_TOKEN=xxx python tools/upload_api.py owner/repo")
        return 2

    code, me = req("GET", "/user", token)
    print("身份:", me.get("login"), "| 状态", code)
    code, info = req("GET", "/repos/" + repo, token)
    print("仓库:", info.get("full_name"), "| 默认分支", info.get("default_branch"))

    files = tracked_files()
    print("待上传文件:", len(files))

    blobs: dict[str, str] = {}
    for i, rel in enumerate(files, 1):
        p = ROOT / rel
        data = base64.b64encode(p.read_bytes()).decode()
        code, out = req("POST", "/repos/%s/git/blobs" % repo, token,
                        {"content": data, "encoding": "base64"})
        if code not in (200, 201):
            print("失败:", rel, code, out.get("message"))
            return 1
        blobs[rel] = out["sha"]
        if i % 10 == 0 or i == len(files):
            print("  已上传 %d/%d" % (i, len(files)), flush=True)

    tree = [{"path": rel, "mode": "100644", "type": "blob", "sha": sha}
            for rel, sha in blobs.items()]
    code, out = req("POST", "/repos/%s/git/trees" % repo, token, {"tree": tree})
    if code not in (200, 201):
        print("建树失败:", code, out.get("message"))
        return 1
    tree_sha = out["sha"]

    # 有没有已存在的提交（远程可能已有 README）
    parent = None
    code, ref = req("GET", "/repos/%s/git/ref/heads/%s" % (repo, info.get("default_branch", "main")), token)
    if code == 200 and ref.get("object"):
        parent = ref["object"]["sha"]

    commit_payload = {
        "message": "澪 面板：Live2D + 记忆 + 语音 + 组件按需下载",
        "tree": tree_sha,
    }
    if parent:
        commit_payload["parents"] = [parent]
    code, commit = req("POST", "/repos/%s/git/commits" % repo, token, commit_payload)
    if code not in (200, 201):
        print("建提交失败:", code, commit.get("message"))
        return 1
    print("提交:", commit["sha"][:10])

    branch = info.get("default_branch") or "main"
    code, _ = req("PATCH", "/repos/%s/git/refs/heads/%s" % (repo, branch), token,
                  {"sha": commit["sha"], "force": True})
    if code not in (200, 201):
        code, _ = req("POST", "/repos/%s/git/refs" % repo, token,
                      {"ref": "refs/heads/" + branch, "sha": commit["sha"]})
    print("分支 %s 已更新，状态 %s" % (branch, code))

    # Release + 上传 zip
    zip_path = ROOT / "dist" / "Mio-win64.zip"
    if zip_path.exists():
        tag = "v" + time.strftime("%Y%m%d-%H%M")
        code, rel = req("POST", "/repos/%s/releases" % repo, token, {
            "tag_name": tag, "name": "澪 " + tag, "draft": False, "prerelease": False,
            "body": "Windows 免安装版：下载 Mio-win64.zip，解压后双击 Mio.exe。\n\n"
                    "第一次使用请先设 PIN，再在设置里填 API Key。",
        })
        if code not in (200, 201):
            print("建 Release 失败:", code, rel.get("message"))
        else:
            print("Release:", rel.get("html_url"))
            upload = (rel.get("upload_url") or "").split("{")[0]
            data = zip_path.read_bytes()
            code, asset = req("POST", upload + "?name=Mio-win64.zip", token, raw=data,
                              ctype="application/zip")
            if code in (200, 201):
                print("已上传:", asset.get("browser_download_url"))
            else:
                print("上传失败:", code, asset.get("message"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
