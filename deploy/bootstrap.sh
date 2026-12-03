#!/usr/bin/env bash
set -euo pipefail
dir=$(cd -- "$(dirname -- "$0")" && pwd)
if (( EUID != 0 )); then exec sudo bash "$0" "$@"; fi
# openEuler 22.03 的系统 Python 可能较旧，优先选用并行安装的 3.11。
if [[ -n "${PM_PYTHON:-}" ]]; then
  "$PM_PYTHON" "$dir/check_runtime.py"
  exec "$PM_PYTHON" "$dir/manage.py" "$1"
fi
for py in /usr/local/python3.11/bin/python3.11 python3.11 python3; do
  if command -v "$py" >/dev/null && "$py" "$dir/check_runtime.py"; then
    exec "$py" "$dir/manage.py" "$1"
  fi
done
read -r -p '请输入内网已安装的 Python 3.11/3.12 绝对路径，回车从当前 DNF 源安装 python3.11：' py
if [[ -z "$py" ]]; then
  dnf install -y python3.11 python3.11-pip
  py=python3.11
fi
"$py" "$dir/check_runtime.py"
exec "$py" "$dir/manage.py" "$1"
