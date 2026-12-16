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

## Iniciar y cerrar un turno desde Flutter

1. En Control, entra con una cuenta de administrador, selecciona la unidad y pulsa **Generar código de turno**. Indica nombre, folio y placas. Si ya existe una asignación manual, debe coincidir con el responsable autorizado.
2. Entrega el código de 10 caracteres al conductor. Vence en 15 minutos. Volver a generarlo sustituye los códigos anteriores del mismo folio, placa o unidad.
3. En **Modo conductor** introduce el folio y el código. Al aceptarlos, el servidor registra la hora y la unidad. El mapa del conductor consulta la misma telemetría que Control. La opción **Demo local de INE y QR** sirve para practicar por separado.
4. En **Turnos** aparecen los ingresos activos y los 50 cierres más recientes. La ficha de la unidad muestra quién está en turno. Para salir, pulsa **Finalizar turno** en la app o en Control como administrador. El historial conserva la hora de salida. Una asignación manual previa sigue disponible al cerrar el turno.

El token se conserva en memoria y caduca a las ocho horas. Si se cierra el proceso de la app sin registrar la salida, el administrador puede finalizar el turno en Control. Solo se admite un turno activo por folio, placa y unidad.

Con una API local, Flutter usa Control en `http://10.0.2.2:5080` para el emulador Android y `http://127.0.0.1:5080` para el simulador iOS del mismo Mac. Para teléfonos físicos u otro servidor, configura `--dart-define=ZENTRYX_CONTROL_URL=https://tu-servidor` con la URL del backend integrado. Las operaciones del conductor usan `/v1/driver/shifts`, `/v1/driver/shift` y `/v1/driver/shift/end` con un token independiente de las sesiones del panel. El SOS y la captura de INE son simulaciones locales.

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
