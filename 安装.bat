@echo off
chcp 65001 >nul
title 澪 · 安装
setlocal
cd /d "%~dp0"

echo ============================================
echo   澪 · 安装（只装运行必需的小依赖）
echo ============================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo 没找到 Python。请先装 Python 3.10+ 并勾选 Add to PATH
    echo https://www.python.org/downloads/
    pause
    exit /b 1
)

python -c "import sys; print('Python', sys.version.split()[0])"

if not exist ".venv" (
    echo 创建虚拟环境 .venv …
    python -m venv .venv
)

echo 安装依赖 …
call ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
call ".venv\Scripts\python.exe" -m pip install -r requirements.txt

echo.
echo 安装完成。双击「启动澪.bat」开始。
echo 模型不在这里，第一次启动后到「组件」页按需下载。
pause
