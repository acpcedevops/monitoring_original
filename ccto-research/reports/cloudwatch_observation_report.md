# CloudWatch Observation Report

> **OBSERVATION ONLY**: This is a read-only CloudWatch query measurement. It is not a controlled workload run, not paired with local event ground truth, and not a cost result.

## Identity and target

- AWS profile: `research`
- Region: `us-east-1`
- Account identity: `VERIFIED`; SHA-256 `3b9265a9c52eeff4566dec115f67af0b4469190aed23dd739b0ae2bf6ba556b7`; last 4 digits `3632`
- Instance: `i-0123456789abcdef0`
- State: `running`
- EC2 detailed monitoring: `disabled`
- Target: `198.51.100.9:9100`
- Metric: `AWS/EC2/CPUUtilization`; statistic `Average`

## Measured query latency

- API: `GetMetricStatistics`; repeats: 10
- p50: 1397.703158 ms
- p95: 1441.750818 ms
- p99: 1446.82332 ms
- API: `GetMetricData`; repeats: 10
- p50: 1417.813379 ms
- p95: 1619.717087 ms
- p99: 1727.228949 ms
- Method: AWS CLI process wall-clock duration, including process startup and network round trip.

## Datapoint observation

- Window start UTC: `2026-11-28T05:48:02Z`
- Window end UTC: `2026-11-28T07:48:02Z`
- Requested period: `300` s
- Returned datapoints: `24`
- Unique returned timestamp intervals: `300.0` s
- Median returned timestamp interval: `300.0` s
- First returned timestamp UTC: `2026-11-28T05:48:00Z`
- Last returned timestamp UTC: `2026-11-28T07:43:00Z`
- GetMetricData datapoints in first response: `24`
- CPUUtilization10Sec metric count: `0`

## Cost status

- Pricing API status: `ACCESS_DENIED`
- Cost estimate: `NOT VERIFIED`; no price source was measured.

## Artifacts

- Raw observations: `/home/sarin/Music/monitoring-setup/ccto-research/results/raw/EXP-CW-20261128/RUN-CW-BASIC-5M-002`
- Processed row: `results/processed/cloudwatch_results.csv`
- Figures: `reports/figures/cloudwatch_basic_5m_001/index.md`
- CPU timeline: `reports/figures/cloudwatch_basic_5m_001/cpu_utilization.svg`
- Returned-timestamp interval histogram: `reports/figures/cloudwatch_basic_5m_001/interval_histogram.svg`

## Interpretation limits

- No controlled workload was executed on the EC2 instance during this observation.
- No event ground truth was paired with these CloudWatch datapoints.
- Query latency includes AWS CLI startup and must not be presented as SDK-only API latency.
- Detailed monitoring is disabled; no 1-minute EC2 cadence is claimed.
- Sub-minute CloudWatch comparison requires custom metric publication and was not performed.
- This observation must not be compared directly with the local VictoriaMetrics pilot as a baseline result.
