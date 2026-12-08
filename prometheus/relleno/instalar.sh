#!/usr/bin/bash
# Instala el servicio relleno-prometheus. Uso, desde la cuenta que corre recuperar-buffer:
#   sudo bash prometheus/relleno/instalar.sh
set -euo pipefail

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CODIGO=/usr/local/libexec/relleno-prometheus
COLA=/var/spool/relleno-prometheus
UNIDADES=/etc/systemd/system

[ "$(id -u)" -eq 0 ] || { echo "Correlo con sudo." >&2; exit 1; }
USUARIO="${SUDO_USER:-}"
[ -n "$USUARIO" ] && [ "$USUARIO" != root ] || { echo "Correlo con sudo desde tu cuenta, no como root." >&2; exit 1; }
id prometheus >/dev/null || { echo "No existe el usuario prometheus." >&2; exit 1; }
[ -x /usr/local/bin/promtool ] || { echo "Falta /usr/local/bin/promtool." >&2; exit 1; }
[ -d /var/lib/prometheus ] || { echo "Falta /var/lib/prometheus." >&2; exit 1; }

# el codigo que corre como prometheus es una copia de root: editar el repositorio no lo cambia
install -d -o root -g root -m 0755 "$CODIGO"
install -o root -g root -m 0644 "$AQUI/cargar_bloques.py" "$CODIGO/cargar_bloques.py"
echo "Copiado cargar_bloques.py a $CODIGO"

# cola: la escribe $USUARIO y la lee el grupo prometheus; nadie mas entra
install -d -o "$USUARIO" -g prometheus -m 2770 "$COLA"
echo "Creada la cola $COLA ($USUARIO:prometheus, 2770)"

install -o root -g root -m 0644 "$AQUI/relleno-prometheus.service" "$AQUI/relleno-prometheus.timer" "$UNIDADES/"
systemctl daemon-reload
systemctl enable --now relleno-prometheus.timer
echo "Instalado y activo relleno-prometheus.timer (cada 30 min)."
echo "Para traer tambien lo recuperado de los ultimos 30 dias: python3 analisis/relleno_prometheus.py --historico"
