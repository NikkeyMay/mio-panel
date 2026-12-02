# -*- coding: utf-8 -*-
"""打包澪为 exe（onedir，资源外置，方便朋友加模型/插件）。"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
WORK = DIST / "Mio"


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main() -> int:
    for p in (BUILD, DIST / "Mio"):
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)

    run([
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir",
        "--name", "Mio",
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        "--add-data", str(ROOT / "ui") + ";ui",
        "--icon", str(ROOT / "ui" / "icon.ico"),
        "--add-data", str(ROOT / "config" / "components.json") + ";config",
        "--hidden-import", "websockets",
        "--hidden-import", "websockets.legacy",
        "--hidden-import", "websockets.legacy.server",
        "--hidden-import", "certifi",
        "--hidden-import", "pystray",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "PIL.Image",
        "--collect-submodules", "pystray",
        "--collect-all", "edge_tts",
        "--hidden-import", "aiohttp",
        "--hidden-import", "tabulate",
        "--collect-submodules", "mio_core",
        str(ROOT / "server.py"),
    ])

    # 资源外置：assets 拷到 exe 旁边（模型、插件、组件目录结构）
    assets_src = ROOT / "assets"
    assets_dst = WORK / "assets"
    if assets_dst.exists():
        shutil.rmtree(assets_dst, ignore_errors=True)
    shutil.copytree(assets_src, assets_dst,
                    ignore=shutil.ignore_patterns("components", "plugins", "*.log"))

    # config 外置一份，方便朋友自己加组件
    cfg = WORK / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "config" / "components.json", cfg / "components.json")

    (WORK / "state").mkdir(exist_ok=True)

    # 说明文件
    (WORK / "使用说明.txt").write_text(
        "澪 · 使用说明\n"
        "===============\n\n"
        "1. 双击 Mio.exe，会弹出终端并自动打开浏览器\n"
        "2. 第一次：点「管理员」设一个 PIN\n"
        "3. 点「设置」填接口地址和 API Key\n"
        "4. 需要语音/看图/画图：点「组件」按需下载\n\n"
        "当前模型\n"
        "--------\n"
        "assets\\models\\mio 是作者授权的私用模型，"
        "仅限作者授权的朋友使用。\n"
        "换自己的模型：把文件夹放进 assets\\models\\，"
        "里面有 *.model3.json 或 model3.json 即可。\n\n"
        "数据位置\n"
        "--------\n"
        "state\\  记住的对话、PIN、设置、日志\n"
        "assets\\components\\  下载的组件\n\n"
        "卸载：整个文件夹删掉即可。\n",
        encoding="utf-8")

    total = sum(f.stat().st_size for f in WORK.rglob("*") if f.is_file())
    print("\n完成：%s" % WORK)
    print("大小：%.1f MB" % (total / 1024 / 1024))
    print("入口：%s" % (WORK / "Mio.exe"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
