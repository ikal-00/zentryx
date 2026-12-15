# Zentryx Mobile

Cliente móvil nativo multiplataforma de Zentryx construido con Flutter.

`mobile/` implementa el MVP de pasajero en paralelo con `app/` (Flet). El backend, contratos HTTP, PostgreSQL/PostGIS, Docker y Tailscale no cambian.

## Objetivo

- iOS y Android con una sola base de código.
- Mapa, Línea 2, estaciones, unidad, ETA, heading, ocupación y alertas consumiendo `/v1`.
- Diseño inspirado en Human Interface Guidelines usando identidad visual propia de Zentryx/Mexibús.
- Animaciones funcionales y suaves sin comprometer batería o estabilidad.
- Mantener la app utilizable cuando la API se desconecta mostrando el último estado válido.

## Demo de flota en iOS

En un Mac con Flutter, Python 3.10 o posterior, Xcode y un simulador de iPhone instalado, ejecuta desde la raíz del repositorio:

```bash
python3 scripts/ios_demo.py
```

El comando busca un iPhone simulado encendido o inicia uno disponible, levanta la API local en un puerto libre y abre Zentryx. Mantén la terminal abierta. Pulsa `r` para recargar Flutter y `q` para cerrar la sesión y el servidor. Puedes elegir el simulador con `--udid <identificador>` de `xcrun simctl list devices available`.

Para verificar en el simulador las ocho unidades, las llegadas, el seguimiento y el regreso a la estación, ejecuta `python3 scripts/ios_demo.py --test`. Es la misma prueba del flujo de macOS.

Un iPhone físico requiere firma en Xcode y una API accesible desde el teléfono. En `mobile/`, ejecuta `flutter run -d <id-del-iPhone> --dart-define=ZENTRYX_API_BASE_URL=<URL-del-servidor>`. La dirección de bucle local del simulador no conecta el iPhone físico al Mac.

## Demo de flota en Android Studio

Con el emulador iniciado, ejecuta desde la raíz del repositorio en PowerShell:

```powershell
$env:HOST = "127.0.0.1"
$env:PORT = "5051"
python -X utf8 scripts/mock_server.py
```

En otra terminal desde `mobile/`, ejecuta `flutter run -d emulator-5554 --dart-define=ZENTRYX_API_BASE_URL=http://10.0.2.2:5051`. Ajusta el identificador según `flutter devices`. Si ya hay un simulador en ese puerto, reutilízalo.

## Probar la flota en ambas plataformas

En modo pasajero, abre **Unidades** para seguir un autobús o ver toda la línea. Selecciona una estación en el mapa o en el listado para consultar hasta tres llegadas por sentido. Toca un tiempo para seguir la unidad y usa **Mi estación** para volver. La selección es temporal y manual, sin GPS del teléfono.

## Backend compartido

Para usar el servidor privado, configura `ZENTRYX_API_BASE_URL` con esta dirección:

```text
http://100.72.215.34:5000
```

Esa dirección solo es alcanzable cuando Tailscale está conectado.

## Ejecutar

Con Flutter 3.24+ instalado:

```bash
cd mobile
./bootstrap.sh
flutter run --dart-define=ZENTRYX_API_BASE_URL=http://100.72.215.34:5000
```

`bootstrap.sh` genera una vez el scaffold estándar iOS/Android si hace falta, instala dependencias, ejecuta el analyzer y corre los tests.

También puede hacerse manualmente:

```bash
flutter create . --platforms=ios,android --org com.zentryx --project-name zentryx_mobile
rm -f test/widget_test.dart
flutter pub get
flutter run
```

Los archivos de `lib/` son la implementación de Zentryx y deben conservarse.

## Estructura

```text
lib/
  app/            configuración global y lifecycle
  core/           red y configuración
  design_system/  tokens, tema y marca visual
  features/
    transit/
      application/ estado y polling
      data/        acceso a la API y caché
      domain/      modelos del contrato v1
      presentation/ mapa, HUD, navegación de ruta y animaciones
```

El contrato funcional continúa siendo `../contracts/api_v1.md`.

## Rendimiento

- Ruta y estaciones se cachean en memoria porque son datos estáticos durante una sesión.
- La posición del vehículo se consulta cada 2 s y se interpola visualmente entre muestras.
- El heading usa la rotación más corta para evitar giros visuales de 360°.
- El polling se pausa cuando la app entra en segundo plano y se refresca al volver.
- Los componentes con blur/animación están aislados con `RepaintBoundary` cuando aporta valor.

## CI móvil

`.github/workflows/mobile-flutter.yml` valida la rama móvil en GitHub Actions:

- `flutter analyze`
- `flutter test`
- APK Android debug
- build iOS para simulador

Los builds exitosos publican artefactos temporales `zentryx-android-debug` y `zentryx-ios-simulator` durante 7 días.

## Estado de migración

La paridad funcional del MVP de pasajero está implementada en código y validada por analyzer/tests/builds. `app/` permanece como respaldo hasta completar una prueba manual corta en un iPhone y un Android reales antes de retirarlo.

Consulta [PARITY.md](PARITY.md) para la lista de funciones y el gate de retiro de Flet.
