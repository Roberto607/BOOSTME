# Despliegue de RiseMe

## Render

El archivo `render.yaml` define la API Django, el frontend estático y una base
PostgreSQL persistente. En Render, selecciona **New > Blueprint**, conecta este
repositorio y confirma la creación de los servicios.

El blueprint genera `SECRET_KEY` y la contraseña inicial del administrador.
Guarda ambas desde el panel de Render. El usuario inicial es `admin`; cambia
su contraseña después del primer inicio de sesión en `/admin/`.

La API usa el plan gratuito, que puede suspenderse por inactividad y tardar en
responder al primer acceso. Para disponibilidad continua, cambia el plan del
servicio `riseme-backend` a uno de pago. PostgreSQL está configurado como
`basic-256mb` para conservar los datos; este plan tiene costo mensual.

Las tareas de video pueden usar `YOUTUBE_API_KEY` (YouTube Data API v3) y las
tareas de video e imagen usan `PIXABAY_API_KEY` (Pixabay). Agrégalas
manualmente en **Environment** del servicio `riseme-backend`; sus valores no
se sincronizan desde `render.yaml`. Cuando Pixabay está disponible, los planes
usan imágenes para llenar los espacios que quedan después de sus videos, sin
cambiar la cantidad de videos ni la cuota diaria. Si faltan imágenes, esos
espacios se completan con las tareas internas configuradas para el plan.

Después del despliegue, configura correo y cualquier credencial blockchain
necesaria en las variables de entorno del servicio `riseme-backend`. Para
actualizar los nombres de dominio, cambia `FRONTEND_URL`, `BACKEND_URL`,
`ALLOWED_HOSTS` y `VITE_API_URL` en el blueprint y en Render.

La comprobación horaria de planes vencidos es opcional en Render: crea un
servicio **Cron Job** con raíz `Bakend`, comando de compilación
`pip install -r requirements.txt` y comando de inicio
`python manage.py notify_expired_plans`. Dale el mismo `DATABASE_URL` que al
backend. Si se configura como servicio persistente, el Cron Job puede generar
cargos adicionales.

## Despliegue en un VPS

La configuración de producción usa Docker Compose, Caddy para HTTPS automático
y `riseme.store` como dominio principal. La aplicación y la API quedan bajo el
mismo origen; `www.riseme.store` redirige al dominio principal.

## Requisitos

- Un VPS Linux con Docker Engine y Docker Compose v2.
- El dominio `riseme.store` configurado en el proveedor DNS.
- Los puertos TCP 80 y 443 (y UDP 443, opcional para HTTP/3) permitidos en el
  firewall del VPS y del proveedor.

## DNS

En el proveedor del dominio, apunta `riseme.store` a la IPv4 pública del VPS
mediante un registro A. Para `www.riseme.store`, crea un CNAME hacia
`riseme.store` o un registro A a la misma dirección. Si configuras registros
AAAA, asegúrate de que el VPS acepte tráfico IPv6 en los puertos 80 y 443.

Caddy solicitará y renovará los certificados TLS automáticamente una vez que
el DNS apunte al VPS y los puertos sean accesibles.

## Configuración e inicio

Desde la raíz del repositorio en el VPS:

```sh
cp .env.production.example .env
```

Edita `.env` y sustituye todos los valores de ejemplo por secretos propios.
Genera `SECRET_KEY`, por ejemplo, con:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

No uses las credenciales de desarrollo ni compartas o subas `.env` al
repositorio. Para iniciar la aplicación:

```sh
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

Consulta el estado y los registros con:

```sh
docker compose -f compose.yaml -f compose.prod.yaml ps
docker compose -f compose.yaml -f compose.prod.yaml logs -f backend caddy
```

Abre <https://riseme.store>. Las migraciones y la creación inicial del
superusuario se ejecutan al iniciar el backend. Guarda de forma segura las
credenciales del administrador; el script solo crea la cuenta si aún no existe.
En Django Admin, el panel muestra avisos de nuevos registros, activaciones de
planes, bonos reclamados y planes vencidos. Un servicio de Docker revisa los
vencimientos cada hora.

## Actualizaciones y datos

Para desplegar cambios, actualiza el código y vuelve a ejecutar el comando
`up -d --build`. PostgreSQL, los archivos multimedia y los certificados de
Caddy se guardan en volúmenes de Docker. Configura copias de seguridad regulares
de `postgres_data` y `media_data` antes de actualizar o migrar el servidor.

No uses `docker compose down -v` en producción: elimina los datos persistentes.
