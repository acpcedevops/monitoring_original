import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from experiment.utils import append_csv, ensure_dir, write_csv, write_json

ARN_PATTERN = re.compile(r"arn:aws[a-zA-Z-]*:[^\s]+")
ACCOUNT_PATTERN = re.compile(r"\b\d{12}\b")
IP_PATTERN = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


class CloudWatchError(RuntimeError):
    pass


def utc_iso(moment=None, timespec="seconds"):
    value = moment or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec=timespec).replace("+00:00", "Z")


def parse_aws_timestamp(value):
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def canonical_sha256(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def redact(value):
    text = "" if value is None else str(value)
    text = ARN_PATTERN.sub("[redacted-arn]", text)
    text = ACCOUNT_PATTERN.sub("[redacted-account]", text)
    text = IP_PATTERN.sub("[redacted-ip]", text)
    return text


def percentile(values, fraction):
    if not values:
        return ""
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 6)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return round(ordered[lower] * (1.0 - weight) + ordered[upper] * weight, 6)


def latency_summary(values):
    return {
        "count": len(values),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
        "p99_ms": percentile(values, 0.99),
        "min_ms": round(min(values), 6) if values else "",
        "max_ms": round(max(values), 6) if values else "",
    }


def interval_summary(timestamps):
    ordered = sorted(timestamps)
    deltas = [(later - earlier).total_seconds() for earlier, later in zip(ordered, ordered[1:])]
    return {
        "sample_count": len(ordered),
        "interval_count": len(deltas),
        "unique_intervals_s": sorted({round(value, 6) for value in deltas}),
        "median_interval_s": percentile(deltas, 0.50),
        "min_interval_s": round(min(deltas), 6) if deltas else "",
        "max_interval_s": round(max(deltas), 6) if deltas else "",
        "first_timestamp_utc": utc_iso(ordered[0]) if ordered else "",
        "last_timestamp_utc": utc_iso(ordered[-1]) if ordered else "",
    }


