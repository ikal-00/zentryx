# Zentryx Control

## Arranque local

Desde la raíz del repositorio, con Python 3.12 o posterior y Flask 3.1 instalado, ejecuta `python -m control`. Abre [el panel local](http://127.0.0.1:5080) y selecciona **Crear el primer administrador**. Usa una contraseña de 12 a 256 caracteres. El registro inicial se cierra al crear la primera cuenta. Para crear usuarios adicionales abre el perfil, arriba a la derecha. El rol de consulta permite ver los responsables y folios. El rol administrador también puede modificar asignaciones y crear cuentas.

Por defecto arranca una instancia propia del simulador de ocho unidades. Para compartir la posición de las unidades con el emulador Android, inicia primero el servidor de telemetría de la app en el puerto 5051 y ejecuta desde PowerShell:

```powershell
$env:CONTROL_API = "http://127.0.0.1:5051"
python -m control
```

El proceso local lee la flota, rutas, estaciones y alertas de esa API. Los cambios de personal se guardan en SQLite en `control/instance/control.sqlite3`. El directorio está excluido de Git y del contexto Docker. El servidor de desarrollo escucha en la interfaz local.

## Integración en la API principal

Para que el propio backend Flask sirva la página y sea la autoridad de las asignaciones, define `CONTROL_DB` con la ruta absoluta a la base SQLite en un directorio privado persistente y escribible por el servicio. Si usas contenedores, monta el directorio completo en un volumen. Ejecuta `python -m control create-admin` en ese entorno para crear la cuenta inicial desde consola. Inicia el backend habitual y sirve el sitio por HTTPS. La configuración integrada usa cookies Secure y deshabilita el alta inicial desde la web. Si usas un proxy, conserva el host y el esquema HTTPS en las solicitudes que recibe la aplicación.

Las asignaciones se crean manualmente en la ficha de cada unidad. El folio identifica a un operador y solo puede estar activo en una unidad a la vez. La verificación simulada del conductor en Flutter es independiente. Usa datos de prueba en la demo.

## API privada

Las operaciones de escritura reciben JSON. El navegador recibe una cookie HttpOnly con SameSite Strict mediante `POST /v1/control/login`. Otros clientes pueden enviar `username` y `password` a `POST /v1/control/token` y usar el valor de `access_token` como `Authorization: Bearer <token>`. El token vence en ocho horas. Para revocarlo usa `POST /v1/control/logout` con un objeto JSON vacío. Los hashes de las contraseñas usan scrypt. La base guarda únicamente el resumen SHA-256 de cada token aleatorio.

| Método | Ruta | Operación |
| --- | --- | --- |
| GET | `/v1/control/vehicles/{vehicle_id}/assignment` | Devuelve `assignment` con nombre, folio y versión, o `null`. |
| PUT | Misma ruta | Administrador. Envía `operator` y `folio`. Al editar incluye la `version` obtenida al consultar. |
| DELETE | Misma ruta | Administrador. Envía la `version` vigente. |
| POST | `/v1/control/users` | Administrador. Envía `display_name`, `username`, `password` y `role` (`admin` o `viewer`). |

Un conflicto de versión o folio devuelve 409. Consulta de nuevo la asignación antes de reintentar. Las consultas públicas de vehículos conservan su contrato de telemetría.

Para comprobar los permisos y la simulación ejecuta `python -m unittest control.test_control backend.tests.test_fleet`.
