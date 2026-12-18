import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YAML_DIR = ROOT / "collector_configs" / "local"
CONFIG_DIR = ROOT / "configurations"
VM_DATA_PATH = "/var/snap/docker/common/var-lib-docker/volumes/monitoring-setup_vm_data/_data"
TARGET = "node_exporter:9100"
EXPERIMENT_ID = "EXP-20261128T090000Z-LOCAL01"
INTERVALS = [
    ("L1", 5, False, "direct_node_exporter_5s"),
    ("L2", 5, True, "otel_vm_5s"),
    ("L3", 10, True, "otel_vm_10s"),
    ("L4", 15, True, "otel_vm_15s"),
    ("L5", 30, True, "otel_vm_30s"),
]
WORKLOADS = {
    "idle": {"intensity": 0.0, "threads": 1},
    "normal": {"intensity": 0.6, "threads": 2},
    "cpu_spike": {"intensity": 0.8, "threads": 4},
}


def yaml_text(baseline, interval, batch, path):
    processors = "\nprocessors:\n  batch:\n" if batch else ""
    pipeline_processors = "\n      processors: [batch]" if batch else ""
    name = baseline.lower() + "_" + path.replace("_", "_")
    return """receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: node_exporter
          scrape_interval: {interval}s
          static_configs:
            - targets: ["node_exporter:9100"]
        - job_name: node_exporter_remote
          scrape_interval: 15s
          static_configs:
            - targets: ["REMOTE_TARGET_HOST:9100"]
{processors}
exporters:
  prometheusremotewrite:
    endpoint: "http://victoriametrics:8428/api/v1/write"

service:
  telemetry:
    resource:
      collector.image.tag: "0.135.0"
      benchmark.baseline: "{baseline}"
      benchmark.path: "{path}"
      benchmark.scope: "local_target_only"
  pipelines:
    metrics:
      receivers: [prometheus]{pipeline_processors}
      exporters: [prometheusremotewrite]
""".format(
        interval=interval,
        processors=processors,
        baseline=baseline,
        path=path,
        pipeline_processors=pipeline_processors,
        name=name,
    )


def run_config(baseline, interval, workload):
    params = WORKLOADS[workload]
    return {
        "experiment_id": EXPERIMENT_ID,
        "baseline_id": baseline,
        "target": TARGET,
        "vm": {
            "base_url": "http://localhost:8428",
            "grafana_url": "http://localhost:3000",
            "timeout_s": 15,
            "data_path": VM_DATA_PATH,
        },
        "vm_data_path": VM_DATA_PATH,
        "configured_interval_s": interval,
        "warmup_s": 120,
        "cooldown_s": 60,
        "seed": 20261128,
        "collector_config": "../collector_configs/local/" + baseline.lower() + "_otel_vm_" + str(interval) + "s.yaml",
        "workload": {
            "type": workload,
            "execution": "local",
            "duration_s": 60,
            "intensity": params["intensity"],
            "threads": params["threads"],
            "memory_mb": 128,
            "file_size_mb": 128,
            "url": "http://127.0.0.1:9100/metrics",
            "rate": 2.0,
            "workdir": "tmp",
            "seed": 20261128,
            "keep_file": False,
            "allow_external_url": False,
            "command": "",
        },
        "raw_metrics": [
            'up{instance="{instance}"}',
            'node_cpu_seconds_total{instance="{instance}"}',
            'node_memory_MemAvailable_bytes{instance="{instance}"}',
            'node_memory_MemTotal_bytes{instance="{instance}"}',
        ],
        "query_latency": {
            "interval_s": 10,
            "window_s": 60,
            "step_s": 15,
            "queries": [
                'up{instance="{instance}"}',
                'rate(node_cpu_seconds_total{instance="{instance}"}[5m])',
                'node_memory_MemAvailable_bytes{instance="{instance}"}',
                'node_memory_MemTotal_bytes{instance="{instance}"}',
            ],
        },
        "overhead": {
            "sample_interval_s": 5,
            "process_names": [
                "otelcol-contrib",
                "victoria-metrics-prod",
                "grafana",
                "node_exporter",
            ],
        },
        "quality": {
            "reference_run": None,
            "reference_metric": "cpu_utilization",
            "event_metric": "cpu_utilization",
            "event_operator": ">=",
            "event_threshold": 80.0,
            "event_types": ["cpu_spike"],
            "min_event_duration_s": 5.0,
            "event_match_window_s": 30.0,
            "tolerance_ms": 15000,
        },
    }


def main():
    YAML_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    generated = []
    for baseline, interval, batch, path in INTERVALS:
        yaml_name = baseline.lower() + "_otel_vm_" + str(interval) + "s.yaml"
        (YAML_DIR / yaml_name).write_text(yaml_text(baseline, interval, batch, path), encoding="utf-8")
        generated.append(str(YAML_DIR / yaml_name))
        for workload in WORKLOADS:
            config_name = baseline.lower() + "_" + workload + "_" + str(interval) + "s.json"
            config = run_config(baseline, interval, workload)
            config["collector_config"] = "../collector_configs/local/" + yaml_name
            (CONFIG_DIR / config_name).write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            generated.append(str(CONFIG_DIR / config_name))
    print(json.dumps({"experiment_id": EXPERIMENT_ID, "generated_count": len(generated), "files": generated}, indent=2))


if __name__ == "__main__":
    main()
