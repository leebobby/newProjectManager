#!/usr/bin/env bash
set -euo pipefail
dir=$(cd -- "$(dirname -- "$0")" && pwd)
mode=${1:-}
if (( EUID != 0 )); then
  env_args=()
  for v in PM_PYTHON PM_CA_BUNDLE PM_PYPI_INDEX PM_NPM_REGISTRY; do
    if [[ -n "${!v:-}" ]]; then env_args+=("$v=${!v}"); fi
  done
  exec sudo env ${env_args[@]+"${env_args[@]}"} bash "$0" "$@"
fi
# 显式指定 PM_PYTHON 时严格校验，不静默回退到其他解释器。
if [[ -n "${PM_PYTHON:-}" ]]; then
  "$PM_PYTHON" "$dir/check_runtime.py"
  exec "$PM_PYTHON" "$dir/manage.py" "$mode"
fi
candidates=(/usr/local/python3.11/bin/python3.11 /usr/local/python3.12/bin/python3.12 python3.11 python3.12 python3)
if [[ "$mode" != "install" && -d /opt/project-manager-instances ]]; then
  # 升级/卸载时将已有实例记录的解释器优先纳入候选（manage.py 输入标识后还会精确切回该实例解释器）。
  while IFS= read -r cfg; do
    py_rec=$(sed -n 's/.*"python"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$cfg" | head -n 1)
    if [[ -n "$py_rec" ]]; then candidates=("$py_rec" "${candidates[@]}"); fi
  done < <(find /opt/project-manager-instances -mindepth 2 -maxdepth 2 -name instance.json 2>/dev/null)
fi
for py in "${candidates[@]}"; do
  if command -v "$py" >/dev/null 2>&1 && "$py" "$dir/check_runtime.py" >/dev/null 2>&1; then
    "$py" "$dir/check_runtime.py"
    exec "$py" "$dir/manage.py" "$mode"
  fi
done
if [[ "$mode" != "install" ]]; then
  read -r -p '未自动找到可用 Python，请输入原实例使用的 Python 3.11/3.12 绝对路径：' py
  if [[ -z "$py" ]]; then
    echo "错误：需要指定原实例的 Python 解释器路径。" >&2
    exit 1
  fi
else
  read -r -p '请输入内网已安装的 Python 3.11/3.12 绝对路径，回车从当前 DNF 源安装 python3.11：' py
  if [[ -z "$py" ]]; then
    dnf install -y python3.11 python3.11-pip
    py=python3.11
  fi
fi
"$py" "$dir/check_runtime.py"
exec "$py" "$dir/manage.py" "$mode"
