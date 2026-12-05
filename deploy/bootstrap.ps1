param([ValidateSet('install','upgrade','uninstall')][string]$Mode)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = '1'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw '请在管理员命令提示符或管理员 PowerShell 中运行。' }

$checkScript = Join-Path $PSScriptRoot 'check_runtime.py'
$manageScript = Join-Path $PSScriptRoot 'manage.py'

function Test-PythonCandidate([string]$ExePath) {
    $ErrorActionPreference = 'Continue'
    & $ExePath $checkScript *> $null
    return ($LASTEXITCODE -eq 0)
}

if ($env:PM_PYTHON) {
    $pmPy = $env:PM_PYTHON.Trim('"').Trim()
    if (-not (Test-Path -LiteralPath $pmPy -PathType Leaf)) { throw "PM_PYTHON 指定的解释器不存在：$pmPy" }
    & $pmPy $checkScript
    if ($LASTEXITCODE -ne 0) { throw 'Python 运行环境检查失败，请检查上方提示。' }
    & $pmPy $manageScript $Mode
    exit $LASTEXITCODE
}

$candidates = New-Object System.Collections.Generic.List[string]
$instBase = Join-Path $env:ProgramData 'ProjectManagerInstances'
if ($Mode -ne 'install' -and (Test-Path -LiteralPath $instBase -PathType Container)) {
    Get-ChildItem -LiteralPath $instBase -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $cfgFile = Join-Path $_.FullName 'instance.json'
        if (Test-Path -LiteralPath $cfgFile -PathType Leaf) {
            try {
                $cfg = Get-Content -LiteralPath $cfgFile -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($cfg.python) { [void]$candidates.Add([string]$cfg.python) }
            } catch {}
        }
    }
}
[void]$candidates.Add("$env:ProgramFiles\Python311\python.exe")
[void]$candidates.Add("$env:ProgramFiles\Python312\python.exe")

$python = $null
foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf) -and (Test-PythonCandidate $candidate)) {
        $python = $candidate
        break
    }
}

if (-not $python) {
    if ($Mode -ne 'install') {
        $raw = Read-Host '未自动找到可用 Python，请输入原实例使用的 Python 3.11/3.12 python.exe 路径'
        $path = if ($null -ne $raw) { $raw.Trim('"').Trim() } else { '' }
        if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "未找到指定的 Python 解释器：$path" }
        $python = $path
    } else {
        $raw = Read-Host '输入所有用户可用的 Python 3.11/3.12 python.exe 路径，或内网官方 3.11/3.12 安装包的本地路径'
        $path = if ($null -ne $raw) { $raw.Trim('"').Trim() } else { '' }
        if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "未找到指定的 Python 解释器或安装包：$path" }
        if ([IO.Path]::GetFileName($path) -ieq 'python.exe') {
            $python = $path
        } else {
            if ((Get-AuthenticodeSignature -LiteralPath $path).Status -ne 'Valid') { throw 'Python 安装程序签名验证未通过。' }
            $proc = Start-Process -Wait -PassThru -FilePath $path -ArgumentList '/quiet InstallAllUsers=1 Include_pip=1 Include_test=0 PrependPath=0'
            if ($proc.ExitCode -ne 0) { throw "Python 安装退出码 $($proc.ExitCode)" }
            $postInstall = if ([IO.Path]::GetFileName($path) -match '3\.?12') {
                @("$env:ProgramFiles\Python312\python.exe", "$env:ProgramFiles\Python311\python.exe")
            } else {
                @("$env:ProgramFiles\Python311\python.exe", "$env:ProgramFiles\Python312\python.exe")
            }
            foreach ($p in $postInstall) {
                if (Test-Path -LiteralPath $p -PathType Leaf) { $python = $p; break }
            }
            if (-not $python) { throw 'Python 安装完成，但未在 Program Files 下找到 Python311 或 Python312，请确认使用了 64 位（amd64）安装包。' }
        }
    }
}

& $python $checkScript
if ($LASTEXITCODE -ne 0) { throw 'Python 运行环境检查失败，请检查上方提示。' }
& $python $manageScript $Mode
exit $LASTEXITCODE
