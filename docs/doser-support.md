# Doser support investigation

## Current state

The integration's BLE transport, session handling, frame parser, and schema-driven reads are reused for the Doser 5.6. A provisional read-only profile is now wired to the observed product key. It is an experiment, not a confirmed Doser 5.6 schema, and no dosing controls are exposed.

The Doser 5.6 advertises with the same generic `XPG-GAgent` name family as other Jebao Bluetooth controllers. The advertised name alone is not enough to distinguish a doser from a pump or wavemaker.

## Provisional profile

The Doser 5.6 advertisement decodes to product key `a97b4d69bc7b41648a10cec4e285d919`. A separate public Jebao integration contains 42-attribute P0 definitions for 4-head and 5-head Wi-Fi/BLE dosing pumps. Those definitions use 8 channel slots, schedule blobs of 96 bytes per slot, and status fields for calibration and timers. They do not include the Doser 5.6 product key and have not been verified against this device.

The first live report was 801 bytes and used P0 action `0x14`. The public 42-attribute layout expects 791 data bytes after its six-byte bitmap, while this report fits 790. The current read-only probe therefore uses the first 40 public attributes through `time1` and retains the observed six-byte bitmap; the two trailing fault flags are omitted. This is a working hypothesis, not a confirmed Doser 5.6 schema. All fields are non-writable, and doser setup omits the integration's pump and wavemaker switches, sliders, buttons, and schedule service. The diagnostic `Doser probe` sensor reports parsed scalar fields and schedule field lengths if decoding succeeds.

## Data needed before implementing doser controls

1. Compare the experimental response with the Doser 5.6 app's channel settings and schedule.
2. Verify attribute IDs, types, channel count, units, and schedule encoding from live reads.
3. Map each dosing channel: enable state, dose volume, daily schedule or interval, calibration, and any remaining-volume or fault fields the device reports.
4. Determine which operations the controller supports over BLE and the exact write/read-back behavior. Do not infer write commands from another product's schema.
5. Add anonymized protocol fixtures and parser tests before exposing any write controls.

## Implementation direction

Replace the provisional layout with a captured Doser 5.6 schema after live verification. Keep doser entities separate from pump and wavemaker controls. Add schedule and manual-dose controls only after command encoding and units are verified against the device.

## Capture notes

The Jebao mobile app and Home Assistant integration compete for the controller's single BLE connection. Close the app before an integration session. Do not include Bluetooth addresses, passcodes, or unredacted device captures in public issues or commits.

## Live-device observation

Home Assistant discovered the candidate as an `XPG-GAgent` controller and created an integration entry. Its advertisement uses the existing GAgent layout and decodes to product key `a97b4d69bc7b41648a10cec4e285d919`; the device exposes service `0000abf0-0000-1000-8000-00805f9b34fb`. The product key is not in the current schema registry, which is why the config flow could not identify it as a supported model.

The first status read could not connect because the device had not advertised recently enough to remain in the scanner's connectable history. A later scan saw the advertisement at roughly -60 to -76 dBm and Home Assistant reported a connection path. Home Assistant then completed BLE login and received a P0 report in a `0093` frame, action `0x14`, with an 801-byte payload. The 42-field public schema was one byte too long at the end, so the current read-only probe parses the first 40 fields and keeps the observed six-byte bitmap. After that change, the coordinator logged no fetch or parse error in the first post-restart updates. The UI state still needs a direct check; no dosing commands have been sent.

## User-provided Android app

The user supplied `Jebao+Aqua_3.4.76_APKPure.xapk` for offline inspection. Its bundled app strings include dosing datapoint labels such as `CH1SWTime`, `CH1Timer*`, `Timer1ON` through `Timer8ON`, and `IntervalT1` through `IntervalT8`. This supports the presence of per-channel schedules and enable flags in the app, but the XAPK does not contain a matching product-definition JSON for the observed product key. It does not confirm the P0 attribute IDs, types, lengths, or BLE reply format.

The probe logs only frame command IDs, payload lengths, P0 action bytes, and the attribute bitmap on a decode error; it does not log dose or schedule values.
