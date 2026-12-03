@echo off
chcp 65001 >nul
setlocal

echo ================================================
echo   火丰微信语音导出工具 - 一键打包
echo ================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 创建虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo 未找到 Python，请先安装 Python 3.10 以上版本并勾选 Add to PATH。
        pause
        exit /b 1
    )
) else (
    echo [1/3] 虚拟环境已存在，跳过创建。
)

echo [2/3] 安装依赖...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查网络。
    pause
    exit /b 1
)

echo [3/3] 开始打包，约需 1-3 分钟...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed ^
  --name "火丰微信语音导出工具" ^
  --icon "app.ico" ^
  --add-data "app.ico;." ^
  --add-data "logo_40.png;." ^
  --collect-all frida --collect-all pilk ^
  --hidden-import zstandard ^
  gui.py

if errorlevel 1 (
    echo 打包失败，请查看上面的错误信息。
    pause
    exit /b 1
)

echo.
echo 打包完成：dist\火丰微信语音导出工具.exe
pause
