# 自托管 runner 部署说明

客户云内的 runner 负责执行本仓库的评测流水线。目标是：评测数据、提示词、被测服务都不离开客户网络。

## 1. 机器要求

- Linux x86_64，4 核 / 8 GB 内存 / 60 GB 磁盘起（全量集 600 条用例与镜像缓存都落在本机）。
- 已安装 Docker Engine 24+ 与 compose v2 插件，`docker compose version` 可用。
- Python 3.11 与 `pip`（工作流的 `setup-python` 在自托管 runner 上会直接使用本机解释器，请预装 3.11）。
- 能访问代码托管地址与制品存储；**不需要**访问外网模型服务——模型网关地址在客户内网。

## 2. 安装与注册

```bash
# 以独立系统用户 eval-runner 运行，不用 root
sudo useradd -m -s /bin/bash eval-runner
sudo -u eval-runner -i

mkdir -p ~/actions-runner && cd ~/actions-runner
curl -fsSL -o runner.tar.gz <客户托管的 runner 包地址，按平台选择版本>
tar xzf runner.tar.gz

./config.sh --url <组织或仓库地址> --token <注册令牌> \
  --name eval-runner-01 --labels self-hosted,linux,x64,eval --work _work
./run.sh            # 前台自检；生产用下面的 systemd 单元常驻
```

注册令牌在代码托管平台的组织设置里生成，一次性使用，不写进任何文件。

## 3. systemd 常驻

```ini
# /etc/systemd/system/actions-runner-eval.service
[Unit]
Description=GitHub Actions runner (eval)
After=network.target docker.service

[Service]
User=eval-runner
WorkingDirectory=/home/eval-runner/actions-runner
ExecStart=/home/eval-runner/actions-runner/run.sh
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now actions-runner-eval
```

## 4. 标签与工作流对应

工作流默认 `runs-on: ubuntu-latest`；客户环境改成：

```yaml
runs-on: [self-hosted, linux, x64, eval]
```

标签约定：`self-hosted`、`linux`、`x64` 为自动标签，`eval` 是给评测机专用的自定义标签，避免与其它任务抢机器。

## 5. Docker 权限

runner 用户必须能直接调用 docker，评测步骤里有 `docker compose up --build`：

```bash
sudo usermod -aG docker eval-runner
# 重新登录使其生效，然后自检
sudo -u eval-runner docker run --rm hello-world
```

如果安全策略不允许把用户加入 docker 组，可改用 rootless docker，但需要保证 compose 网络与卷权限正常。

## 6. 缓存目录与磁盘

- runner 工作目录：`_work`（默认在安装目录下），评测仓库按 `_work/<repo>/<repo>` 检出。
- Docker 构建缓存会持续增长，建议配置定时清理与磁盘告警：

```bash
# 每天凌晨清理 7 天前的构建缓存
docker builder prune -af --filter until=168h
# 每周清理未使用的镜像与卷
docker system prune -af --volumes
```

- `actions/upload-artifact` 走平台制品存储，不占用 runner 磁盘；构件保留 30 天由工作流的 `retention-days` 控制。

## 7. 密钥与网络

- 仓库 secrets：`EVAL_MODEL_BASE_URL`（模型网关地址）、`EVAL_MODEL_API_KEY`（访问密钥）。
- 工作流只把两者注入评测容器环境变量；`evalkit.secret_scan` 会在每次运行后自查日志与报告里是否出现密钥明文。
- 建议在模型网关侧按 runner 出口 IP 做白名单，并在网关记录调用量，便于和评测用例数对账。

## 8. 上线前自检清单

1. `docker compose version` 正常，`docker compose build` 能在 runner 上完成。
2. 用一个 PR 触发一次冒烟：`eval` 检查出现在 PR 的 checks 里。
3. 设好分支保护，required status check 选中 `eval`，确认失败时合并按钮被挡。
4. 手动触发一次 `full`，确认构件 `eval-report-<run_id>-full` 可下载、报告能打开。
5. 断开外网模型访问后重跑，确认评测仍在客户网内完成。
