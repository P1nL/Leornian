FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends docker.io ca-certificates iptables && rm -rf /var/lib/apt/lists/*
COPY wsl.conf /etc/wsl.conf
COPY start-engine /usr/local/sbin/leornian-start-engine
RUN chmod 755 /usr/local/sbin/leornian-start-engine
