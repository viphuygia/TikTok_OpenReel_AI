param(
    [switch]$ForceDeps
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RepoUrl = "https://github.com/viphuygia/TikTok_OpenReel_AI.git"
$CachePath = Join-Path $Root ".update_cache.json"

function Write-Info($msg) { Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "[ OK ] $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[WARN] $msg" -ForegroundColor Yellow }

function Get-FileSha256($path) {
    if (-not (Test-Path -LiteralPath $path)) { return "" }
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}

Write-Host "=====================================================" -ForegroundColor Magenta
Write-Host "  TikTok OpenReel AI - Delta Fast Updater (5-15s)" -ForegroundColor Magenta
Write-Host "=====================================================" -ForegroundColor Magenta

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Warn "Khong tim thay 'git' trong PATH. Vui long cai Git for Windows hoac chay install.bat."
    exit 1
}

Push-Location $Root
try {
    # 1. Ensure Git repo is connected to origin
    if (-not (Test-Path -LiteralPath (Join-Path $Root ".git"))) {
        Write-Info "Khoi tao Git tracking cho thu muc hien tai..."
        git init -b main | Out-Null
        git remote add origin $RepoUrl
    } else {
        $curOrigin = (cmd /c "git remote get-url origin 2>nul")
        if (-not $curOrigin) {
            git remote add origin $RepoUrl
        }
    }

    # 2. Fetch latest commit & fast-sync code without touching user data
    Write-Info "Dang kiem tra ban cap nhat tu GitHub..."
    git fetch origin main --prune
    if ($LASTEXITCODE -ne 0) { throw "Khong tai duoc ban cap nhat." }
    $oldHead = ((cmd /c "git rev-parse --verify HEAD 2>nul") | Out-String).Trim()
    $newHead = ((cmd /c "git rev-parse --verify origin/main 2>nul") | Out-String).Trim()

    if ($oldHead -and $newHead -and ($oldHead -eq $newHead) -and (-not $ForceDeps)) {
        Write-Ok "Ma nguon da o phien ban moi nhat ($($newHead.Substring(0,7)))."
    } else {
        if (-not $newHead) { throw "Khong doc duoc origin/main." }
        # Preserve local voice samples, dictionaries and untracked runtime state.
        # Restore tracked application files only. Never clean the user's workspace.
        git restore --source=origin/main --staged --worktree -- . ':(exclude)03_voice_clone/**' ':(exclude)global_banned_words.json'
        if ($LASTEXITCODE -ne 0) { throw "Khong the cap nhat ma nguon." }
        git reset --mixed origin/main
        if ($LASTEXITCODE -ne 0) { throw "Khong the xac nhan phien ban." }
        Write-Ok "Da cap nhat ma nguon, giu nguyen du lieu cuc bo."
    }

    # 3. Load previous dependency hash cache
    $prevCache = @{}
    if (Test-Path -LiteralPath $CachePath) {
        try {
            $raw = Get-Content -LiteralPath $CachePath -Raw -Encoding UTF8 | ConvertFrom-Json
            foreach ($p in $raw.PSObject.Properties) {
                $prevCache[$p.Name] = [string]$p.Value
            }
        } catch {}
    }

    # 4. Check Python venv & requirements.txt delta
    $VenvPy = Join-Path $Root "03_voice_clone\venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $VenvPy)) {
        Write-Warn "Chua co Python venv -> Dang goi installer.ps1..."
        & powershell -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\installer.ps1")
    } else {
        $reqFile = Join-Path $Root "requirements.txt"
        $reqHash = Get-FileSha256 $reqFile
        if ($ForceDeps -or ($reqHash -and $reqHash -ne $prevCache["requirements_sha256"])) {
            Write-Info "requirements.txt co thay doi -> Dang cap nhat thu vien Python..."
            & $VenvPy -m pip install -r $reqFile
            Write-Ok "Da cap nhat thu vien Python."
        } else {
            Write-Ok "Python packages khong doi -> Bo qua pip install."
        }
        # 4b. Optional expressive voice engine (VieNeu-TTS) — non-fatal so flaky networks never break Update
        $prevEap = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            & $VenvPy -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('vieneu') else 1)" 2>$null
            if ($LASTEXITCODE -ne 0) {
                Write-Info "Dang cai goi giong cam xuc VieNeu-TTS (tuy chon, tu du phong F5 neu loi)..."
                & $VenvPy -m pip install vieneu --no-input --disable-pip-version-check
                if ($LASTEXITCODE -eq 0) {
                    Write-Ok "Da cai VieNeu-TTS thanh cong."
                } else {
                    Write-Warn "Chua cai duoc VieNeu-TTS (mang/kho goi). App van chay F5-TTS/Edge binh thuong."
                }
            } else {
                Write-Ok "VieNeu-TTS da san sang -> Bo qua cai dat."
            }
        } catch {
            Write-Warn "Bo qua cai VieNeu-TTS ($($_.Exception.Message)). App van chay F5-TTS/Edge binh thuong."
        } finally {
            $ErrorActionPreference = $prevEap
        }
    }

    # 5. Check Node package.json delta for remotion_studio & hyperframes_studio
    $nodeHashes = @{}
    foreach ($nodeProj in @("remotion_studio", "hyperframes_studio")) {
        $npDir = Join-Path $Root $nodeProj
        $pkgJson = Join-Path $npDir "package.json"
        $nmDir = Join-Path $npDir "node_modules"
        $pkgHash = Get-FileSha256 $pkgJson
        $cacheKey = "${nodeProj}_pkg_sha256"
        $nodeHashes[$cacheKey] = $pkgHash
        if ((Test-Path -LiteralPath $pkgJson) -and ($ForceDeps -or (-not (Test-Path -LiteralPath $nmDir)) -or ($pkgHash -ne $prevCache[$cacheKey]))) {
            Write-Info "$nodeProj/package.json co thay doi -> Dang chay npm install..."
            Push-Location $npDir
            npm install --no-audit --no-fund
            Pop-Location
            Write-Ok "Da cap nhat $nodeProj/node_modules."
        } else {
            Write-Ok "$nodeProj packages khong doi -> Bo qua npm install."
        }
    }

    # 6. Delta sync audio/visual assets & prune orphan files in remotion_studio/public/assets
    if (Test-Path -LiteralPath $VenvPy) {
        Write-Info "Dong bo SFX tinh te & tai nguyen delta..."
        & $VenvPy (Join-Path $Root "scripts\generate_audio_assets.py") | Out-Null
        & $VenvPy (Join-Path $Root "scripts\setup_assets.py") | Out-Null
        foreach ($sub in @("fonts", "stickers", "emojis", "animated_stickers", "lottie_stickers", "overlays")) {
            $srcSub = Join-Path $Root "assets\$sub"
            $dstSub = Join-Path $Root "remotion_studio\public\assets\$sub"
            if ((Test-Path -LiteralPath $srcSub) -and (Test-Path -LiteralPath $dstSub)) {
                $srcNames = @{}
                Get-ChildItem -LiteralPath $srcSub -File | ForEach-Object { $srcNames[$_.Name] = $true }
                Get-ChildItem -LiteralPath $dstSub -File | ForEach-Object {
                    if (-not $srcNames.ContainsKey($_.Name)) {
                        Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue
                    }
                }
            }
        }
        Write-Ok "Da dong bo tai nguyen va don file thua."
    }

    # 7. Save updated cache
    $newCache = @{
        head_commit = $newHead
        requirements_sha256 = (Get-FileSha256 (Join-Path $Root "requirements.txt"))
        remotion_studio_pkg_sha256 = $nodeHashes["remotion_studio_pkg_sha256"]
        hyperframes_studio_pkg_sha256 = $nodeHashes["hyperframes_studio_pkg_sha256"]
        updated_at = (Get-Date).ToString("s")
    }
    $newCache | ConvertTo-Json | Set-Content -LiteralPath $CachePath -Encoding UTF8

    Write-Host ""
    Write-Ok "CAP NHAT HOAN TAT! Du lieu projects/ & giong mau cua ban duoc giu nguyen 100%."

    # 8. If run manually (not via Webapp /api/system/update), restart stale port-8000 uvicorn process
    if ($env:OPENREEL_WEB_UPDATER -ne "1" -and (Test-Path -LiteralPath $VenvPy)) {
        try {
            $conns = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
            if ($conns) {
                $portPids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
                $stoppedAny = $false
                foreach ($opid in $portPids) {
                    $proc = Get-Process -Id $opid -ErrorAction SilentlyContinue
                    if ($proc -and $proc.ProcessName -like "python*") {
                        Write-Info "Phat hien Server Webapp cu dang chay (PID $opid) -> Dang khoi dong lai ban moi..."
                        Stop-Process -Id $opid -Force -ErrorAction SilentlyContinue
                        $stoppedAny = $true
                    }
                }
                if ($stoppedAny) {
                    Start-Sleep -Seconds 4
                    $alive = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
                    if (-not $alive) {
                        Start-Process -FilePath $VenvPy -ArgumentList @("-m", "uvicorn", "scripts.webapp.app:app", "--host", "0.0.0.0", "--port", "8000") -WorkingDirectory $Root | Out-Null
                        Write-Ok "Da tu dong khoi dong lai Webapp Server ban moi tai http://localhost:8000"
                    } else {
                        Write-Ok "Server 24/7 da tu dong nap lai phien ban moi."
                    }
                }
            }
        } catch {
            Write-Warn "Khong the tu dong restart port 8000: $_"
        }
    }
    Write-Host "Hay chay start_dashboard.bat de mo giao dien (neu chua mo)." -ForegroundColor Cyan
} finally {
    Pop-Location
}
