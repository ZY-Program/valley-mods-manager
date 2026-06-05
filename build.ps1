$ErrorActionPreference = "Stop"

$python = "python"

& $python -m PyInstaller `
  --clean `
  --onefile `
  --windowed `
  --name ValleyModsManager `
  --specpath build `
  --collect-all dearpygui `
  main.py

Write-Host "Built dist\ValleyModsManager.exe"
