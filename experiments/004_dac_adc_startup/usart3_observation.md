# Independent USART3 startup observation

[Русский](usart3_observation_RU.md) · [Entry](README.md) · [Pilot evidence](pilot_results.md)

Design review dated 2026-12-17. This procedure is proposed. No independent recorder has been connected or qualified. The 60-session main series remains pending.

The question is whether MCU ready is transmitted while CN1 power returns but before the VCP becomes usable. The hypothesis is a loss of observability in the USB path. Retaining PD8 electrically across power-up can test it. A missing VCP frame alone does not prove this hypothesis or explain the ADC excursion.

## Routing and documentary conflict

[UM1974 Rev. 11](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo144-boards-mb1137-stmicroelectronics.pdf#page=27), section 7.9, describes simultaneous default VCP/Morpho availability. Table 9 instead specifies the following routing. Table 12 on page 30 repeats the mutually exclusive use instruction, although both ON entries are bold default states.

| Target net | VCP branch | Morpho branch |
| --- | --- | --- |
| PD8 / USART3_TX | SB5 → STLK_RX | SB7 → CN12-10 |
| PD9 / USART3_RX | SB6 ← STLK_TX | SB4 → CN11-69 |

Table 9 prescribes SB5 ON / SB7 OFF for TX to VCP and the inverse for Morpho. It likewise prescribes SB6 ON / SB4 OFF for RX to VCP and the inverse for Morpho.

The [ST MB1137 B-01 schematic mirrored by RPI](https://sites.ecse.rpi.edu/courses/static/ECSE-4790/_downloads/4677ee9f0d5d90b6e5e84d27a1a5ee71/MB1137-nucleo144-Schematics.pdf#page=2), sheets 2, 3 and 6, shows these parallel branches and labels all four bridges closed. ST-LINK receives at STM32F103 PA3. The mirror was read during this review. Direct retrieval of ST's schematic archive failed. The actual PCB revision and bridge states have not been inspected.

A passive receiver in parallel with the existing PD8–SB5–STLK_RX net is electrically feasible if loading and power-off behavior qualify. Preserve SB5 and SB6. Use CN12-10 only after confirming continuity to PD8 on this board. If SB7 is open, that header is isolated. An accessible PD8-side pad or closed SB5 could instead support a secured temporary high-impedance contact after physical inspection. Do not assume pad numbering, touch MCU legs with loose clips, or solder a wire. Header ground CN12-9 is a candidate, subject to orientation verification. No bridge change is proposed. The discrepancy prevents unconditional wiring instructions.

## Receiver and electrical qualification

Prefer a logic analyzer with independent USB/power, raw waveform export, pretrigger or continuous recording, configurable 3.3 V input thresholds, at least 2 MS/s and preferably 10 MS/s. Proposed loading targets are at least 1 MΩ and at most 10 pF including probe and wiring. These are engineering selection targets requiring verification against waveform integrity.

An independently powered USB–UART is a second option with RX and common ground only. It must accept 3.3 V CMOS UART and remain enumerated when CN1 disconnects. Its receive timing is normally limited by USB buffering and driver delivery. Record model, adapter circuit, receiver IC, voltage specification, input bias and power-off leakage. A logic-level label alone is insufficient. Leave TX, RTS, DTR, VCC, 5 V and any power-providing Vref physically disconnected. PD9 remains exclusively on the existing command path. RS-232 voltage signaling is unsuitable.

[STM32F767 DS11532 Rev. 9](https://www.st.com/resource/en/datasheet/stm32f767zi.pdf#page=75) identifies PD8 as FT. Its absolute voltage and injection limits, including power sequencing, need checking for the actual circuit. [STM32F103 DS5319](https://www.st.com/resource/en/datasheet/stm32f103cb.pdf#page=29) does not mark PA3 as FT. Both devices share the observed net through SB5. FT on PD8 does not qualify the complete unpowered board.

A receiver can source current through pull-ups, protection, indicator circuits or accidental output configuration. CN1 removal can leave both target and ST-LINK unpowered. Do not assume a particular PD8 clamp or that a series resistor alone prevents back-power.

Before board contact, qualify the exact receiver on a separate fixture in every powered/unpowered combination. Measure open-circuit input voltage, source/sink current and effective capacitance. Check that software, opening the port and USB reconnection do not enable pulls or outputs. Select a passive input or specified power-off isolation if necessary. Include NRST and supply-sense channels in this review. Set numerical leakage/loading limits from the chosen devices' specifications before testing.

A later board pilot must compare target VDD and ST-LINK supply decay against the recorder-disconnected baseline with CN1 off. Record instrument range, resolution and uncertainty and test for sustained rail elevation or altered discharge. Qualification requires no detectable added powering within the declared measurement bounds and compliance with each device specification. Finite measurement resolution cannot prove zero current. No equipment model or electrical qualification is confirmed yet.

## Acquisition and synchronization requirements

The existing [board UART configuration](../000_bringup/exp000_bringup/Src/board.c) is USART3, PD8/PD9 AF7, 115200 baud, 8 data bits, no parity, one stop bit, idle high. The exact ready frame is 45 bytes ending in LF. Its minimum wire duration without gaps is 3.90625 ms. Keep all raw bytes, framing errors, partial frames, pretrigger samples and failed attempts. Never discard a capture for missing ready.

Arm the independent recorder before any power action. Record PD8 and, when electrically qualified, target VDD rise and NRST on the same device timebase. Distinguish CN1 removal, USB enumeration, VDD threshold crossing, NRST release, first/last ready bit, VCP presence/open, operator acknowledgment, R write begin/end and response bytes. A digital supply-sense threshold does not measure full discharge or analog ramp shape.

Store device sample indices, rate, trigger location, threshold, clock accuracy, dropped-buffer/overflow status, decoder version and settings, host UTC and monotonic timestamps, byte offsets and both clock domains. Record supply-sense threshold and uncertainty. Host acknowledgment bounds the operator action. VCP appearance and successful open do not timestamp target power. UM1974 section 7.4.1 describes USB-controlled target power, which also prevents treating CN1 insertion as target VDD rise.

Do not subtract independent and host timestamps without a measured clock mapping. Use a common recorded marker with a documented offset/drift uncertainty, or report separate intervals and unresolved cross-domain ordering. Two USB–UART logs alone cannot locate electrical reset or power edges. Keep R exclusively on VCP and record its host write interval and decoder-visible response. Byte-identical ready and overlapping response sequences help align records but do not remove USB latency uncertainty.

## Proposed preliminary verification

1. Retain current wiring. Record PCB revision, photographs and actual bridge states. Plan any continuity measurement with board and instruments unpowered. No changes to jumpers or solder bridges.
2. Choose the receiver and qualify its electrical behavior on a separate fixture. Freeze numerical bounds, software configuration, raw export and overflow checks. Confirm decoding with a known 115200 8N1 source.
3. Before each later connection change, print exact contacts, orientation, power state, untouched contacts and disconnection order. Obtain operator confirmation. A conditional template is to disconnect CN1, retain D24/CN7-17→D32/CN10-29, keep DSO-TC3 tip/ground off, attach qualified ground first and input to the verified PD8 net, leave every output/power pin off, arm the recorder, then reconnect CN1. Resolve the contact and receiver first. This is not a request to wire now.
4. Compare power-off rail decay with and without the receiver. Stop if back-power, excess loading or unstable contact is observed. Preserve failures.
5. With stable power, collect three separately armed hardware RESET pilots. Initially observe ready without R. Keep VCP open. Confirm independent ready bytes against VCP and check framing, idle level and no overflow. Then test a separately declared single-R pilot through VCP.
6. Collect three separately armed CN1 power pilots with at least 5 s off, recording VDD/NRST where qualified. Do not substitute RESET if ready is absent. Preserve independent and VCP streams even when they disagree. Capture the full first response in a separately declared single-R pilot.
7. Review all attempts. The proposed recorder gate requires every verification event to retain a complete fresh ready with no framing/overflow errors, valid electrical qualification and unchanged original TARGET acceptance for each R. These gates qualify observability only. Three successes do not estimate a reliability probability. If only USB–UART is available, mark electrical timing unresolved.
8. Store preliminary evidence in captures/independent-precheck and reviewed evidence in results/independent-precheck, separate from captures/main. Retain raw native waveform, decoded UART, both event logs, connection record, operator actions, hardware settings, source hashes, uncertainty and outcomes. Hash immutable originals and regenerate analysis in new directories.
9. Present results before the main series. The current startup.py observes one serial channel and has no independent-receiver integration. Plan that implementation and test clock mapping, split/malformed ready, event ordering, loss, overflow and failure retention before using it. Freeze the main ready-to-R policy after reviewing acknowledgment latency.

The original signals, acceptance and firmware remain fixed. Independent observation changes the measurement setup and needs new pilots. RESET-associated ADC[0] = 1630 for DAC 1024 is confirmed in two existing records. No distinguishing evidence identifies its physical cause.
