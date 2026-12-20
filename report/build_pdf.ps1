$ErrorActionPreference = "Stop"

$reportDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectDir = Split-Path -Parent $reportDir
$htmlPath = Join-Path $reportDir "CineMatch_Final_Report.html"
$pdfPath = Join-Path $projectDir "CineMatch_Final_Report.pdf"

$chromePaths = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
)
$browser = $chromePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) {
    throw "Neither Google Chrome nor Microsoft Edge was found."
}

$htmlUri = [System.Uri]::new($htmlPath).AbsoluteUri
$tmpProfile = Join-Path $env:TEMP ("cm_pdf_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmpProfile | Out-Null

try {
    Write-Host "Building PDF from $htmlUri ..."
    $argList = @(
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--user-data-dir=`"$tmpProfile`"",
        "--no-pdf-header-footer",
        "--print-to-pdf=`"$pdfPath`"",
        "`"$htmlUri`""
    )
    $proc = Start-Process -FilePath $browser -ArgumentList $argList -Wait -PassThru -NoNewWindow
    if ($proc.ExitCode -ne 0) {
        throw "Browser exited with code $($proc.ExitCode)"
    }
} finally {
    Remove-Item -Path $tmpProfile -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not (Test-Path $pdfPath)) {
    throw "PDF was not generated at $pdfPath"
}

$info = Get-Item $pdfPath
Write-Host ("Generated: {0} ({1:N1} KB)" -f $info.FullName, ($info.Length / 1KB))
