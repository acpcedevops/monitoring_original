import json
import time
import urllib.error
import urllib.parse
import urllib.request


class VictoriaMetricsClient:
    def __init__(self, base_url="http://localhost:8428", timeout=15.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path, params=None):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        request = urllib.request.Request(url, headers={"User-Agent": "ccto-research/1.0"})
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            body = response.read()
            status = response.status
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        return body, status, duration_ms, url

    def health(self):
        body, status, duration_ms, url = self._get("/health")
        return {"body": body.decode("utf-8", "replace"), "status": status, "duration_ms": duration_ms, "url": url}

    def query(self, query, timestamp=None):
        params = {"query": query}
        if timestamp is not None:
            params["time"] = timestamp
        body, status, duration_ms, url = self._get("/api/v1/query", params)
        return {"payload": json.loads(body.decode("utf-8")), "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}

    def query_range(self, query, start, end, step):
        params = {"query": query, "start": start, "end": end, "step": step}
        body, status, duration_ms, url = self._get("/api/v1/query_range", params)
        return {"payload": json.loads(body.decode("utf-8")), "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}

    def export(self, match, start, end):
        params = [("match[]", item) for item in match] + [("start", start), ("end", end)]
        body, status, duration_ms, url = self._get("/api/v1/export", params)
        lines = []
        for line in body.decode("utf-8").splitlines():
            if line.strip():
                lines.append(json.loads(line))
        return {"payload": lines, "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}

    def metrics(self):
        body, status, duration_ms, url = self._get("/metrics")
        return {"text": body.decode("utf-8", "replace"), "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}

    def tsdb_status(self):
        body, status, duration_ms, url = self._get("/api/v1/status/tsdb")
        return {"payload": json.loads(body.decode("utf-8")), "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}

    def version_metrics(self):
        body, status, duration_ms, url = self._get("/metrics")
        text = body.decode("utf-8", "replace")
        versions = {}
        for line in text.splitlines():
            if line.startswith("vm_app_version{"):
                versions["vm_app_version"] = line.strip()
            elif line.startswith("vm_app_version "):
                versions["vm_app_version"] = line.strip()
        return {"versions": versions, "status": status, "duration_ms": duration_ms, "url": url, "response_bytes": len(body)}


class APIError(RuntimeError):
    pass


def require_success(result, operation):
    if result.get("status") != 200:
        raise APIError(operation + " failed with HTTP " + str(result.get("status")))
    payload = result.get("payload", {})
    if isinstance(payload, dict) and payload.get("status") == "error":
        raise APIError(operation + " failed: " + str(payload.get("error")))
    return payload
