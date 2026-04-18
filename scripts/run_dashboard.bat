@echo off
chcp 65001 > nul
cd /d "%~dp0.."

REM venv 가 있으면 활성화, 없으면 시스템 Python 사용
if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

echo.
echo 🎯 Price Tracker 대시보드 시작 중...
echo    브라우저가 자동으로 열리지 않으면 http://localhost:8501 접속
echo.

python -X utf8 -m streamlit run app/main.py
