# Experiment 004 DAC/ADC Startup Transient

[Русский](README_RU.md) · [Plan](plan.md) · [Sequence review](sequence_review.md) · [Pilot results](pilot_results.md) · [Independent USART3 observation](usart3_observation.md)

Host tooling reuses the existing Experiment 003 firmware. Main measurements remain pending pilot review. Experiment 003's contract and historical evidence are preserved.

The observer records UTC and monotonic host timestamps, port disappearance/appearance, open attempts, byte offsets, ready frames, operator completion and R writes. Every attempt gets a new directory. Live use requires pyserial from Experiment 003. Build/parser test commands are kept in [Experiment 000](../000_bringup/README.md#startup-observer-host-checks).

Run from the repository root with the actual connection file and currently enumerated ST-LINK port. The checked-in connection file records the pilot session only. For a new session, supply a separate file with fresh operator confirmation.

```powershell
python experiments/004_dac_adc_startup/startup.py pilot --kind power --port COMx --connection experiments/004_dac_adc_startup/connection.json --output experiments/004_dac_adc_startup/captures/pilot/power-NNN --capture
```

Only follow the physical action after ARMED is printed. Use a second terminal after the operator reports completion. This marker records host acknowledgment time.

```powershell
python experiments/004_dac_adc_startup/startup.py mark --folder experiments/004_dac_adc_startup/captures/pilot/power-NNN
```

For a separate RESET pilot use kind reset and a new reset-NNN directory, retaining CN1 power. Omit --capture for readiness observation without R. Missing ready stops without sending R. The default command delay is 1 s after the ready/operator gate. The ready-to-R interval also includes operator acknowledgment latency and is recorded, so it is not a fixed 1 s interval.

Prepare the proposed main schedule without contacting hardware.

```powershell
python experiments/004_dac_adc_startup/startup.py prepare --connection experiments/004_dac_adc_startup/connection.json --output experiments/004_dac_adc_startup/captures/main/series-NNN
```

After pilot review, each event command acquires three R sessions on the same open handle. The twenty-event schedule alternates power and RESET, ten of each. Each event still requires the printed physical action and a separate mark. Failed events block the next event. The first power event establishes the initial idle condition. Do not start the main series while power-ready observability is unresolved.

```powershell
python experiments/004_dac_adc_startup/startup.py event --series experiments/004_dac_adc_startup/captures/main/series-NNN --index 1 --port COMx --reviewed-pilots
python experiments/004_dac_adc_startup/startup.py analyze --events experiments/004_dac_adc_startup/captures/pilot/power-NNN experiments/004_dac_adc_startup/captures/pilot/reset-NNN --output experiments/004_dac_adc_startup/captures/pilot/summary-NNN
```

uart.bin retains all received bytes including pre-arm traffic and malformed lines. events.ndjson records offsets into that stream. Per-command run directories retain the original UART and 003 diagnostics, including first 64 values, late/full residuals and unchanged acceptance. manifest.json stores source and artifact hashes and failure reasons. A partial run keeps received data. Host timestamps cannot establish the physical reset edge, MCU-ready time, full discharge or cause of the analog outlier. Requested DTR/RTS values are logged but electrical behavior has not been measured.
