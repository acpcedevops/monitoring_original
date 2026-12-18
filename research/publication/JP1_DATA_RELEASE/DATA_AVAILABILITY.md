# Data availability statement (JP1)

Draft for the Springer Nature submission. Fill the repository URL and the commit id only after the
package has actually been pushed (see Phase 9 of the release task); nothing here is claimed before
then.

---

## Proposed statement

> **Data availability.** The experimental evidence supporting this article --- the archived run
> directories of the 630 included runs (run manifests, per-file checksum manifests, controller
> decision logs, configuration-apply audits and measured series), the twelve fault-injection
> scenarios and the analysis outputs from which every table and figure is derived --- is available
> in the GitHub repository `acpcedevops/monitoring_original` (branch `final`, directory
> `research/publication/JP1_DATA_RELEASE/`). The package contains a SHA-256 checksum file for every
> file and reproduces the tables and figures without re-running the experiments. The original
> monitoring deployment is in the same repository.
>
> **Code availability.** The controller, the experiment drivers, the analysis scripts and the table
> and figure generators are included in the data package and in the same repository.

## Access conditions to state honestly

- The repository is **public** (verified 2026-12-18), so the statement above is accurate once the
  package is pushed.
- If the repository is made private before submission, the statement must say that the data are
  available from the corresponding author on reasonable request instead; do not claim public access
  then.
- No archived DOI (Zenodo, figshare) has been minted. If a DOI is wanted, archive the package there
  first and cite the DOI rather than only the repository.
- Collector network traffic and storage growth could not be measured in the experimental
  environment; the statement does not claim them.

## What is excluded and why

The superseded attempts of quarantined runs and the runs excluded from the analysis are not in the
package (they are preserved in the original evidence tree). `.env` and every credential are
excluded. No experimental evidence was deleted or altered.