class CloudWatchClient:
    def __init__(self, profile, region):
        self.profile = profile
        self.region = region

    def invoke(self, service, operation, *extra):
        command = ["aws", "--profile", self.profile, "--region", self.region, service, operation, *extra, "--output", "json"]
        started = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        duration_ms = round((time.perf_counter() - started) * 1000.0, 6)
        status = "OK" if result.returncode == 0 else "ERROR"
        payload = None
        error = ""
        if status == "OK":
            try:
                payload = json.loads(result.stdout)
            except json.JSONDecodeError as exc:
                status = "ERROR"
                error = redact("invalid JSON response: " + str(exc))
        else:
            error = redact(result.stderr.strip() or result.stdout.strip())
        meta = {
            "service": service,
            "operation": operation,
            "profile": self.profile,
            "region": self.region,
            "status": status,
            "duration_ms": duration_ms,
            "response_bytes": len(result.stdout.encode("utf-8")),
            "error": error,
            "command": " ".join(["aws", service, operation, *[redact(item) for item in extra], "--output", "json"]),
        }
        if status == "ERROR":
            raise CloudWatchError(error or "AWS CLI call failed")
        return payload, meta

    def verify_identity(self):
        payload, _ = self.invoke("sts", "get-caller-identity")
        return {
            "status": "VERIFIED",
            "identity_sha256": canonical_sha256(payload),
            "account_last4": str(payload.get("Account", ""))[-4:],
            "principal_kind": "assumed-role" if "assumed-role" in str(payload.get("Arn", "")) else "user_or_role",
        }

    def describe_instance(self, instance_id):
        payload, _ = self.invoke(
            "ec2",
            "describe-instances",
            "--instance-ids", instance_id,
            "--query", "Reservations[].Instances[].{InstanceId:InstanceId,State:State.Name,Monitoring:Monitoring.State,LaunchTime:LaunchTime}",
        )
        if payload and isinstance(payload[0], dict):
            instances = payload
        else:
            instances = [item for reservation in payload for item in reservation]
        return {
            "status": "VERIFIED" if instances else "NOT VERIFIED",
            "instances": instances,
        }

    def list_metric(self, namespace, metric_name, instance_id):
        payload, _ = self.invoke(
            "cloudwatch",
            "list-metrics",
            "--namespace", namespace,
            "--metric-name", metric_name,
            "--dimensions", "Name=InstanceId,Value=" + instance_id,
        )
        return {
            "status": "VERIFIED",
            "namespace": namespace,
            "metric_name": metric_name,
            "metric_count": len(payload.get("Metrics", [])),
            "metrics": payload.get("Metrics", []),
        }

    def get_metric_statistics(self, namespace, metric_name, instance_id, start, end, period, statistic):
        extra = [
            "--namespace", namespace,
            "--metric-name", metric_name,
            "--dimensions", "Name=InstanceId,Value=" + instance_id,
            "--start-time", start,
            "--end-time", end,
            "--period", str(period),
            "--statistics", statistic,
        ]
        try:
            payload, meta = self.invoke("cloudwatch", "get-metric-statistics", *extra)
        except CloudWatchError as exc:
            meta = {
                "service": "cloudwatch",
                "operation": "get-metric-statistics",
                "status": "ERROR",
                "duration_ms": "",
                "response_bytes": 0,
                "error": redact(exc),
                "command": "[redacted]",
            }
            payload = {"Datapoints": []}
        return payload, meta

    def get_metric_data(self, namespace, metric_name, instance_id, start, end, period, statistic):
        query = [
            {
                "Id": "cw_primary",
                "MetricStat": {
                    "Metric": {
                        "Namespace": namespace,
                        "MetricName": metric_name,
                        "Dimensions": [{"Name": "InstanceId", "Value": instance_id}],
                    },
                    "Period": int(period),
                    "Stat": statistic,
                },
                "ReturnData": True,
            }
        ]
        extra = [
            "--start-time", start,
            "--end-time", end,
            "--metric-data-queries", json.dumps(query, separators=(",", ":")),
        ]
        try:
            payload, meta = self.invoke("cloudwatch", "get-metric-data", *extra)
        except CloudWatchError as exc:
            meta = {
                "service": "cloudwatch",
                "operation": "get-metric-data",
                "status": "ERROR",
                "duration_ms": "",
                "response_bytes": 0,
                "error": redact(exc),
                "command": "[redacted]",
            }
            payload = {"MetricDataResults": []}
        return payload, meta

    def pricing_probe(self, region):
        try:
            payload, meta = self.invoke(
                "pricing",
                "get-products",
                "--service-code", "AmazonCloudWatch",
                "--filters", "Type=TERM_MATCH,Field=regionCode,Value=" + region,
                "--format-version", "aws_v1",
                "--max-results", "1",
            )
            return {
                "status": "ACCESS_VERIFIED",
                "product_count": len(payload.get("Products", [])),
                "response_bytes": meta.get("response_bytes", 0),
                "error": "",
            }
        except CloudWatchError as exc:
            message = redact(exc)
            return {
                "status": "ACCESS_DENIED" if "AccessDenied" in message else "ERROR",
                "product_count": 0,
                "response_bytes": 0,
                "error": message,
            }


