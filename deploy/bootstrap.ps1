param([ValidateSet('install','upgrade')][string]$Mode)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = '1'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw '请在管理员 PowerShell 中运行。' }
$candidates = @($env:PM_PYTHON, "$env:ProgramFiles\Python311\python.exe", "$env:ProgramFiles\Python312\python.exe")
$python = $null
foreach ($candidate in $candidates) {
    if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { $python = $candidate; break }
}
if (-not $python) {
    $path = (Read-Host '输入所有用户可用的 Python 3.11/3.12 python.exe 路径，或内网官方 3.11 安装包的本地路径').Trim('"')
    if ([IO.Path]::GetFileName($path) -ieq 'python.exe') { $python = $path }
    else {
        if ((Get-AuthenticodeSignature -FilePath $path).Status -ne 'Valid') { throw 'Python 安装程序签名验证未通过。' }
        $proc = Start-Process -Wait -PassThru -FilePath $path -ArgumentList '/quiet InstallAllUsers=1 Include_pip=1 Include_test=0 PrependPath=0'
        if ($proc.ExitCode -ne 0) { throw "Python 安装退出码 $($proc.ExitCode)" }
        $python = "$env:ProgramFiles\Python311\python.exe"
    }
}
& $python (Join-Path $PSScriptRoot check_runtime.py)
if ($LASTEXITCODE) { throw 'Python 运行环境检查失败，请检查上方提示。' }
& $python (Join-Path $PSScriptRoot manage.py) $Mode
exit $LASTEXITCODE
