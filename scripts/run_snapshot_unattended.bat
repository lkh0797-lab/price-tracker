@echo off
REM 무인 실행용 — pause 없음. Windows 작업 스케줄러에서 이 파일을 호출하세요.
REM 사용자 수동 실행은 run_snapshot.bat 쓰세요.

chcp 65001 > nul
cd /d "%~dp0.."

if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

python -X utf8 -m scripts.daily_snapshot
exit /b %ERRORLEVEL%
