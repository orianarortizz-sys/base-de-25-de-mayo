#!/bin/bash
# Instala Dispensas como servicio en la Raspberry Pi (o cualquier Linux con systemd)
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
USUARIO="$(whoami)"
cd "$DIR"
echo "== Instalando dependencias =="
sudo apt-get update -y && sudo apt-get install -y python3-venv
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt
if [ ! -f .env ]; then
  echo "== Configuración =="
  read -rp "Contraseña para entrar a la app: " PASS
  read -rp "Clave de la API de Anthropic (sk-ant-...): " KEY
  SECRET=$(python3 -c "import secrets;print(secrets.token_hex(24))")
  printf "APP_PASSWORD=%s\nANTHROPIC_API_KEY=%s\nSECRET_KEY=%s\nPORT=8090\nMODEL=claude-sonnet-5-5\n" "$PASS" "$KEY" "$SECRET" > .env
  chmod 600 .env
fi
echo "== Creando el servicio =="
sudo tee /etc/systemd/system/dispensas.service >/dev/null <<EOT
[Unit]
Description=Dispensas
After=network-online.target
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/python $DIR/app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOT
sudo systemctl daemon-reload
sudo systemctl enable --now dispensas
sleep 2
IP=$(hostname -I | awk '{print $1}')
echo ""
echo "Listo. Abrí http://$IP:8090 desde cualquier PC o celular de la red."
