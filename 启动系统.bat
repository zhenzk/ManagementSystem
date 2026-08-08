@echo off
chcp 65001 >nul
cd /d %~dp0

REM 使用 WorkBuddy 管理的虚拟环境（已含 psycopg2 / waitress / flask 等全部依赖）
set "PY=C:\Users\l\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
if not exist "%PY%" (
  echo 未找到虚拟环境：%PY%
  echo 请确认 WorkBuddy 运行时已安装，或手动修改本文件中的 PY 路径。
  pause
  exit /b 1
)

echo 正在检查并安装依赖（首次较慢，含 Waitress 生产服务器）...
"%PY%" -m pip install -r requirements.txt -q
if errorlevel 1 (
  echo 依赖安装失败，请确认本机已安装 Python 3.10+ 并已加入 PATH。
  pause
  exit /b 1
)
echo 启动数字化需求管理系统（生产模式，自动打开浏览器）...
"%PY%" launch.py
pause
