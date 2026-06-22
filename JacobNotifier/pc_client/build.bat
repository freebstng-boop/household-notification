@echo off
echo Installing PyInstaller...
python -m pip install pyinstaller --quiet

echo.
echo Building JacobNotifier.exe...
pyinstaller ^
  --onefile ^
  --windowed ^
  --name JacobNotifier ^
  --hidden-import pystray._win32 ^
  client.py

echo.
if exist dist\JacobNotifier.exe (
    echo SUCCESS: dist\JacobNotifier.exe is ready.
) else (
    echo FAILED: Check the output above for errors.
)
pause
