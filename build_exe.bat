@echo off
chcp 1251 > nul

echo ==================================================
echo   Сборка giper.fm TK_Scanner
echo ==================================================
echo   [1] Windows 10 / 11 (современный Python - TK_Scanner.exe)
echo   [2] Windows 7 / 8 / 8.1 (Python 3.8 - TK_Scanner_Win7.exe)
echo ==================================================
set "TARGET_CHOICE=1"
set /p TARGET_CHOICE="Выберите целевую ОС (1 или 2, по умолчанию 1): "

if "%TARGET_CHOICE%"=="2" goto :TargetWin7

:TargetWin10
set "PY_CMD=python"
set "OUT_NAME=TK_Scanner"
set "REQ_FILE=requirements.txt"
set "TARGET_LABEL=Windows 10 / 11 - текущий Python"
goto :CheckPython

:TargetWin7
set "PY_CMD=py -3.8"
set "OUT_NAME=TK_Scanner_Win7"
set "REQ_FILE=requirements-win7.txt"
set "TARGET_LABEL=Windows 7 / 8 / 8.1 - Python 3.8"
goto :CheckPython

:CheckPython
echo.
echo Выбрано: %TARGET_LABEL%

%PY_CMD% --version > nul 2>&1
if errorlevel 1 goto :ErrNoPython

%PY_CMD% -c "import tkinter" > nul 2>&1
if errorlevel 1 goto :ErrNoTkinter

echo.
echo Начинаю установку библиотек и сборку %OUT_NAME%.exe...
echo.

call :RunWithSingleLine "[1/2] Установка зависимостей..." "%PY_CMD% -m pip install -r %REQ_FILE%"
call :RunWithSingleLine "[2/2] Сборка %OUT_NAME%.exe..." "%PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --icon assets\icon.ico --add-data assets;assets --add-data sounds;sounds --name %OUT_NAME% app.py"

echo.
echo Готово! EXE находится в папке dist\%OUT_NAME%.exe
pause
exit /b 0

:ErrNoPython
echo [ОШИБКА] Интерпретатор "%PY_CMD%" не найден!
if "%TARGET_CHOICE%"=="2" echo Установите Python 3.8.10 x64 с python.org (с галочкой py launcher).
pause
exit /b 1

:ErrNoTkinter
echo [ОШИБКА] В "%PY_CMD%" отсутствует модуль tkinter!
echo Запустите установщик выбранного Python - Modify - отметьте "tcl/tk and IDLE".
pause
exit /b 1

:RunWithSingleLine
powershell -NoProfile -Command ^
  "$prefix = '%~1'; " ^
  "$w = [Console]::WindowWidth - 1; " ^
  "if ($w -lt 20) { $w = 80 }; " ^
  "Write-Host -NoNewline $prefix; " ^
  "& cmd /c '%~2 2>&1' | ForEach-Object { " ^
    "$clean = ($_.ToString() -replace '[\r\n\t]+', ' ').Trim(); " ^
    "if ($clean.Length -gt 0) { " ^
      "$line = \"$prefix $clean\"; " ^
      "if ($line.Length -gt $w) { $line = $line.Substring(0, $w - 3) + '...' }; " ^
      "Write-Host -NoNewline (\"`r\" + $line.PadRight($w)); " ^
    "} " ^
  "}; " ^
  "Write-Host (\"`r\" + ($prefix + ' Готово!').PadRight($w))"
exit /b
