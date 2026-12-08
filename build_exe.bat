@echo off
pip install -r requirements.txt
pyinstaller --noconfirm --onefile --windowed --name "TK_Scanner" app.py
echo.
echo Готово! EXE находится в папке dist\TK_Scanner.exe
pause
