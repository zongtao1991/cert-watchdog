FROM python:3.11-slim

LABEL maintainer="zongtao"
LABEL description="cert-watchdog — 证书过期预警系统"

WORKDIR /app

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制源码
COPY cert_watchdog/ cert_watchdog/
COPY config.example.yaml .

# 默认配置文件挂载点
VOLUME ["/app/config.yaml"]

# Prometheus exporter 端口
EXPOSE 9115

ENTRYPOINT ["python", "-m", "cert_watchdog"]
CMD ["--config", "/app/config.yaml"]
