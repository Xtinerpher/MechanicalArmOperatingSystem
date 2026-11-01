param(
    [ValidateSet('annotation','test','reference')]
    [string]$Dataset = 'annotation'
)

$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$python = Join-Path $projectRoot '.tools\labelme-env\Scripts\pythonw.exe'
$datasetPath = Join-Path $projectRoot "datasets\$Dataset"
$config = Join-Path $projectRoot 'vision\config\labelme_blocks.yaml'
if (-not (Test-Path -LiteralPath $python)) { throw 'The confirmed Labelme environment is missing.' }
if (-not (Test-Path -LiteralPath $datasetPath -PathType Container)) { throw "Dataset directory does not exist: $datasetPath" }
$arguments = @('-m','labelme','--config',"`"$config`"",'--output',"`"$datasetPath`"","`"$datasetPath`"")
Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $projectRoot
