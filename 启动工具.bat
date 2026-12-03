@echo off
chcp 65001 >nul
title 微信收藏语音导出工具
cd /d "%~dp0"

echo.
echo  ============================================
echo    微信 4.0 收藏语音导出工具
echo  ============================================
echo.

rem ---- 检测 Python ----
set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
  where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
  echo [错误] 未检测到 Python。
  echo 请先安装 Python 3.9 或更高版本，然后重新运行本脚本。
  echo 下载地址：https://www.python.org/downloads/
  echo （安装时请勾选 Add Python to PATH）
  pause
  exit /b
)

rem ---- 首次运行：创建环境并安装依赖 ----
if not exist ".venv\Scripts\python.exe" (
  echo [首次运行] 正在创建 Python 环境并安装依赖，请稍候（需联网，约 1-3 分钟）...
  %PYCMD% -m venv .venv
  if errorlevel 1 (
    echo [错误] 创建 Python 环境失败，请检查 Python 安装。
    pause
    exit /b
  )
  .venv\Scripts\python.exe -m pip install --upgrade pip -q
  .venv\Scripts\python.exe -m pip install pilk frida pycryptodome numpy -q
  if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络后重试。
    pause
    exit /b
  )
  echo 环境准备完成！
)

rem ---- 运行工具 ----
.venv\Scripts\python.exe exporter.py
pause
