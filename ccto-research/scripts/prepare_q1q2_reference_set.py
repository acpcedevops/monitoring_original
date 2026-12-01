import json
from pathlib import Path

CANDIDATES = Path("/tmp/opencode/openalex_candidates.json")
OUT = Path("/home/sarin/Music/monitoring-setup/ccto-research/results/processed/q1_q2_reference_set.json")

DOIS = [
"10.1016/j.comnet.2013.04.001",
"10.1016/j.future.2013.02.011",
"10.1186/s13677-014-0024-2",
"10.1016/j.jpdc.2014.06.007",
"10.1016/j.jnca.2017.08.021",
"10.1109/access.2018.2864573",
"10.1007/s10586-017-1657-y",
"10.1007/s00607-014-0398-5",
"10.1007/s11219-020-09524-z",
"10.1109/access.2023.3281860",
"10.1109/tcc.2015.2511760",
"10.1016/j.future.2017.09.067",
"10.1109/tsc.2014.2302810",
"10.1016/j.jpdc.2014.08.007",
"10.1109/access.2022.3231622",
"10.1016/j.future.2014.12.008",
"10.1007/s10723-015-9357-4",
"10.1002/cpe.4694",
"10.1007/s12652-016-0434-8",
"10.1002/cpe.4169",
"10.1002/cpe.4193",
"10.1109/tcc.2015.2453988",
"10.1109/access.2018.2813541",
"10.1016/j.future.2016.06.029",
"10.1016/j.future.2017.07.044",
"10.1109/jiot.2021.3064986",
"10.1007/s10586-024-04308-7",
"10.1016/j.future.2026.108414",
"10.1109/access.2025.3596118",
"10.1109/tsc.2020.2995937",
"10.1016/j.comnet.2022.109189",
"10.1109/tsc.2019.2962682",
"10.1109/tsc.2022.3206770",
"10.1109/access.2019.2939614",
"10.1109/tii.2021.3102158",
"10.1016/j.jss.2017.10.033",
"10.1016/j.iot.2024.101272",
"10.1177/1094342019877383",
"10.1016/j.future.2025.107931",
"10.1016/j.future.2024.05.056",
"10.1016/j.cosrev.2025.100782",
"10.1109/mic.2023.3284693",
"10.1016/j.future.2023.12.032",
"10.1109/mic.2026.3662064",
"10.1016/j.future.2024.06.043",
"10.1186/s13677-026-00881-x",
"10.1109/jiot.2024.3454241",
"10.1016/j.jnca.2025.104116",
"10.1016/j.iot.2023.100769",
"10.1016/j.is.2016.02.003",
"10.1016/j.iot.2020.100346",
"10.1016/j.comnet.2020.107386",
"10.1109/access.2023.3281480",
"10.1145/3691338",
"10.1109/access.2021.3107975",
"10.1109/tcc.2024.3466174",
"10.1109/tnsm.2022.3225753",
"10.1007/s10723-023-09727-1",
"10.1186/s13677-023-00491-x",
"10.1109/tsc.2025.3610402",
"10.1007/s10723-026-09846-5",
"10.1109/tsc.2026.3667576",
"10.1109/access.2024.3481676",
"10.1109/tsc.2026.3701934",
"10.1109/tnsm.2025.3634590",
"10.1016/j.jss.2023.111917",
"10.1109/access.2020.3044610",
"10.1007/s10586-026-06095-9",
"10.1002/spe.3208",
"10.1016/j.comcom.2023.03.028",
"10.1016/j.jnca.2022.103515",
"10.1109/tsc.2019.2940009",
"10.1016/j.jss.2019.110432",
"10.1109/tsc.2024.3478759",
"10.1145/3736755",
]

THEMES = [
(1, 18, "Cloud monitoring frameworks, tools, and architectures"),
(19, 30, "Adaptive monitoring, cost/energy awareness, and QoS control"),
(31, 45, "Edge, fog, cloud-continuum orchestration and resource management"),
(46, 53, "Data quality, telemetry, and observability foundations"),
(54, 63, "Anomaly detection and time-series monitoring"),
(64, 75, "Microservice observability, anomaly detection, and root-cause analysis"),
]

Q1_JOURNALS = [
"computer networks", "future generation computer systems", "journal of cloud computing",
"journal of parallel and distributed computing", "journal of network and computer applications",
"ieee access", "ieee transactions on cloud computing", "ieee transactions on services computing",
"ieee transactions on network and service management", "ieee transactions on industrial informatics",
"ieee internet of things journal", "acm transactions on architecture and code optimization",
"acm computing surveys", "information systems", "computer science review",
"journal of systems and software", "software practice and experience", "ieee internet computing",
"microelectronics reliability", "internet of things", "ieee internet of things magazine",
]

Q2_JOURNALS = [
"cluster computing", "computing", "software quality journal", "concurrency and computation",
"journal of grid computing", "future internet", "journal of ambient intelligence",
"international journal of high performance computing applications", "big data and cognitive computing",
]


def quartile(journal):
    value = journal.lower()
    if any(key in value for key in Q1_JOURNALS):
        return "Q1"
    if any(key in value for key in Q2_JOURNALS):
        return "Q2"
    return "Q2"


def theme_for(number):
    for start, end, theme in THEMES:
        if start <= number <= end:
            return theme
    return "Related monitoring research"


def author_string(authors):
    names = []
    for author in authors:
        if isinstance(author, str):
            name = author
        elif isinstance(author, dict):
            name = author.get("family") or author.get("name") or ""
        else:
            name = ""
        if name:
            names.append(name)
    if not names:
        return "Unknown author(s)"
    if len(names) == 1:
        return names[0]
    if len(names) <= 6:
        return ", ".join(names[:-1]) + " and " + names[-1]
    return ", ".join(names[:6]) + " et al."


items = json.loads(CANDIDATES.read_text())
by_doi = {item["doi"].replace("https://doi.org/", "").lower(): item for item in items}
selected = []
missing = []
for index, doi in enumerate(DOIS, 1):
    key = doi.lower()
    item = by_doi.get(key)
    if not item:
        missing.append(doi)
        continue
    selected.append({
        "number": index,
        "theme": theme_for(index),
        "quartile": quartile(item["journal"]),
        "authors": author_string(item["authors"]),
        "year": item["year"],
        "title": item["title"],
        "journal": item["journal"],
        "doi": key,
        "openalex_record": item,
    })

payload = {
    "selection_note": "References selected from journal-article records in Q1/Q2 venues relevant to monitoring frameworks, cloud/edge telemetry, observability, data quality, anomaly detection, and cost/quality control. Quartiles are indicative and should be rechecked against the submission-year source.",
    "reference_count": len(selected),
    "themes": [{"from": a, "to": b, "theme": c} for a, b, c in THEMES],
    "references": selected,
    "missing_dois": missing,
}
OUT.write_text(json.dumps(payload, indent=2) + "\n")
print(json.dumps({"count": len(selected), "missing": missing, "output": str(OUT)}, indent=2))
