@echo off
cd /d "%~dp0"
echo Installing needed parts (first time takes a few minutes)...
python -m pip install -r requirements.txt
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  > "%USERPROFILE%\.streamlit\credentials.toml" echo [general]
  >> "%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)
echo.
echo Starting the dashboard. Your browser will open. Keep this black window open.
python -m streamlit run app.py
pause
