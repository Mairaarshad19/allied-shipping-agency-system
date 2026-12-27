param([string]$Destination = "backups")
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Folder = [IO.Path]::GetFullPath((Join-Path $Root $Destination))
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$DatabaseFile = Join-Path $Folder "shipment-$Stamp.dump"
$StorageFile = Join-Path $Folder "documents-$Stamp.zip"
$ContainerFile = "/tmp/shipment-backup-$Stamp.dump"
& docker compose -f (Join-Path $Root 'docker-compose.yml') exec -T db pg_dump -U migrator -d shipment -Fc -f $ContainerFile
if ($LASTEXITCODE -ne 0) { throw 'Database backup failed' }
& docker compose -f (Join-Path $Root 'docker-compose.yml') cp "db:$ContainerFile" $DatabaseFile
if ($LASTEXITCODE -ne 0) { throw 'Database backup copy failed' }
if (Test-Path (Join-Path $Root 'storage')) {
  Compress-Archive -Path (Join-Path $Root 'storage') -DestinationPath $StorageFile
}
Write-Output "Database backup saved to $DatabaseFile"
if (Test-Path $StorageFile) { Write-Output "Document backup saved to $StorageFile" }
