#!/usr/bin/bash
# Quita todo lo que puso instalar.sh. Uso: sudo bash prometheus/relleno/desinstalar.sh
# Lo que ya se cargo se queda en Prometheus como cualquier otro dato.
set -uo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Correlo con sudo." >&2; exit 1; }

systemctl disable --now relleno-prometheus.timer 2>/dev/null
systemctl stop relleno-prometheus.service 2>/dev/null
rm -f /etc/systemd/system/relleno-prometheus.service /etc/systemd/system/relleno-prometheus.timer
systemctl daemon-reload
systemctl reset-failed relleno-prometheus.service relleno-prometheus.timer 2>/dev/null

rm -rf /usr/local/libexec/relleno-prometheus /var/spool/relleno-prometheus /var/lib/relleno-prometheus
echo "Quitados el servicio, el temporizador, el codigo, la cola y su carpeta de trabajo."
echo "analisis/relleno_prometheus.py deja de hacer algo solo, porque ya no existe la cola."
