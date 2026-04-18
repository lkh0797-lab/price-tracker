@echo off
chcp 65001 > nul
cd /d "%~dp0.."

REM venv 가 있으면 활성화, 없으면 시스템 Python 사용
if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

python -X utf8 -m scripts.daily_snapshot
set EXITCODE=%ERRORLEVEL%

if %EXITCODE% neq 0 (
    echo.
    echo [!] 스냅샷 중 실패한 종목이 있습니다. logs\ 폴더를 확인하세요.
)

pause
exit /b %EXITCODE%
