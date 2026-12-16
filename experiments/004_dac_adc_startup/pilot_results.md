# Startup observer pilot results

[Русский](pilot_results_RU.md) · [Entry](README.md) · [Plan](plan.md) · [Event analysis](results/pilot/summary-002/summary.json)

**Main series blocked by missed power-up ready.** No main measurement was started. The main schedule is prepared for 20 events and 60 R sessions. Two physical power pilots and two separate RESET pilots were completed on 2026-12-16. An earlier software failure is retained separately.

## Observations

| Attempt | Fresh ready | R sent | Result |
| --- | --- | --- | --- |
| power-001 | No | No | Console UnicodeEncodeError before operator action |
| power-002 | No | No | Port returned, zero UART bytes |
| power-003 | No | No | Port returned, zero UART bytes |
| reset-001 | Yes | One | TARGET PASS, all three cases |
| reset-002 | Yes | One | TARGET PASS, all three cases |

Power attempts were not followed by RESET as part of those attempts. Each later RESET has its own arm, instruction, operator confirmation, stream and manifest. The operator confirmed the jumper, both scope contacts disconnected and CN1 as the only board power source. Scope power and position remain unconfirmed.

| Host-observed UTC event | power-002 | power-003 |
| --- | --- | --- |
| Port absent | 14:17:00.653936 | 14:21:54.039582 |
| Port present again | 14:17:08.252767 | 14:22:03.693549 |
| Port opened | 14:17:08.255459 | 14:22:03.695867 |
| Ready wait finished | 14:17:29.408077 | 14:22:25.915729 |

Observed absence was 7.599 s and 9.654 s. Detection-to-open was 2.706 ms and 2.317 ms from monotonic timestamps. The port stayed open for about 21.15 s and 22.22 s after return without receiving any byte. Nominal polling delay is 50 ms plus enumeration/read/OS overhead. No electrical unplug/plug edge was measured.

| Host-observed UTC event | reset-001 | reset-002 |
| --- | --- | --- |
| Armed | 14:17:56.444078 | 14:22:34.988287 |
| Ready received | 14:20:12.778201 | 14:23:28.877265 |
| Operator completion received | 14:20:18.797790 | 14:23:37.125430 |
| R write began | 14:20:19.840052 | 14:23:38.161755 |

Each ready was 45 bytes and had experiment 3 / setup true. The port did not disappear. Ready-to-R intervals were 7.062 s and 9.284 s. These include operator acknowledgment latency. Electrical RESET-to-ready latency is unknown.

## First sample after hardware RESET with CN1 still powered

The startup excursion recurred without a full power cycle during either RESET. The operator pressed and released RESET once per attempt with USB connected. The VCP stayed present. Both records report reset_flags = 0x04000000.

| Step record | DAC command | ADC samples 0 to 4 | ADC[0] minus command |
| --- | ---: | --- | ---: |
| [reset-001](results/pilot/reset-001/run-001/uart.ndjson) | 1024 | 1630, 1023, 1016, 1020, 1026 | +606 |
| [reset-002](results/pilot/reset-002/run-001/uart.ndjson) | 1024 | 1630, 1026, 1018, 1018, 1022 | +606 |

Each RESET followed a separate power pilot with no R. Both captures were therefore also the first commanded acquisitions since reconnection. RESET after previous acquisitions remains untested here. No rail waveform was recorded.

Complete-record step RMS was 10.078468 and 10.052505 codes. Diagnostic RMS without sample 0 was 3.368377 and 3.295672. Tone/two-tone full RMS was 3.153543..3.190968. All 24,576 FIR outputs passed the original oracle, and reported acquisition error counters were zero. Acceptance included sample 0. These pilots have lower residuals than the earlier DSO-TC3 study. The bench difference is unexplained and was not calibrated.

## Interpretation and limits

The tested CN1 path missed ready in 2/2 physical power pilots and received it in 2/2 RESET pilots. Two observations per condition do not establish a reliability probability. If MCU transmitted ready before VCP became usable, these logs cannot time that transmission. They also cannot exclude loss elsewhere in the USB/UART path. No direct measurement establishes whether MCU readiness preceded port appearance.

RESET-associated first-sample excursions recur in two records. This extends the earlier observations without distinguishing DAC activation, ADC first conversion, indexing, DMA or supply/reference effects. The source review shows ready precedes R and peripheral enabling. It provides no target timestamp for those operations.

## Evidence, tests and next actions

All attempts, partial/empty streams, markers and hashes are retained under results/pilot. Both numerical run sets can be replayed using unchanged Experiment 003 diagnostics. Each manifest records source hashes. Later attempts contain sources.zip. Earlier exact tool/plan snapshots were recovered from retained local bytes and verified against their recorded hashes under results/sources. The old manifests were preserved. The shared Experiment 001 analyzer remains identical to the base commit; its hash was added to future source inventories. summary-001 predates the explicit failure-type field; summary-002 is current.

Ten observer/analysis tests passed on Windows and WSL, including split/stale ready, missing power ready with no R, short off interval, duplicate ready, RESET disconnect, unchanged target replay, event contrast and no-overwrite. The 30 existing Experiment 003 tests, Ruff and frozen stimulus verification also passed. A dedicated host-only CI workflow was added locally. The pilot audit covers local tests only.

Before main measurements, choose and verify an independent way to retain power-up UART. A receive-only independently powered UART recorder could keep its receiver open while CN1 cycles. Its model, logic levels, exact RX/ground access, electrical protection and avoidance of back-power need review before an operator wiring instruction can be issued. Another option is keeping the ST-LINK USB path powered while cycling target power independently. The board's power/reset routing must be verified before defining that procedure. Both arrangements alter bench conditions and require new pilots. A logic analyzer with pretrigger memory is another candidate.

Keep the D24→D32 jumper installed and both scope contacts disconnected. No further power or RESET actions are needed now. The main protocol also needs a declared treatment of variable ready-to-R acknowledgment latency. Firmware, Flash, option bytes, Experiment 003 contract and original experimental data were unchanged. The new directory uses the next available experiment number 004.
