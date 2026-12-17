# Attachment review — staging only (2026-12-17)

This branch contains the remaining proposed modules from the user's 10-file
correction package, with containment fixes for unverified price data and
research screening. It is not a replacement for the main application or
candidate_gate.py, and must not feed order placement or opportunity alerts.

- The original data/research_universe.json is missing. No candidate IDs,
  portfolio weights, data facts or investment thresholds were invented to
  reconstruct it. The original catalog tests cannot run until the actual
  configuration is provided and verified.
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
- After supplying the original catalog: validate research_universe, rerun
  test_research_universe/test_screening_rules/test_update_market_sample, then
  reconcile the existing candidate_gate evidence contract. No live signals
  should be enabled before those checks.
