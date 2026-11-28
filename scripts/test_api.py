"""Testet die Endpunkte der lokalen Autodarts Board Manager API.

Aufruf:
    python scripts/test_api.py <board-ip> [--port 3180] [--actions]

Ohne --actions werden nur lesende GET-Anfragen geschickt.
Mit --actions werden zusätzlich reset, stop und start ausgelöst
(genau wie die Buttons der Integration). Danach läuft die Erkennung wieder.
Nur Python-Standardbibliothek, keine Installation nötig.
"""
import argparse
import json
import time
import urllib.error
import urllib.request

GET_ENDPOINTS = ["/api/state", "/api/system", "/api/config"]

# Gleiche Endpunkte und Methoden wie in button.py
ACTION_ENDPOINTS = [
    ("/api/reset", "POST"),
    ("/api/stop", "PUT"),
    ("/api/start", "PUT"),
]

# Diese Felder werden nicht ausgegeben (z. B. auth.apiKey aus /api/config)
SECRET_HINTS = ("key", "token", "secret", "password", "cert")


def mask_secrets(value):
    if isinstance(value, dict):
        return {
            k: "***" if any(h in k.lower() for h in SECRET_HINTS) else mask_secrets(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [mask_secrets(v) for v in value]
    return value


def request(url, method):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError) as err:
        return None, str(getattr(err, "reason", err))


def show_body(body, limit):
    try:
        text = json.dumps(mask_secrets(json.loads(body)), indent=2, ensure_ascii=False)
    except ValueError:
        text = body
    if len(text) > limit:
        text = text[:limit] + f"\n... ({len(text) - limit} Zeichen gekürzt)"
    if text.strip():
        print("    " + text.replace("\n", "\n    "))


def check(base, path, method, limit):
    status, body = request(base + path, method)
    ok = status is not None and 200 <= status < 300
    print(f"[{'OK ' if ok else 'ERR'}] {method:4} {path:12} -> {status or 'keine Verbindung'}")
    if status is None:
        print(f"    {body}")
    else:
        show_body(body, limit)

    # Bei 404/405 testen, ob der Endpunkt mit einer anderen Methode antwortet
    if method != "GET" and status in (404, 405):
        for other in ("PUT", "POST"):
            if other != method:
                other_status, _ = request(base + path, other)
                print(f"    Gegenprobe {other} {path} -> {other_status or 'keine Verbindung'}")
    return ok


def main():
    parser = argparse.ArgumentParser(description="Autodarts Board Manager API testen")
    parser.add_argument("ip", help="IP-Adresse des Autodarts-PCs")
    parser.add_argument("--port", type=int, default=3180)
    parser.add_argument("--actions", action="store_true",
                        help="auch reset/stop/start auslösen (verändert den Board-Zustand)")
    parser.add_argument("--limit", type=int, default=1500,
                        help="maximale Zeichen pro Antwort in der Ausgabe")
    args = parser.parse_args()

    base = f"http://{args.ip}:{args.port}"
    print(f"Teste {base}\n")

    results = [check(base, path, "GET", args.limit) for path in GET_ENDPOINTS]

    if args.actions:
        print()
        for path, method in ACTION_ENDPOINTS:
            results.append(check(base, path, method, args.limit))
            time.sleep(1)
        print()
        results.append(check(base, "/api/state", "GET", args.limit))

    print(f"\n{sum(results)}/{len(results)} Anfragen erfolgreich")


if __name__ == "__main__":
    main()
