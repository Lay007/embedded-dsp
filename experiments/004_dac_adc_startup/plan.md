# DAC/ADC Startup Transient plan

[Русский](plan_RU.md) · [Entry](README.md) · [Original proposal](../003_dac_adc/startup_plan.md)

This separate host-only investigation reuses the running Experiment 003 firmware and its frozen contract. No firmware implementation or target write is included.

## Question and fixed conditions

Can the host observe fresh ready after CN1 power cycling and hardware RESET, and then retain three ordered acquisitions per event? The hypotheses about DAC activation, ADC first conversion and trigger/DMA order remain unresolved. Use the same NUCLEO, cable, D24/CN7-17 → D32/CN10-29 jumper, disconnected DSO-TC3 tip and ground, original three stimuli, nominal 48 kHz and all 003 acceptance gates. Record actual scope state without filling unknown fields from an earlier session.

## Pilot procedure

Create exclusive directories under captures/pilot. Monitor only the ST-LINK VID/PID and explicitly selected port, without serial identifiers. Open at 115200, request DTR/RTS false and retain every received byte. Drain and retain pre-arm traffic. Wait for 0.5 s quiet before the RESET arm. For power cycling, first require a present port, then observe disappearance and return after the arm. Log poll intervals of 50 ms, UTC and monotonic timestamps, enumeration changes, open attempts, byte offsets, decoded ready, operator markers and R writes.

After arming print the precise action. For power cycle, disconnect CN1 for at least 5 s, keep wiring, reconnect CN1 and report completion. For RESET, keep USB and wiring, press and release RESET once, then report completion. Host receipt of that report is an upper bound on the physical action, not an edge timestamp. Fresh ready must follow arming, and for power must follow the observed disappearance and reopen. Only after operator confirmation and valid ready may the optional single pilot R be sent, after a declared 1 s delay. Keep the port open. Missing ready after confirmation/open plus 15 s stops the attempt without R. Operator wait has a 600 s deadline. A failed pilot remains recorded. Never substitute RESET for a power event.

Perform up to three pilots of each type to assess repeatability. A missed ready blocks the main series. Exact MCU-ready time or enumeration relative to it remains unknown if UART was unavailable. Alternatives for later review include a separately powered receive-only UART logger, an independently powered ST-LINK/target arrangement, or an independent logic analyzer. Each requires verified wiring and observer-effect controls before use.

## Main series, after pilot review

Separate captures/main from pilot. Freeze one schedule of twenty alternating power-cycle and RESET events, ten of each, three R commands per event, for 60 complete sessions. Use at least 5 s observed port absence for power and fixed 1 s gate-to-command and inter-command delays. Operator action times remain bracketed. The gate requires both ready and operator acknowledgment, so ready-to-R also includes acknowledgment latency. Record it per event and assess it before main measurements. Keep pre-RESET state as idle after the previous event's three runs. The first event needs a separately declared idle preparation. Preserve actual times and every failure. No automatic retries, event replacement, reset commands or reconnect during a run. A readiness, transport or original acceptance failure stops progression for review.

The unit is one event. Keep d1,d2,d3 = step ADC[0] minus 1024 and contrast d1 minus (d2+d3)/2. Report every value, median and range separately for power and RESET. Retain first 64 samples, full and late residuals, FIR oracle, counters and raw records. Three R commands are correlated observations within an event. No physical mechanism, calibration or independence claim follows.

## Evidence and acceptance

Preserve raw binary stream and per-command UART, events with byte offsets, actual connection, exact source hashes, base commit, Python/pyserial versions and failures. Reuse unchanged 003 diagnostics. Ready observation is separate from original TARGET PASS. Host timestamps measure arrival/write completion, not target execution or an electrical edge. Port absence does not prove complete discharge or MCU power removal. Operator confirmation and no other power source are needed. Main execution remains pending until pilot results and operator procedure have been presented.
