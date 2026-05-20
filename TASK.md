# Cert Watchdog — 证书过期预警系统

## 目标
构建一个 Python CLI 工具，定期检测各类证书/域名的到期时间，按阈值分级告警，并通过飞书 Webhook 推送富文本卡片消息。

## 项目结构
```
cert-watchdog/
├── config.yaml          # 配置文件（目标列表、阈值、飞书 Webhook）
├── config.example.yaml  # 示例配置
├── cert_watchdog/
│   ├── __init__.py
│   ├── main.py          # CLI 入口 (argparse)
│   ├── checker.py       # 核心检测逻辑
│   ├── k8s.py           # K8s 证书检测
│   ├── tls.py           # HTTPS/TLS 证书检测
│   ├── domain.py        # 域名 WHOIS 到期检测
│   ├── feishu.py        # 飞书推送
│   └── models.py        # 数据模型
├── requirements.txt
├── README.md
└── Dockerfile           # 可选容器化
```

## 检测分类

### 1. HTTPS/TLS 证书 (`tls.py`)
- 通过 SSL socket 连接目标 host:port
- 解析证书链，获取 notAfter
- 支持 SNI
- 超时处理（默认 10s）

### 2. K8s 证书 (`k8s.py`)
- 方式 A：解析 kubeconfig 文件中内嵌/引用的证书
- 方式 B：通过 `kubectl` 命令获取证书信息（需 kubectl 可用）
- 方式 C：直接读取 PEM 文件路径列表
- 检测项：apiserver、etcd、kubelet 客户端/服务端证书、front-proxy 等
- 支持多集群

### 3. 域名到期 (`domain.py`)
- WHOIS 查询域名注册到期日期
- 支持多种 TLD（.com/.cn/.io/.org/.net 等）
- 使用 python-whois 库
- 处理 WHOIS 限流/失败重试

## 告警分级
| 级别 | 天数 | 颜色 | 标签 |
|------|------|------|------|
| 🔴 CRITICAL | ≤0（已过期） | red | 已过期 |
| 🟠 URGENT | 1-7 天 | orange | 紧急 |
| 🟡 WARNING | 8-14 天 | yellow | 警告 |
| 🔵 NOTICE | 15-30 天 | blue | 注意 |
| ✅ OK | >30 天 | green | 正常 |

## 飞书推送 (`feishu.py`)
- 使用飞书自定义机器人 Webhook（`https://open.feishu.cn/open-apis/bot/v2/hook/xxx`）
- 消息格式：**互动卡片（interactive card）**
- 卡片内容：
  - 标题：🔐 证书到期预警报告 — YYYY-MM-DD
  - 分类展示（K8s / HTTPS / 域名）
  - 每项显示：名称、到期日期、剩余天数、级别标签
  - 仅推送 WARNING 及以上（可配置）
  - 底部统计：总检测数 / 异常数 / 最近到期
- 支持签名校验（可选，secret 配置）

## 配置文件 (`config.yaml`)
```yaml
# 告警阈值（天）
thresholds:
  critical: 0
  urgent: 7
  warning: 14
  notice: 30

# 飞书 Webhook
feishu:
  webhook_url: "https://open.feishu.cn/open-apis/bot/v2/hook/YOUR_HOOK_ID"
  secret: ""  # 可选签名密钥
  min_level: "warning"  # 最低推送级别: critical/urgent/warning/notice/ok

# HTTPS/TLS 检测目标
tls:
  timeout: 10
  targets:
    - host: "example.com"
      port: 443
      name: "主站"
    - host: "api.example.com"
      port: 443
      name: "API 网关"

# K8s 证书检测
kubernetes:
  clusters:
    - name: "prod-cluster"
      # 方式一：kubeconfig
      kubeconfig: "~/.kube/config"
      # 方式二：PEM 文件列表
      pem_files:
        - path: "/etc/kubernetes/pki/apiserver.crt"
          name: "apiserver"
        - path: "/etc/kubernetes/pki/etcd/server.crt"
          name: "etcd-server"

# 域名到期检测
domains:
  targets:
    - domain: "example.com"
      name: "主域名"
    - domain: "example.cn"
      name: "中国域名"
```

## CLI 接口
```bash
# 完整检测 + 飞书推送
python -m cert_watchdog

# 只检测 TLS
python -m cert_watchdog --type tls

# 只检测 K8s
python -m cert_watchdog --type k8s

# 只检测域名
python -m cert_watchdog --type domain

# 本地预览（不推送）
python -m cert_watchdog --dry-run

# 指定配置文件
python -m cert_watchdog --config /path/to/config.yaml

# JSON 输出
python -m cert_watchdog --output json

# 详细日志
python -m cert_watchdog -v
```

## 技术要求
- Python 3.9+
- 依赖：cryptography, python-whois, requests, PyYAML, rich（终端美化）
- 标准 logging 模块
- 类型注解（dataclass / TypedDict）
- 完整 docstring
- 错误处理：单项失败不阻塞整体，记录错误继续
- 输出同时支持终端 Rich 表格和 JSON

## Dockerfile（可选）
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "-m", "cert_watchdog"]
```

## 注意事项
1. 所有时间使用 UTC，显示时标注时区
2. WHOIS 查询有频率限制，添加适当延时（1-2s between queries）
3. K8s PEM 检测支持证书链（解析所有证书取最早到期）
4. TLS 检测处理自签名证书（不校验信任链，只读到期时间）
5. 飞书卡片消息有长度限制，超长时分批发送
6. 配置文件不存在时自动生成示例配置
