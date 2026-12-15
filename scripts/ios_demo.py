"""Launch the shared fleet demo or integration test in an iPhone simulator."""

import argparse
import json
import subprocess
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]


def select_iphone(devices, udid=None):
    phones = [
        device
        for runtime, group in devices.items()
        if ".iOS-" in runtime
        for device in group
        if device["name"].startswith("iPhone")
        and device.get("isAvailable", True)
        and (udid is None or device["udid"] == udid)
    ]
    if not phones:
        raise SystemExit("No hay un iPhone disponible. Revisa los simuladores de Xcode y el UDID.")
    return next((phone for phone in phones if phone["state"] == "Booted"), phones[-1])


def run_flutter(device_id, test):
    from mock_server import MockApiHandler

    # Let the OS allocate a free port. Only the Mac and its simulator need access.
    with ThreadingHTTPServer(("127.0.0.1", 0), MockApiHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            action = ["test", "integration_test/fleet_test.dart"] if test else ["run"]
            return subprocess.call(
                ["flutter", *action, "-d", device_id, f"--dart-define=ZENTRYX_API_BASE_URL={url}"],
                cwd=ROOT / "mobile",
            )
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--udid", help="Identificador del iPhone simulado")
    parser.add_argument("--test", action="store_true", help="Ejecutar la prueba de flota")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("El simulador de iOS requiere un Mac con Xcode.")
    simctl = ["xcrun", "simctl"]
    raw = subprocess.check_output([*simctl, "list", "devices", "available", "--json"])
    phone = select_iphone(json.loads(raw)["devices"], args.udid)
    device_id = phone["udid"]
    print(f"Zentryx en {phone['name']} ({device_id})", flush=True)
    subprocess.run([*simctl, "bootstatus", device_id, "-b"], check=True)
    if not args.test:
        subprocess.run(["open", "-a", "Simulator", "--args", "-CurrentDeviceUDID", device_id],
                       check=True)
    return run_flutter(device_id, args.test)


if __name__ == "__main__":
    sys.exit(main())
