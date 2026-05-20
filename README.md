# 🔐 Cert Watchdog

证书过期预警系统 — 检测 K8s/TLS/域名证书到期，分级告警，飞书推送，Prometheus 指标暴露。

## 功能

- **三类检测**: HTTPS/TLS 证书、K8s 集群证书、域名 WHOIS 到期
- **五级告警**: 🔴已过期 / 🟠紧急(≤7天) / 🟡警告(≤14天) / 🔵注意(≤30天) / ✅正常
- **飞书推送**: 互动卡片消息，分类展示，支持签名校验
- **Prometheus**: HTTP exporter + textfile 两种模式
- **定时任务**: 一键生成 crontab / systemd timer 配置

## 快速开始

```bash
pip install -r requirements.txt

# 编辑配置
cp config.example.yaml config.yaml
vim config.yaml

# 检测（不推送）
python -m cert_watchdog --dry-run

# 检测 + 飞书推送
python -m cert_watchdog
```

## CLI 命令

### 检测（默认）

```bash
python -m cert_watchdog check [选项]
python -m cert_watchdog --dry-run          # 兼容 v1.0

# 选项
  --config, -c    配置文件路径 (默认: config.yaml)
  --type, -t      限定类型: tls/k8s/domain（可多次指定）
  --dry-run       不推送飞书
  --output, -o    输出格式: table/json
  --verbose, -v   详细日志
```

### Prometheus Exporter

```bash
# 启动 HTTP server（长驻进程，Prometheus 周期性抓取 /metrics）
python -m cert_watchdog exporter --port 9115 --interval 3600

# 端点
#   GET /metrics  — Prometheus 指标
#   GET /health   — 健康检查
```

**指标列表：**

| 指标 | 类型 | 说明 |
|------|------|------|
| `certwatch_expiry_days` | gauge | 距到期天数（-1=检测失败） |
| `certwatch_expired` | gauge | 是否已过期（1/0） |
| `certwatch_alert_level` | gauge | 告警级别（1=OK ~ 5=CRITICAL） |
| `certwatch_check_error` | gauge | 是否出错（1/0） |
| `certwatch_total` | gauge | 按级别统计的证书数 |
| `certwatch_check_duration_seconds` | gauge | 检测耗时 |
| `certwatch_last_check_timestamp_seconds` | gauge | 最近检测时间戳 |
| `certwatch_monitored_total` | gauge | 监控目标总数 |

### Textfile 模式

```bash
# 写入 .prom 文件，配合 node_exporter --collector.textfile.directory
python -m cert_watchdog textfile -o /var/lib/node_exporter/textfile/cert_watchdog.prom
```

### 定时任务

```bash
# 生成 crontab 条目
python -m cert_watchdog schedule crontab --schedule "0 8 * * *"

# 直接安装到 crontab
python -m cert_watchdog schedule crontab --install

# 从 crontab 移除
python -m cert_watchdog schedule crontab --uninstall

# 生成 systemd 单元文件（定时检测模式）
python -m cert_watchdog schedule systemd --schedule "08:00"

# 生成 systemd 单元文件（exporter 长驻模式）
python -m cert_watchdog schedule systemd --mode exporter --port 9115

# 生成并写入文件 + 安装脚本
python -m cert_watchdog schedule systemd --output-dir ./systemd --install-script
# → sudo bash ./systemd/install.sh install
```

## Prometheus + Grafana

### prometheus.yml 配置

```yaml
scrape_configs:
  - job_name: "cert-watchdog"
    static_configs:
      - targets: ["localhost:9115"]
    scrape_interval: 5m
```

### Grafana 告警规则示例

```yaml
# 证书 7 天内到期告警
- alert: CertExpiringSoon
  expr: certwatch_expiry_days > 0 and certwatch_expiry_days <= 7
  for: 5m
  labels:
    severity: warning
  annotations:
    summary: "证书即将到期: {{ $labels.name }}"
    description: "{{ $labels.name }} ({{ $labels.target }}) 将在 {{ $value }} 天后到期"

# 证书已过期
- alert: CertExpired
  expr: certwatch_expired == 1
  for: 1m
  labels:
    severity: critical
  annotations:
    summary: "证书已过期: {{ $labels.name }}"
```

## 项目结构

```
cert-watchdog/
├── config.yaml              # 配置文件
├── config.example.yaml      # 示例配置
├── cert_watchdog/
│   ├── main.py              # CLI 入口（子命令路由）
│   ├── checker.py           # 核心调度 + Rich 表格
│   ├── models.py            # 数据模型（AlertLevel/CheckResult）
│   ├── tls.py               # HTTPS/TLS 证书检测
│   ├── k8s.py               # K8s 证书检测
│   ├── domain.py            # 域名 WHOIS 检测
│   ├── feishu.py            # 飞书推送
│   ├── exporter.py          # Prometheus exporter
│   └── scheduler.py         # Cron/systemd 配置生成
├── requirements.txt
├── Dockerfile
└── README.md
```

## 退出码

| 码 | 含义 |
|----|------|
| 0 | 正常 |
| 1 | 配置错误 |
| 2 | 飞书推送失败 |
| 3 | 存在 CRITICAL 级别告警 |

## Docker

```bash
docker build -t cert-watchdog .
docker run --rm -v ./config.yaml:/app/config.yaml cert-watchdog --dry-run

# exporter 模式
docker run -d -p 9115:9115 -v ./config.yaml:/app/config.yaml \
  cert-watchdog exporter --port 9115
```
