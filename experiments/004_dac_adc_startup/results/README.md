# Startup pilot evidence

[Русский](README_RU.md) · [Pilot report](../pilot_results.md)

The pilot directories retain five attempts including the pre-action software failure. The two power events and two RESET events have separate logs. No main-series capture exists.

Each manifest hashes raw UART, event logs, metadata and available diagnostics. Pilot acquisition versions are frozen in per-attempt sources.zip or in the hash-named archives under sources. The earlier manifests remain unchanged. Files in captures are local working copies. The current event table is in [summary-002](pilot/summary-002/summary.json); summary-001 is the earlier version without the explicit failure-type field.

To recompute each accepted run, pass its run-001/uart.ndjson to the unchanged Experiment 003 diagnose_scope.py with a fresh output directory. Recalculate the event table using startup.py analyze, listing all five attempt directories and a new output directory. Both operations are offline. See the [guide](../README.md) and [host checks](../../000_bringup/README.md#startup-observer-host-checks). Rendered plots were not required for this event-observability pilot.
