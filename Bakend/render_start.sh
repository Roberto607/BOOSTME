#!/usr/bin/env bash
set -euo pipefail
trap 'status=$?; echo "Error: comando de inicio fallido en la línea ${LINENO} (código ${status})"; exit "$status"' ERR

cd "$(dirname "$0")"

export PORT="${PORT:-8000}"
: "${DJANGO_SUPERUSER_PASSWORD:?DJANGO_SUPERUSER_PASSWORD must be set}"

echo "Iniciando aplicación en el puerto $PORT"

echo "Ejecutando migraciones..."
python manage.py migrate --noinput

echo "Recolectando archivos estáticos..."
python manage.py collectstatic --noinput

echo "Verificando superusuario..."
python scripts/create_superuser_no_signals.py

echo "Iniciando servidor Gunicorn..."
exec gunicorn Bakend.wsgi:application --bind "0.0.0.0:$PORT" --workers "${WEB_CONCURRENCY:-2}" --timeout 120
