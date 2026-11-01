param([string]$CondaRoot = 'D:\Code\anaconda3')

$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$adapterRoot = Join-Path $projectRoot '.tools\model-adapter'
$executable = Join-Path $adapterRoot 'app\Ascend AI Devkit Model Adapter.exe'
if (-not (Test-Path -LiteralPath $executable)) { throw 'Model adapter is not installed in the confirmed directory.' }
if (-not (Test-Path -LiteralPath "$CondaRoot\condabin\conda.bat")) { throw 'Specify the existing Anaconda directory with -CondaRoot.' }
# These variables apply only to this PowerShell process and the launched application.
$env:CONDA_ENVS_PATH = Join-Path $adapterRoot 'envs'
$env:Path = "$CondaRoot\condabin;$CondaRoot;$CondaRoot\Scripts;$CondaRoot\Library\bin;" + $env:Path
# The installer requests administrator mode; this local launcher runs as the current user.
$env:__COMPAT_LAYER = 'RunAsInvoker'
Start-Process -FilePath $executable -WorkingDirectory (Join-Path $adapterRoot 'app')
