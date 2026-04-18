Set WshShell = CreateObject("WScript.Shell")
WshShell.Run "cmd /c cd /d ""C:\Users\lkh07\Desktop\클로드작업\가격트래커"" && python -X utf8 -m streamlit run app/main.py", 0, False
