# Attachment review — candidate research integration (2026-12-17)

The repository contains the remaining proposed modules from the user's 10-file
correction package and the subsequent original candidate configuration, with containment fixes for unverified price data and
research screening. It is not a replacement for the main application or
candidate_gate.py, and must not feed order placement or opportunity alerts.

- The user supplied the original data/research_universe.json. It is a structurally validated, unverified research pool (12 stocks, 7 ETFs), not current verified prices, fund terms, tax advice, or an approved trading policy. No candidate facts or policy thresholds were invented to reconstruct it.
- Sample snapshots now explicitly use mode=sample, never mode=live, and write
  to market-sample.json only. Collection date is not a verified trading session.
  This format is intentionally not a production browser import.
- The legacy scalar screening board cannot certify a complete pass; it requires
  the main repository's per-evidence candidate_gate before promotion. Historical
  valuation observations are not live validated prices. Finite typed numbers,
  actual consecutive complete dividend years and as-of cutoffs are checked.
- The new Sina JSONP probe is experimental, tested with synthetic JSONP only.
  Provider access, response completeness, quote date and permitted usage must be
  independently checked before production. No auto-fetch, scheduling or email.
- Local synthetic edge tests: python -m unittest -v test_attachment_safety test_probe_sources
- The original catalog and all attachment regression tests are included in unittest discovery. The next production task is to build the independently verified per-candidate inputs for candidate_gate and validate live data; no live signals, scheduling or notices are enabled.
