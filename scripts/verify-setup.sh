#!/usr/bin/env bash
# 自托管 runner 上线前自检：依赖、权限、目录、提示词与数据集是否齐全。
# 用法：bash scripts/verify-setup.sh    （在仓库根目录执行）
set -u
fail=0
chk() {
  name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    printf '  OK   %s\n' "$name"
  else
    printf '  FAIL %s\n' "$name"
    fail=$((fail + 1))
  fi
}

echo '[verify] 运行环境'
chk 'python3 >= 3.11' python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
chk 'pip 可用' python3 -m pip --version
chk 'docker 可用' docker version
chk 'docker compose 可用' docker compose version
chk 'docker 权限（无需 sudo）' docker info
chk 'curl 可用' curl --version

echo '[verify] 仓库文件'
for f in .github/workflows/eval.yml docker-compose.yml evals/suites.yaml evals/baseline.json requirements.txt; do
  chk "存在 $f" test -f "$f"
done
chk '提示词齐全（5 个）' sh -c 'test "$(ls -1 prompts/*.yaml | wc -l)" -eq 5'
chk '数据集齐全（3 个）' sh -c 'test "$(ls -1 evals/datasets/*.jsonl | wc -l)" -eq 3'

echo '[verify] 工作目录'
chk '/tmp 可写（容器挂载与日志目录）' sh -c 'touch /tmp/.eval-write-test && rm -f /tmp/.eval-write-test'
chk '磁盘剩余大于 2GB' sh -c 'test "$(df -Pk . | awk "NR==2{print \$4}")" -gt 2097152'

echo '[verify] 密钥注入（只检查是否存在，不打印值）'
if [ -n "${EVAL_MODEL_BASE_URL:-}" ]; then echo '  OK   EVAL_MODEL_BASE_URL 已注入'; else echo '  FAIL EVAL_MODEL_BASE_URL 未注入'; fail=$((fail + 1)); fi
if [ -n "${EVAL_MODEL_API_KEY:-}" ]; then echo '  OK   EVAL_MODEL_API_KEY 已注入'; else echo '  FAIL EVAL_MODEL_API_KEY 未注入'; fail=$((fail + 1)); fi

echo '[verify] 单元测试'
chk 'python3 -m unittest discover -s tests' python3 -m unittest discover -s tests

if [ "$fail" -eq 0 ]; then
  echo '[verify] result=PASS'
  exit 0
else
  echo "[verify] result=FAIL failures=$fail"
  exit 1
fi