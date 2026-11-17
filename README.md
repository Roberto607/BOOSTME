# Boostme en Docker Desktop

## Requisitos

- Docker Desktop iniciado con Docker Compose v2.

## Iniciar en Windows

Desde PowerShell, en la carpeta raíz del proyecto:

```powershell
Copy-Item .env.example .env
```

Edita `.env` y cambia `SECRET_KEY` y `DJANGO_SUPERUSER_PASSWORD`. El Compose
anterior de este proyecto inicializaba PostgreSQL con la contraseña `2025`;
conserva ese valor si quieres reutilizar su volumen y sus datos. En una
instalación nueva, define una contraseña propia antes de iniciar. Después:

```powershell
docker compose up --build
```

Abre <http://localhost:8080>. La API se sirve bajo el mismo origen; PostgreSQL
y los archivos multimedia se conservan en volúmenes de Docker. El usuario
administrador se crea al iniciar el backend con las credenciales de `.env`.

Para consultar los registros:

```powershell
docker compose logs -f backend
```

Detén los servicios con `Ctrl+C` o `docker compose down`. Los volúmenes se
conservan; `docker compose down -v` los elimina, incluida la base de datos y
los archivos multimedia.

Puedes añadir a `.env` las credenciales de correo y de servicios blockchain
que ya utilizas en Render. No copies `DATABASE_URL` de Render: Compose conecta
el backend al PostgreSQL local.

Esta configuración es para desarrollo local por HTTP. El despliegue existente
en Render sigue usando sus propias variables de entorno y configuración.
