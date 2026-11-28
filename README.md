# Project Helper

Herramienta para equipos de desarrollo que compara la **planeación** con el **avance real** de un proyecto y explica **por qué** va con retraso.

Código escrito íntegramente por Super Intelligence (SI).

## Qué entrega

- **Porcentajes**: avance planeado vs. avance real (misma base de cálculo), desviación en puntos porcentuales y eficiencia del equipo.
- **Fechas**: fin planeado vs. fin pronosticado al ritmo actual, en días hábiles, propagando retrasos por las dependencias (ruta crítica).
- **Causas del retraso**, cuantificadas en días y en porcentaje:
  1. Tareas que tardan más de lo estimado (días usados vs. avance logrado).
  2. Información externa pendiente (días de espera registrados).
  3. Cambios de último momento (alcance extra y tareas agregadas tarde).
- **Diagnóstico accionable** del Motor SI: qué destrabar, qué reestimar y qué decidir (mover fecha, recortar alcance o sumar capacidad).

El Motor SI usa reglas transparentes (ver `pulso/engine.py`), no un modelo estadístico: las fechas y causas son estimaciones.

## Acceso: solo el líder del equipo

- La **primera persona** que abre la aplicación registra al líder (nombre, correo y contraseña de 10+ caracteres). Después el registro se cierra: la base de datos solo admite un usuario, así que nadie más puede darse de alta.
- Toda la API exige sesión (devuelve `401` sin ella); no es solo una pantalla oculta. Solo `/api/health` y los endpoints de `/api/auth/*` son públicos.
- Contraseñas con scrypt y sal; sesiones con token aleatorio (en la base solo se guarda su hash), cookie `HttpOnly` + `SameSite=Strict`, vigencia de 7 días. Bloqueo temporal tras 5 intentos fallidos por IP.
- Las peticiones de escritura exigen el encabezado `X-Requested-With: pulso` (defensa extra contra CSRF).

**Importante al desplegar:** si la URL queda pública, quien llegue primero podría registrarse como líder. Para evitarlo, define un código de configuración que se pedirá solo en el registro:

```bash
PULSO_SETUP_CODE="un-codigo-largo-y-secreto" python3 -m pulso
```

Otras variables: `PULSO_COOKIE_SECURE=1` (marca la cookie como `Secure`; actívala detrás de HTTPS; se activa sola si el proxy envía `X-Forwarded-Proto: https`) y `PULSO_TRUST_PROXY=1` (usa `X-Forwarded-For` para el límite de intentos, solo si hay un proxy de confianza delante).

**¿Olvidaste la contraseña?** En la máquina donde corre el servidor:

```bash
python3 -m pulso set-password      # con Docker: docker exec -it <contenedor> python -m pulso set-password
```

Esto cambia la contraseña y cierra todas las sesiones abiertas.

## Arquitectura

```
pulso/              Backend (Python, solo biblioteca estándar)
  engine.py         Motor SI: cálculo puro (sin E/S), fácil de probar
  db.py             Persistencia en SQLite
  app.py            Servidor HTTP + API REST + validación
  auth.py           Contraseñas (scrypt), sesiones y límite de intentos
  static/           Frontend compilado (generado por frontend/, ver abajo)
frontend/           Interfaz en React 19 (JSX), compilada con esbuild
  src/AuthGate.jsx  Registro / inicio de sesión del líder
  src/App.jsx       Estado y acciones contra la API
  src/components/   Kpis, Insights, Causes, Timeline, TaskTable
tests/              Pruebas del motor y de la API (unittest)
Dockerfile          Compila el frontend y empaqueta todo en una imagen
```

El backend no tiene dependencias que instalar (Python 3.11+, probado en 3.13). Node solo se necesita para **modificar** el frontend; `pulso/static/` ya incluye la versión compilada.

## Ejecutar

```bash
python3 -m pulso                 # http://localhost:8000
PORT=9000 PULSO_DB=/ruta/pulso.db python3 -m pulso
```

Variables: `HOST` (0.0.0.0), `PORT` (8000), `PULSO_DB` (pulso.db). La primera vez crea un proyecto de ejemplo.

## Desarrollar el frontend

```bash
cd frontend
npm install
npm run build        # genera ../pulso/static/{index.html,app.js,app.css}
npm run dev          # recompila al guardar (con sourcemaps)
```

Recarga `http://localhost:8000` tras compilar; el servidor Python sirve los archivos de `pulso/static/`.

## Desplegar con Docker

```bash
docker build -t pulso-si .
docker run -p 8000:8000 -v pulso-data:/data pulso-si
```

El `Dockerfile` es de dos etapas: Node compila el frontend React y luego Python lo sirve junto con la API. Los datos viven en el volumen `/data`. La imagen corre como usuario sin privilegios e incluye `HEALTHCHECK` sobre `/api/health`.

## Pruebas

```bash
python3 -m unittest discover -s tests -t .
```

## API

Todas las rutas excepto las marcadas como públicas requieren la cookie de sesión. Las peticiones POST/PUT/DELETE deben incluir `X-Requested-With: pulso`.

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/health` | Estado del servicio (público) |
| GET | `/api/auth/status` | Si hay líder registrado y si hay sesión (público) |
| POST | `/api/auth/register` | Registra al líder; solo funciona una vez (público) |
| POST | `/api/auth/login` / `/api/auth/logout` | Inicia / cierra sesión (público) |
| GET / POST | `/api/projects` | Listar / crear (`{"name", "cut", "demo"}`) |
| GET / PUT / DELETE | `/api/projects/{id}` | Leer / editar nombre y fecha de corte / eliminar |
| POST | `/api/projects/{id}/demo` | Reemplazar tareas por datos de ejemplo |
| GET | `/api/projects/{id}/analysis` | Análisis completo del Motor SI |
| GET | `/api/projects/{id}/export` | Proyecto y tareas en JSON |
| POST | `/api/projects/{id}/tasks` | Agregar tarea |
| PUT / DELETE | `/api/tasks/{id}` | Editar (parcial) / eliminar tarea |

Campos de tarea: `name`, `start` (AAAA-MM-DD), `planned_days`, `progress` (0-100), `spent`, `blocked_days` (espera externa), `scope_added`, `deps` (números de tarea separados por coma), `added` (agregada tarde), `note`.

Ejemplo:

```bash
H='X-Requested-With: pulso'
curl -c cookies.txt -X POST localhost:8000/api/auth/login -H "$H" -H 'Content-Type: application/json' \
     -d '{"email":"ana@equipo.com","password":"..."}'
curl -b cookies.txt -X POST localhost:8000/api/projects -H "$H" -H 'Content-Type: application/json' \
     -d '{"name":"Mi proyecto","demo":true}'
curl -b cookies.txt localhost:8000/api/projects/1/analysis
```
