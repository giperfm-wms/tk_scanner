@echo off
chcp 1251 > nul

set "START_MSG=Начинаю установку библиотек и сборку проекта. Пожалуйста, подождите..."
set "STEP1_MSG=[1/2] Установка зависимостей..."
set "STEP2_MSG=[2/2] Сборка EXE-файла..."
set "DONE_MSG=Готово! EXE находится в папке dist\TK_Scanner.exe"

echo %START_MSG%
echo.

echo %STEP1_MSG%
python -m pip install -r requirements.txt > nul 2>&1

echo %STEP2_MSG%
python -m PyInstaller --noconfirm --onefile --windowed --icon "assets\icon.ico" --add-data "assets;assets" --name "TK_Scanner" app.py > nul 2>&1

echo.
echo %DONE_MSG%
pause
