@echo off
chcp 1251 > nul

set "PY_CMD=python"
py -3.8 --version > nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3.8"
    echo [INFO] Найден Python 3.8 — сборка будет совместима с Windows 7/8/10/11.
) else (
    echo [WARN] Python 3.8 не найден, используется текущий python.
    echo [WARN] Для запуска EXE на Windows 7 установите Python 3.8.10.
)

set "START_MSG=Начинаю установку библиотек и сборку проекта. Пожалуйста, подождите..."
set "STEP1_MSG=[1/2] Установка зависимостей..."
set "STEP2_MSG=[2/2] Сборка EXE-файла..."
set "DONE_MSG=Готово! EXE находится в папке dist\TK_Scanner.exe"

echo %START_MSG%
echo.

call :RunWithSingleLine "%STEP1_MSG%" "%PY_CMD% -m pip install -r requirements.txt"
call :RunWithSingleLine "%STEP2_MSG%" "%PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --icon assets\icon.ico --add-data assets;assets --add-data sounds;sounds --name TK_Scanner app.py"

echo.
echo %DONE_MSG%
pause
exit /b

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