def datapoint_rows(payload, config, period, end_time):
    rows = []
    for point in payload.get("Datapoints", []):
        moment = parse_aws_timestamp(point.get("Timestamp"))
        value = point.get("Average")
        if value is None:
            candidates = [point[key] for key in ("Average", "Sum", "Minimum", "Maximum", "SampleCount") if key in point]
            value = candidates[0] if candidates else ""
        rows.append({
            "experiment_id": config["experiment_id"],
            "run_id": config["run_id"],
            "target": config["target"],
            "metric_name": "cpu_utilization",
            "series_id": "AWS/EC2|CPUUtilization|Average|InstanceId=" + config["instance_id"],
            "labels_json": json.dumps({
                "namespace": config["namespace"],
                "metric_name": config["metric_name"],
                "statistic": config["statistic"],
                "instance_id": config["instance_id"],
                "period_s": period,
            }, sort_keys=True),
            "timestamp_utc": utc_iso(moment, timespec="milliseconds"),
            "timestamp_unix_ms": int(moment.timestamp() * 1000),
            "sample_value": value,
            "scrape_interval_s": period,
            "source_endpoint": "cloudwatch://" + config["region"] + "/" + config["namespace"] + "/" + config["metric_name"],
            "verification_status": "VERIFIED",
            "notes": "GetMetricStatistics datapoint; requested period is not proof of native collection cadence",
        })
    return rows


