param(
  [switch]$SkipFFmpeg
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $root "data\tmp") | Out-Null

function Find-Tool([string]$name) {
  $cmd = Get-Command $name -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}

function Get-File([string]$url, [string]$dest) {
  Write-Host "  下载 $url"
  $curl = Find-Tool "curl.exe"
  if (-not $curl) { $curl = "C:\Windows\System32\curl.exe" }
  if (Test-Path $curl) {
    & $curl -fL --retry 3 --connect-timeout 20 -o $dest $url
    if ($LASTEXITCODE -eq 0) { return }
    throw "下载失败（curl exit $LASTEXITCODE）：$url"
  }
  Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
}

Write-Host ""
Write-Host "拾取 LinkPick · 依赖检查 / 安装"
Write-Host "----------------------------------------"

if (-not (Test-Path (Join-Path $root "runtime\python.exe"))) {
  throw "缺少 runtime\python.exe，请使用完整发布包，或重新解压压缩包。"
}
Write-Host "[OK] 便携 Python 运行时已就绪"

if (-not (Test-Path (Join-Path $root "vendor\gallery_dl"))) {
  throw "缺少 vendor\gallery_dl，请使用完整发布包，不要只复制单个脚本。"
}
Write-Host "[OK] gallery-dl 图片引擎已就绪"

if (-not (Test-Path (Join-Path $root "vendor\yt_dlp"))) {
  throw "缺少 vendor\yt_dlp，请使用完整发布包，不要只复制单个脚本。"
}
Write-Host "[OK] yt-dlp 2026.12.12 Python 模块已就绪"

$qjs = Join-Path $bin "qjs.exe"
if (-not (Test-Path $qjs)) {
  Write-Host "[..] 未找到 JS 运行时 quickjs，正在下载…"
  Get-File "https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/qjs-windows-x86_64.exe" $qjs
  Write-Host "[OK] quickjs 已安装到 bin\qjs.exe"
} else {
  Write-Host "[OK] quickjs JS 运行时已存在于 bin\qjs.exe"
}

if (-not $SkipFFmpeg) {
  $haveFFmpeg = (Test-Path (Join-Path $bin "ffmpeg.exe")) -or (Find-Tool "ffmpeg")
  $haveFFprobe = (Test-Path (Join-Path $bin "ffprobe.exe")) -or (Find-Tool "ffprobe")
  if ($haveFFmpeg -and $haveFFprobe) {
    Write-Host "[OK] FFmpeg / FFprobe 已可用"
  } else {
    Write-Host "[..] 未找到 FFmpeg，正在下载 Windows 静态构建（约 100–150 MB）…"
    $zip = Join-Path $root "data\tmp\ffmpeg-download.zip"
    $extract = Join-Path $root "data\tmp\ffmpeg-extract"
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    $urls = @(
      "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
      "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    )
    $downloaded = $false
    foreach ($u in $urls) {
      try {
        Get-File $u $zip
        if ((Test-Path $zip) -and ((Get-Item $zip).Length -gt 10MB)) { $downloaded = $true; break }
      } catch {
        Write-Host "  该镜像失败：$($_.Exception.Message)"
      }
    }
    if (-not $downloaded) {
      throw "FFmpeg 下载失败。请手动安装 FFmpeg 并加入 PATH，或把 ffmpeg.exe / ffprobe.exe 放到 bin 目录，然后重新运行 启动拾取.bat。"
    }
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $files = Get-ChildItem $extract -Recurse -File -Include "ffmpeg.exe","ffprobe.exe"
    $ff = $files | Where-Object { $_.Name -ieq "ffmpeg.exe" } | Select-Object -First 1
    $fp = $files | Where-Object { $_.Name -ieq "ffprobe.exe" } | Select-Object -First 1
    if (-not $ff -or -not $fp) { throw "下载的压缩包里没有找到 ffmpeg.exe / ffprobe.exe。" }
    Copy-Item $ff.FullName (Join-Path $bin "ffmpeg.exe") -Force
    Copy-Item $fp.FullName (Join-Path $bin "ffprobe.exe") -Force
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] FFmpeg / FFprobe 已安装到 bin 目录"
  }
}

Write-Host ""
& (Join-Path $root "runtime\python.exe") (Join-Path $root "run.py") --check
if ($LASTEXITCODE -eq 0) {
  Write-Host ""
  Write-Host "全部就绪。双击「启动拾取.bat」即可使用。"
} else {
  Write-Host ""
  Write-Host "仍有组件缺失，请查看上面的检测结果。"
  exit 1
}
