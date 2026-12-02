@echo off
chcp 65001 >nul
title 澪
setlocal
cd /d "%~dp0"

set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe

"%PY%" server.py
if errorlevel 1 (
    echo.
    echo 启动失败。先运行「安装.bat」。
    pause
)
