#!/bin/bash
# QB AI VPS installer — Ubuntu 24.04
# Usage: curl -fsSL https://raw.githubusercontent.com/ahnafdhrubo31-cell/whatsapp-ai-mvp/main/deploy-vps.sh | bash
set -e
export DEBIAN_FRONTEND=noninteractive

echo "=== QB AI VPS install start ==="

# 1) Packages
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git postgresql postgresql-contrib nginx ufw curl

# 2) App code
if [ -d /opt/qbai/.git ]; then
  cd /opt/qbai && git pull
else
  rm -rf /opt/qbai
  git clone https://github.com/ahnafdhrubo31-cell/whatsapp-ai-mvp.git /opt/qbai
fi
cd /opt/qbai

# 3) Python venv + deps
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

# 4) PostgreSQL database (local, permanent)
systemctl enable --now postgresql
DBPASS=$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='qbai'" | grep -q 1 || sudo -u postgres psql -c "CREATE USER qbai WITH PASSWORD '$DBPASS';"
sudo -u postgres psql -c "ALTER USER qbai WITH PASSWORD '$DBPASS';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='qbai'" | grep -q 1 || sudo -u postgres createdb -O qbai qbai

# 5) .env (only create if missing; never overwrite existing secrets)
if [ ! -f /opt/qbai/.env ]; then
  TOKEN_KEY=$(head -c 32 /dev/urandom | base64 | tr -d '\n')
  cat > /opt/qbai/.env <<EOF
DATABASE_URL=postgresql+psycopg://qbai:$DBPASS@localhost:5432/qbai
TOKEN_ENCRYPTION_KEY=$TOKEN_KEY
VERIFY_TOKEN=dhruba-verify-123
MOCK_MODE=false
SHOP_NAME=QB AI
DELIVERY_DHAKA=60
DELIVERY_OUTSIDE_DHAKA=120
GEMINI_MODEL=gemini-3.5-flash-lite
ADMIN_EMAIL=jahalam981@gmail.com
APP_BASE_URL=http://160.236.59.218
EOF
  chmod 600 /opt/qbai/.env
  echo "Created /opt/qbai/.env"
else
  echo ".env already exists, keeping it"
fi

# 6) systemd service
cat > /etc/systemd/system/qbai.service <<'EOF'
[Unit]
Description=QB AI WhatsApp Sales Agent
After=network.target postgresql.service

[Service]
WorkingDirectory=/opt/qbai
EnvironmentFile=/opt/qbai/.env
ExecStart=/opt/qbai/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now qbai

# 7) nginx reverse proxy on port 80
cat > /etc/nginx/sites-available/qbai <<'EOF'
server {
    listen 80 default_server;
    server_name _;
    client_max_body_size 20m;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
ln -sf /etc/nginx/sites-available/qbai /etc/nginx/sites-enabled/qbai
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx

# 8) Firewall: SSH + HTTP
ufw allow OpenSSH
ufw allow 80/tcp
ufw --force enable

sleep 3
echo "=== Health check ==="
curl -s http://127.0.0.1:8000/health || true
echo ""
echo "=== QB AI VPS install DONE ==="
echo "Open: http://160.236.59.218/health"
echo "Next: add GEMINI_API_KEY, WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID to /opt/qbai/.env then: systemctl restart qbai"
