$ErrorActionPreference = "Stop"

function Invoke-Checked {
  param(
    [Parameter(Mandatory = $true)][string]$FilePath,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments
  )
  & $FilePath @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "Command failed with exit code $LASTEXITCODE`: $FilePath $($Arguments -join ' ')"
  }
}

$python = "python"
Push-Location -LiteralPath $PSScriptRoot
try {
  Invoke-Checked $python ".\check.py"

  $npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
  $scoopNpm = Join-Path $env:USERPROFILE "scoop\apps\nodejs-lts\current\npm.cmd"
  if ($npmCommand) {
    $npm = $npmCommand.Source
  }
  elseif (Test-Path $scoopNpm) {
    $npm = $scoopNpm
    $nodeRoot = Split-Path $scoopNpm -Parent
    $env:PATH = "$nodeRoot;$nodeRoot\bin;$env:PATH"
  }
  else {
    throw "npm.cmd not found. Install Node.js/npm before building the Web UI."
  }

  Push-Location web
  try {
    if (-not (Test-Path node_modules)) {
      if (Test-Path package-lock.json) {
        Invoke-Checked $npm ci
      }
      else {
        Invoke-Checked $npm install
      }
    }
    Invoke-Checked $npm run build
  }
  finally {
    Pop-Location
  }

  $webDist = (Resolve-Path "web\dist").Path

  Invoke-Checked $python -m PyInstaller `
    --clean `
    --onefile `
    --windowed `
    --name ValleyModsManager `
    --specpath build `
    --add-data "$webDist;web_dist" `
    --hidden-import webview.platforms.edgechromium `
    main.py

  Write-Host "Built dist\ValleyModsManager.exe"
}
finally {
  Pop-Location
}
