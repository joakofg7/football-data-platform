@echo off
cd /d "%~dp0"
echo Verificando datos y preparando Power BI...
powershell.exe -NoLogo -NoProfile -Command "$ErrorActionPreference='Stop'; $d=Join-Path (Get-Location) 'data'; $m=Get-Content -Raw (Join-Path $d 'manifest.json') | ConvertFrom-Json; foreach($r in $m.files){if([IO.Path]::GetFileName($r.file) -ne $r.file){throw 'Nombre de archivo no valido'}; $f=Join-Path $d $r.file; if((Get-Item $f).Length -ne $r.bytes -or (Get-FileHash $f -Algorithm SHA256).Hash -ne $r.sha256){throw ('Archivo no verificado: '+$r.file)}}; $p=Join-Path (Get-Location) 'project\FootballDataPlatform.SemanticModel\model.bim'; $b=Get-Content -Raw -Encoding UTF8 $p | ConvertFrom-Json; $a=@($b.model.expressions | Where-Object {$_.name -eq 'DataFolder'}); if($a.Count -ne 1){throw 'Falta parametro DataFolder'}; $q=[char]34; $a[0].expression=[string]$q+$d+$q+' meta [IsParameterQuery=true, Type='+$q+'Text'+$q+', IsParameterQueryRequired=true]'; $t=$p+'.tmp'; [IO.File]::WriteAllText($t,($b | ConvertTo-Json -Depth 100),[Text.UTF8Encoding]::new($false)); Move-Item -Force $t $p; Write-Host 'OK. Los datos se han verificado y configurado.'"
if errorlevel 1 (
  echo No se pudo preparar el proyecto. Lee LEEME.txt.
  pause
  exit /b 1
)
echo.
echo Ahora abre project\FootballDataPlatform.pbip en Power BI Desktop.
pause