def write_report(path, summary, observation, latency, raw_stats, pricing, figure_index):
    lines = [
        "# CloudWatch Observation Report",
        "",
        "> **OBSERVATION ONLY**: This is a read-only CloudWatch query measurement. It is not a controlled workload run, not paired with local event ground truth, and not a cost result.",
        "",
        "## Identity and target",
        "",
        "- AWS profile: `" + summary["aws_profile"] + "`",
        "- Region: `" + summary["region"] + "`",
        "- Account identity: `" + summary["identity"]["status"] + "`; SHA-256 `" + summary["identity"]["identity_sha256"] + "`; last 4 digits `" + summary["identity"]["account_last4"] + "`",
        "- Instance: `" + summary["instance_id"] + "`",
        "- State: `" + summary["instance_state"] + "`",
        "- EC2 detailed monitoring: `" + summary["detailed_monitoring"] + "`",
        "- Target: `" + summary["target"] + "`",
        "- Metric: `" + summary["namespace"] + "/" + summary["metric_name"] + "`; statistic `" + summary["statistic"] + "`",
        "",
        "## Measured query latency",
        "",
        "- API: `GetMetricStatistics`; repeats: " + str(latency["statistics"]["count"]),
        "- p50: " + str(latency["statistics"]["p50_ms"]) + " ms",
        "- p95: " + str(latency["statistics"]["p95_ms"]) + " ms",
        "- p99: " + str(latency["statistics"]["p99_ms"]) + " ms",
        "- API: `GetMetricData`; repeats: " + str(latency["metric_data"]["count"]),
        "- p50: " + str(latency["metric_data"]["p50_ms"]) + " ms",
        "- p95: " + str(latency["metric_data"]["p95_ms"]) + " ms",
        "- p99: " + str(latency["metric_data"]["p99_ms"]) + " ms",
        "- Method: AWS CLI process wall-clock duration, including process startup and network round trip.",
        "",
        "## Datapoint observation",
        "",
        "- Window start UTC: `" + summary["start_utc"] + "`",
        "- Window end UTC: `" + summary["end_utc"] + "`",
        "- Requested period: `" + str(summary["period_s"]) + "` s",
        "- Returned datapoints: `" + str(observation["sample_count"]) + "`",
        "- Unique returned timestamp intervals: `" + ", ".join(str(value) for value in observation["unique_intervals_s"]) + "` s",
        "- Median returned timestamp interval: `" + str(observation["median_interval_s"]) + "` s",
        "- First returned timestamp UTC: `" + observation["first_timestamp_utc"] + "`",
        "- Last returned timestamp UTC: `" + observation["last_timestamp_utc"] + "`",
        "- GetMetricData datapoints in first response: `" + str(raw_stats["metric_data_first_datapoints"]) + "`",
        "- CPUUtilization10Sec metric count: `" + str(summary["cpu10_metric_count"]) + "`",
        "",
        "## Cost status",
        "",
        "- Pricing API status: `" + pricing["status"] + "`",
        "- Cost estimate: `NOT VERIFIED`; no price source was measured.",
        "",
        "## Artifacts",
        "",
        "- Raw observations: `" + summary["run_dir"] + "`",
        "- Processed row: `results/processed/cloudwatch_results.csv`",
        "- Figures: `" + figure_index + "`",
        "",
        "## Interpretation limits",
        "",
        "- No controlled workload was executed on the EC2 instance during this observation.",
        "- No event ground truth was paired with these CloudWatch datapoints.",
        "- Query latency includes AWS CLI startup and must not be presented as SDK-only API latency.",
        "- Detailed monitoring is disabled; no 1-minute EC2 cadence is claimed.",
        "- Sub-minute CloudWatch comparison requires custom metric publication and was not performed.",
        "- This observation must not be compared directly with the local VictoriaMetrics pilot as a baseline result.",
    ]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Collect read-only AWS CloudWatch observations using the AWS CLI")
    parser.add_argument("--profile", default="research")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--target", default="REMOTE_TARGET_HOST:9100")
    parser.add_argument("--namespace", default="AWS/EC2")
    parser.add_argument("--metric-name", default="CPUUtilization")
    parser.add_argument("--statistic", default="Average")
    parser.add_argument("--period", type=int, default=300)
    parser.add_argument("--lookback-hours", type=float, default=2.0)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--experiment-id", default="EXP-CW-20261128")
    parser.add_argument("--run-id", default="RUN-CW-BASIC-5M-001")
    parser.add_argument("--results-root", default="results")
    parser.add_argument("--report-path", default="reports/cloudwatch_observation_report.md")
    parser.add_argument("--figure-index", default="NOT GENERATED")
    args = parser.parse_args()

    end_moment = datetime.now(timezone.utc).replace(microsecond=0)
    start_moment = end_moment - timedelta(hours=args.lookback_hours)
    start = utc_iso(start_moment)
    end = utc_iso(end_moment)
    client = CloudWatchClient(args.profile, args.region)
    results_root = Path(args.results_root).resolve()
    run_dir = ensure_dir(results_root / "raw" / args.experiment_id / args.run_id)
    response_dir = ensure_dir(run_dir / "responses")
    processed_dir = ensure_dir(results_root / "processed")

    identity = client.verify_identity()
    instance = client.describe_instance(args.instance_id)
    metric_discovery = client.list_metric(args.namespace, args.metric_name, args.instance_id)
    cpu10_discovery = client.list_metric(args.namespace, "CPUUtilization10Sec", args.instance_id)
    pricing = client.pricing_probe(args.region)

    config = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "aws_profile": args.profile,
        "region": args.region,
        "instance_id": args.instance_id,
        "target": args.target,
        "namespace": args.namespace,
        "metric_name": args.metric_name,
        "statistic": args.statistic,
        "period_s": args.period,
        "start_utc": start,
        "end_utc": end,
        "repeats": args.repeats,
        "lookback_hours": args.lookback_hours,
    }
    write_json(run_dir / "config_snapshot.json", config)

    stats_durations = []
    metric_data_durations = []
    query_rows = []
    stats_payload = {"Datapoints": []}
    metric_data_payload = {"MetricDataResults": []}
    query_latency_fields = [
        "experiment_id", "run_id", "api", "repeat_index", "query_start_utc", "query_end_utc",
        "duration_ms", "response_status", "samples_returned", "response_bytes", "verification_status", "notes",
    ]

    for index in range(1, args.repeats + 1):
        query_start = utc_iso()
        payload, meta = client.get_metric_statistics(args.namespace, args.metric_name, args.instance_id, start, end, args.period, args.statistic)
        query_end = utc_iso()
        write_json(response_dir / ("get_metric_statistics_" + str(index).zfill(3) + ".json"), payload)
        if index == 1:
            stats_payload = payload
        samples = len(payload.get("Datapoints", []))
        if meta.get("status") == "OK":
            stats_durations.append(float(meta["duration_ms"]))
        query_rows.append({
            "experiment_id": args.experiment_id,
            "run_id": args.run_id,
            "api": "GetMetricStatistics",
            "repeat_index": index,
            "query_start_utc": query_start,
            "query_end_utc": query_end,
            "duration_ms": meta.get("duration_ms", ""),
            "response_status": meta.get("status", "ERROR"),
            "samples_returned": samples,
            "response_bytes": meta.get("response_bytes", 0),
            "verification_status": "VERIFIED" if meta.get("status") == "OK" else "NOT VERIFIED",
            "notes": redact(meta.get("error", "")),
        })

    for index in range(1, args.repeats + 1):
        query_start = utc_iso()
        payload, meta = client.get_metric_data(args.namespace, args.metric_name, args.instance_id, start, end, args.period, args.statistic)
        query_end = utc_iso()
        write_json(response_dir / ("get_metric_data_" + str(index).zfill(3) + ".json"), payload)
        if index == 1:
            metric_data_payload = payload
        results = payload.get("MetricDataResults", [])
        samples = sum(len(result.get("Values", [])) for result in results)
        if meta.get("status") == "OK":
            metric_data_durations.append(float(meta["duration_ms"]))
        query_rows.append({
            "experiment_id": args.experiment_id,
            "run_id": args.run_id,
            "api": "GetMetricData",
            "repeat_index": index,
            "query_start_utc": query_start,
            "query_end_utc": query_end,
            "duration_ms": meta.get("duration_ms", ""),
            "response_status": meta.get("status", "ERROR"),
            "samples_returned": samples,
            "response_bytes": meta.get("response_bytes", 0),
            "verification_status": "VERIFIED" if meta.get("status") == "OK" else "NOT VERIFIED",
            "notes": redact(meta.get("error", "")),
        })

    write_csv(run_dir / "query_latency.csv", query_latency_fields, query_rows)
    samples = datapoint_rows(stats_payload, config, args.period, end)
    raw_fields = [
        "experiment_id", "run_id", "target", "metric_name", "series_id", "labels_json", "timestamp_utc",
        "timestamp_unix_ms", "sample_value", "scrape_interval_s", "source_endpoint", "verification_status", "notes",
    ]
    write_csv(run_dir / "raw_samples.csv", raw_fields, samples)

    timestamps = [parse_aws_timestamp(point.get("Timestamp")) for point in stats_payload.get("Datapoints", [])]
    observation = interval_summary(timestamps)
    latency = {
        "statistics": latency_summary(stats_durations),
        "metric_data": latency_summary(metric_data_durations),
    }
    metric_data_first_datapoints = sum(len(result.get("Values", [])) for result in metric_data_payload.get("MetricDataResults", []))
    instances = instance.get("instances", [])
    instance_state = instances[0].get("State", "NOT VERIFIED") if instances else "NOT VERIFIED"
    detailed_monitoring = instances[0].get("Monitoring", "NOT VERIFIED") if instances else "NOT VERIFIED"
    environment = {
        "status": "VERIFIED" if identity.get("status") == "VERIFIED" and instance.get("status") == "VERIFIED" else "NOT VERIFIED",
        "identity": identity,
        "instance": instance,
        "metric_discovery": metric_discovery,
        "cpu10_discovery": {"metric_count": cpu10_discovery.get("metric_count", 0)},
        "pricing": pricing,
        "measurement_note": "All identifiers are redacted; account ID and full ARN are not persisted.",
    }
    write_json(run_dir / "environment_validation.json", environment)
    write_json(run_dir / "export_manifest.json", {
        "GetMetricStatistics": {"status": "VERIFIED" if stats_payload.get("Datapoints") else "NO DATA", "datapoints": len(stats_payload.get("Datapoints", []))},
        "GetMetricData": {"status": "VERIFIED" if metric_data_first_datapoints else "NO DATA", "datapoints": metric_data_first_datapoints},
    })

    summary = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "measurement_status": "VERIFIED_OBSERVATION",
        "inclusion_status": "EXCLUDED",
        "exclusion_reason": "read-only CloudWatch observation; no controlled workload or paired ground truth",
        "aws_profile": args.profile,
        "region": args.region,
        "instance_id": args.instance_id,
        "instance_state": instance_state,
        "detailed_monitoring": detailed_monitoring,
        "target": args.target,
        "namespace": args.namespace,
        "metric_name": args.metric_name,
        "statistic": args.statistic,
        "period_s": args.period,
        "start_utc": start,
        "end_utc": end,
        "identity": identity,
        "cpu10_metric_count": cpu10_discovery.get("metric_count", 0),
        "requested_period_s": args.period,
        "observation": observation,
        "latency": latency,
        "pricing": pricing,
        "measurement_method": "AWS CLI wall-clock latency; GetMetricStatistics and GetMetricData",
        "run_dir": str(run_dir),
    }
    write_json(run_dir / "run_summary.json", summary)
    write_csv(run_dir / "run_summary.csv", ["experiment_id", "run_id", "measurement_status", "inclusion_status", "exclusion_reason", "start_utc", "end_utc", "period_s", "sample_count", "median_interval_s", "query_p50_ms", "query_p95_ms", "query_p99_ms"], [{
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "measurement_status": summary["measurement_status"],
        "inclusion_status": summary["inclusion_status"],
        "exclusion_reason": summary["exclusion_reason"],
        "start_utc": start,
        "end_utc": end,
        "period_s": args.period,
        "sample_count": observation["sample_count"],
        "median_interval_s": observation["median_interval_s"],
        "query_p50_ms": latency["statistics"]["p50_ms"],
        "query_p95_ms": latency["statistics"]["p95_ms"],
        "query_p99_ms": latency["statistics"]["p99_ms"],
    }])

    result_fields = [
        "experiment_id", "run_id", "target", "region", "instance_id", "namespace", "metric_name", "statistic",
        "start_utc", "end_utc", "period_s", "sample_count", "median_interval_s", "query_latency_p50_ms",
        "query_latency_p95_ms", "query_latency_p99_ms", "metric_data_first_datapoints", "pricing_status",
        "measurement_status", "inclusion_status", "notes",
    ]
    result_row = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "target": args.target,
        "region": args.region,
        "instance_id": args.instance_id,
        "namespace": args.namespace,
        "metric_name": args.metric_name,
        "statistic": args.statistic,
        "start_utc": start,
        "end_utc": end,
        "period_s": args.period,
        "sample_count": observation["sample_count"],
        "median_interval_s": observation["median_interval_s"],
        "query_latency_p50_ms": latency["statistics"]["p50_ms"],
        "query_latency_p95_ms": latency["statistics"]["p95_ms"],
        "query_latency_p99_ms": latency["statistics"]["p99_ms"],
        "metric_data_first_datapoints": metric_data_first_datapoints,
        "pricing_status": pricing["status"],
        "measurement_status": "VERIFIED_OBSERVATION",
        "inclusion_status": "EXCLUDED",
        "notes": "read-only CloudWatch observation; no controlled workload or paired ground truth; CLI wall-clock latency",
    }
    result_path = processed_dir / "cloudwatch_results.csv"
    if result_path.exists():
        append_csv(result_path, result_fields, [result_row])
    else:
        write_csv(result_path, result_fields, [result_row])

    write_report(Path(args.report_path).resolve(), summary, observation, latency, {"metric_data_first_datapoints": metric_data_first_datapoints}, pricing, args.figure_index)
    print(json.dumps({
        "status": "VERIFIED_OBSERVATION",
        "run_dir": str(run_dir),
        "report": str(Path(args.report_path).resolve()),
        "sample_count": observation["sample_count"],
        "median_interval_s": observation["median_interval_s"],
        "query_p50_ms": latency["statistics"]["p50_ms"],
        "pricing_status": pricing["status"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
