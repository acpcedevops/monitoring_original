import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from resource_monitor import cpu_fields, summarize_resource_rows


class ResourceMonitorTests(unittest.TestCase):
    def test_cpu_delta_uses_matching_process_start_time(self):
        previous = ({"utime": 100, "stime": 0, "starttime_ticks": 1}, 5.0, 100.0)
        stat = {"utime": 150, "stime": 50, "starttime_ticks": 1}
        with patch("resource_monitor.process_start_epoch", return_value=100.0):
            cpu, elapsed, status, _ = cpu_fields(stat, previous, 10.0, 105.0, 99.0)
        self.assertEqual(cpu, 20.0)
        self.assertEqual(elapsed, 5.0)
        self.assertEqual(status, "VALID_INTERVAL")

    def test_new_process_uses_process_start_interval(self):
        stat = {"utime": 150, "stime": 50, "starttime_ticks": 2}
        with patch("resource_monitor.process_start_epoch", return_value=100.0):
            cpu, elapsed, status, _ = cpu_fields(stat, None, 10.0, 105.0, 99.0)
        self.assertEqual(cpu, 40.0)
        self.assertEqual(elapsed, 5.0)
        self.assertEqual(status, "PROCESS_START_INTERVAL")

    def test_recent_process_start_before_discovery_is_marked_overlap(self):
        stat = {"utime": 150, "stime": 50, "starttime_ticks": 2}
        with patch("resource_monitor.process_start_epoch", return_value=99.5):
            cpu, elapsed, status, _ = cpu_fields(stat, None, 10.0, 105.0, 100.0)
        self.assertEqual(cpu, 36.363636)
        self.assertEqual(elapsed, 5.5)
        self.assertEqual(status, "PROCESS_START_DISCOVERY_OVERLAP")

    def test_old_unseen_process_has_no_valid_baseline(self):
        stat = {"utime": 150, "stime": 50, "starttime_ticks": 2}
        with patch("resource_monitor.process_start_epoch", return_value=50.0):
            cpu, _, status, _ = cpu_fields(stat, None, 10.0, 105.0, 99.0)
        self.assertEqual(cpu, "")
        self.assertEqual(status, "NO_VALID_BASELINE")

    def test_summary_separates_roles_and_network_boundaries(self):
        rows = [
            {"observed_at_unix_ms": 1000, "role": "monitoring", "component": "node_exporter", "cpu_percent": 1, "rss_bytes": 100, "network_rx_delta_bytes": 600000, "network_tx_delta_bytes": 100000, "network_measurement_status": "VERIFIED", "network_namespace": "net:[1]"},
            {"observed_at_unix_ms": 1000, "role": "monitoring", "component": "otelcol-contrib", "cpu_percent": 2, "rss_bytes": 200, "network_rx_delta_bytes": 1048576, "network_tx_delta_bytes": 200000, "network_measurement_status": "VERIFIED", "network_namespace": "net:[2]"},
            {"observed_at_unix_ms": 2000, "role": "monitoring", "component": "node_exporter", "cpu_percent": 3, "rss_bytes": 300, "network_rx_delta_bytes": 0, "network_tx_delta_bytes": 0, "network_measurement_status": "VERIFIED", "network_namespace": "net:[1]"},
            {"observed_at_unix_ms": 2000, "role": "monitoring", "component": "otelcol-contrib", "cpu_percent": 4, "rss_bytes": 400, "network_rx_delta_bytes": 0, "network_tx_delta_bytes": 0, "network_measurement_status": "VERIFIED", "network_namespace": "net:[2]"},
            {"observed_at_unix_ms": 1000, "role": "controller", "component": "wato_controller", "cpu_percent": 1, "rss_bytes": 500, "network_measurement_status": "HOST_SHARED_NOT_ATTRIBUTED"},
            {"observed_at_unix_ms": 2000, "role": "controller", "component": "wato_controller", "cpu_percent": 3, "rss_bytes": 700, "network_measurement_status": "HOST_SHARED_NOT_ATTRIBUTED"},
            {"observed_at_unix_ms": 1000, "role": "workload", "component": "workload_generator", "cpu_percent": 10, "rss_bytes": 800, "network_measurement_status": "HOST_SHARED_NOT_ATTRIBUTED"},
            {"observed_at_unix_ms": 2000, "role": "workload", "component": "workload_generator", "cpu_percent": 30, "rss_bytes": 900, "network_measurement_status": "HOST_SHARED_NOT_ATTRIBUTED"},
        ]
        result = summarize_resource_rows(rows, 3600, 16)
        self.assertEqual(result["monitoring"]["cpu_mean_percent"], 5.0)
        self.assertEqual(result["monitoring"]["cpu_mean_percent_host"], 0.3125)
        self.assertEqual(result["controller"]["cpu_mean_percent"], 2.0)
        self.assertEqual(result["workload"]["cpu_mean_percent"], 20.0)
        self.assertEqual(result["monitoring"]["ram_mean_bytes"], 500)
        self.assertEqual(result["monitoring"]["ram_peak_bytes"], 700)
        self.assertEqual(result["otelcol-contrib_network"]["rx_bytes"], 1048576)
        self.assertEqual(result["otelcol-contrib_network"]["rx_mb_per_hour"], 1.0)


if __name__ == "__main__":
    unittest.main()
