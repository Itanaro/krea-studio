# Движок Krea: ComfyUI на 127.0.0.1:8188 + почтовый ящик (D:\ComfyUI\inbox -> outbox).
#   krea-engine.ps1 -Quiet [-Owner studio]  - включить скрытно (studio: закроют окно студии - выключится сама)
#   (без -Owner = включила тумблером пульта; если уже работает - только открыть ящик)
#   krea-engine.ps1 -Stop -Quiet    - выключить всё (видеокарта освобождается)
# Без -Quiet показывает окошко с результатом. Код возврата: 0 - ок, 1 - ошибка.
# Вызывается тумблером «Krea» в пульте (у Алисы) или ярлыком «Krea студия». Сам по себе никогда не запускается.
param([switch]$Stop, [switch]$Quiet, [string]$Owner = 'pult')
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot   # папка, где лежит этот скрипт (у Алисы D:\ComfyUI)
$port = Join-Path $root 'ComfyUI_windows_portable'
$py = Join-Path $port 'python_embeded\python.exe'
$pyw = Join-Path $port 'python_embeded\pythonw.exe'
$main = Join-Path $port 'ComfyUI\main.py'
$inbox = Join-Path $root '_setup\krea_inbox.py'
$log = Join-Path $root 'krea-engine.log'
$clog = Join-Path $root 'comfy.log'
$url = 'http://127.0.0.1:8188'
function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'dd.MM HH:mm:ss') + '  ' + $m) -Encoding UTF8 }
function Say($m, $err) {
  if ($Quiet) { return }
  Add-Type -AssemblyName System.Windows.Forms
  [void][System.Windows.Forms.MessageBox]::Show($m, 'Krea', 'OK', $(if ($err) { 'Error' } else { 'Information' }))
}
# ищем по полному пути: другая ComfyUI на этом компьютере (например, проверочная установка) — не наша
function Procs($what) { Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($what, [StringComparison]::OrdinalIgnoreCase) -ge 0 } }
# ComfyUI именно этой папки: python отсюда (python_embeded) и main.py в командной строке
function Comfy { Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*main.py*' -and (
    ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($port, [StringComparison]::OrdinalIgnoreCase)) -or
    $_.CommandLine.IndexOf($main, [StringComparison]::OrdinalIgnoreCase) -ge 0) } }
function Alive { try { Invoke-RestMethod -Uri "$url/system_stats" -TimeoutSec 3 | Out-Null; $true } catch { $false } }
function StartInbox {
  if (-not (Test-Path $inbox)) { return }   # ящик есть только у Алисы, у коллег его нет
  if (Procs $inbox) { return }
  Start-Process -FilePath $pyw -ArgumentList @('-X', 'utf8', "`"$inbox`"") -WorkingDirectory $port -WindowStyle Hidden | Out-Null
  L 'открыла почтовый ящик'
}
try {
  if ($Stop) {
    $all = @(Procs $inbox) + @(Comfy)
    if (-not $all) { L 'выключать нечего'; Say 'Krea и так выключена.' $false; exit 0 }
    $all | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    L ('выключила: ' + (($all | ForEach-Object ProcessId) -join ', '))
    try { Set-Content -Path (Join-Path $root 'inbox\_status.json') -Value ('{"state": "off", "job": "", "time": ' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + '}') -Encoding ASCII } catch {}
    Start-Sleep -Seconds 2
    if (Comfy) { L 'не выключилась'; Say 'Krea не выключилась.' $true; exit 1 }
    Say 'Krea выключена, видеокарта свободна.' $false; exit 0
  }
  if (-not (Comfy)) {
    $env:PYTHONIOENCODING = 'utf-8'
    $args_ = @('-s', "`"$main`"", '--windows-standalone-build', '--enable-cors-header', '*', '--port', '8188', '--disable-auto-launch')
    # кто включил: studio — ярлык «Krea студия» (закрыли окно — Krea выключится сама), pult — тумблер (выключает тумблер)
    try { New-Item -ItemType Directory -Force -Path (Join-Path $root 'krea-studio') | Out-Null; Set-Content -Path (Join-Path $root 'krea-studio\owner.txt') -Value $Owner -Encoding ASCII } catch {}
    Start-Process -FilePath $py -ArgumentList $args_ -WorkingDirectory $port -WindowStyle Hidden -RedirectStandardOutput $clog -RedirectStandardError "$clog.err" | Out-Null
    L 'запускаю ComfyUI'
  } else { L 'ComfyUI уже работает' }
  $t0 = Get-Date
  while (((Get-Date) - $t0).TotalSeconds -lt 120) { if (Alive) { break }; Start-Sleep -Seconds 1 }
  if (-not (Alive)) { L 'ComfyUI не ответил за 2 минуты'; Say "Krea не запустилась. Подробности в $clog.err" $true; exit 1 }
  StartInbox
  Say 'Krea включена. Модель загрузится в видеокарту при первом заказе.' $false
  exit 0
} catch {
  L ('ошибка: ' + $_.Exception.Message)
  Say ('Не вышло: ' + $_.Exception.Message) $true
  exit 1
}
