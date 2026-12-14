# Starts the native Qdrant server on 127.0.0.1:6333 with storage under data\qdrant.
$Root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$Root\data\qdrant\storage", "$Root\data\qdrant\snapshots" | Out-Null
$env:QDRANT__STORAGE__STORAGE_PATH = "$Root\data\qdrant\storage"
$env:QDRANT__STORAGE__SNAPSHOTS_PATH = "$Root\data\qdrant\snapshots"
$env:QDRANT__SERVICE__HOST = "127.0.0.1"
$env:QDRANT__TELEMETRY_DISABLED = "true"
Set-Location "$Root\data\qdrant"
& "$Root\tools\qdrant\qdrant.exe"
