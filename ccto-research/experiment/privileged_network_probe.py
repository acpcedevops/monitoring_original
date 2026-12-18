import json
import os
import sys
from pathlib import Path


def probe(pid):
    try:
        namespace = os.readlink(Path("/proc") / str(pid) / "ns" / "net")
        lines = (Path("/proc") / str(pid) / "net" / "dev").read_text(encoding="utf-8").splitlines()[2:]
        interfaces = {}
        for line in lines:
            fields = line.split()
            if len(fields) < 17:
                continue
            interfaces[fields[0].rstrip(":")] = {"rx": int(fields[1]), "tx": int(fields[9])}
        return {
            "status": "VERIFIED",
            "network_namespace": namespace,
            "interfaces": interfaces,
            "rx_bytes": sum(item["rx"] for item in interfaces.values()),
            "tx_bytes": sum(item["tx"] for item in interfaces.values()),
        }
    except (OSError, PermissionError, ValueError) as exc:
        return {"status": "NOT_VERIFIED", "error": str(exc), "interfaces": {}}


def main():
    print(json.dumps({pid: probe(pid) for pid in sys.argv[1:] if pid.isdigit()}, sort_keys=True))


if __name__ == "__main__":
    main()
