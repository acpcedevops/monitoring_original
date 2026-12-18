#!/usr/bin/env bash
set -euo pipefail

VERSION="1.9.1"
ARCH=$(uname -m)
case "$ARCH" in
  x86_64) PKGARCH="amd64" ;;
  aarch64) PKGARCH="arm64" ;;
  *) echo "Unsupported arch: $ARCH"; exit 1 ;;
esac

echo ">>> Prerequisites"
sudo apt update -y
sudo apt install -y wget curl

echo ">>> Create user"
if ! id -u node_exporter >/dev/null 2>&1; then
  sudo useradd --no-create-home --shell /bin/false node_exporter
fi

echo ">>> Download node_exporter v${VERSION}"
TARBALL="node_exporter-${VERSION}.linux-${PKGARCH}.tar.gz"
wget -q "https://github.com/prometheus/node_exporter/releases/download/v${VERSION}/${TARBALL}" -O "/tmp/${TARBALL}"

echo ">>> Install binary"
sudo tar -xzf "/tmp/${TARBALL}" -C /tmp
sudo install -m 755 "/tmp/node_exporter-${VERSION}.linux-${PKGARCH}/node_exporter" /usr/local/bin/node_exporter
sudo chown node_exporter:node_exporter /usr/local/bin/node_exporter

echo ">>> Write systemd unit"
sudo tee /etc/systemd/system/node_exporter.service >/dev/null <<'EOF'
[Unit]
Description=Prometheus Node Exporter
Wants=network-online.target
After=network-online.target

[Service]
User=node_exporter
Group=node_exporter
Type=simple
ExecStart=/usr/local/bin/node_exporter --path.rootfs=/
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF

echo ">>> Start service"
sudo systemctl daemon-reload
sudo systemctl enable --now node_exporter

echo ">>> Verify"
sudo systemctl status node_exporter --no-pager || true
curl -s http://localhost:9100/metrics | head -n 10
echo "DONE"
