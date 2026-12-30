# Doser 5.6 support

## Device and schema evidence

The observed Bluetooth device advertises as `XPG-GAgent-b9d7`, exposes service
`0000abf0-0000-1000-8000-00805f9b34fb`, and reports product key
`a97b4d69bc7b41648a10cec4e285d919`. This key matches the exact Jebao Aqua 3.4.76 APK
product definition named “Bluetooth multi-head dosing pump.” That definition contains 42
attributes and a 790-byte data area. The observed status report is 801 bytes: a five-byte
prefix, six-byte bitmap, and 790-byte data area. The attribute layout and lengths now match
that definition.

The schema fields are `switch`; eight manual channel flags; eight timer flags; calibration
and fault flags; selected calibration channel; configured channel count; eight interval
settings; calibration amount and calibration duration; eight 96-byte schedules; and device
date/time. The APK says only `OpenCircuit`, `Fault_UART`, and `time1` are read-only. The app
defines `channelTTL` as 1–8, interval settings as 0–30, `Calib1` as 10–100, and `time1` as
10–250 seconds. The APK does not state the units for the interval or calibration amount.

## Home Assistant entities

The doser gets its own entities; it does not use the pump or wavemaker mode controls:

- Main power, per-channel channel controls, calibration, and per-channel schedule enable
  switches.
- A per-channel dose button that re-arms a channel flag before triggering it.
- Configured channel count, calibration amount, and per-channel gap setting numbers.
- Calibration channel select.
- Doser fault binary sensor for open-circuit and UART flags.
- Per-channel schedule details and total volume per schedule cycle sensors, plus calibration
  run time and a diagnostic status sensor.
- Clock synchronization button.

The related `jebao-bt` project parses each 96-byte `CHxSWTime` field as 24 four-byte
records: hour, minute, reserved byte, and dose volume in mL. It groups them as 12 eight-byte
blocks and stops at the first all-zero block. That record shape is used here for schedule
display and the `jebao_aqua_ble.set_dosing_schedule` entity service. When the interval setting
is zero, the schedule sensor shows the next dose; otherwise it shows a compact dose-count and
total-volume summary. The full schedule and volume per cycle remain in entity attributes. The
service targets a channel schedule switch, requires its timer to be off, accepts up to 24
unique `{time, dose_ml}` entries, and verifies the write with a fresh status read. The reserved
byte is written as zero. The related project labels a nonzero interval as pause days, but that
unit has not been confirmed for the Doser 5.6.

## Remaining live verification

The product configuration and total packet size are exact evidence for the layout, but the
entity mapping is still being checked against live values. The controller can send short
`P0_REPORT` delta notifications as well as a complete status snapshot. Status reads now ignore
delta notifications and accept only a reply containing every schema attribute. If the device
acknowledges a write but a complete read-back cannot be obtained, the command may still have
changed the device; check its current state before retrying.

For single-attribute doser writes, the integration can verify a matching delta report and
merge it into the last complete status snapshot. This avoids waiting for the normal coordinator
poll or a full status response after a manual dose, timer, or setting change.

Schedule encoding is supported by a related Jebao integration, not a capture of this exact
device. Confirm channel count, schedule display, calibration behavior, interval meaning, and
schedule write/read-back before treating those operations as verified. The APK shows separate
master power and Channel N booleans; it describes Channel N as a manual switch. On the connected
Doser 5.6, setting Channel 1 on started the motor for a few seconds while the Home Assistant
channel flag remained on. The dose amount and the reason the motor stops are not known. The dose
button clears an already-on channel flag and then sets it again to create a fresh start edge; the
raw Channel N switch remains available for direct control.

## Capture notes

The Jebao app and Home Assistant compete for the controller's single BLE connection. Close
the app before an integration session. Keep Bluetooth addresses, passcodes, and unredacted
captures out of public issues and commits. The development doser is not connected to an
aquarium; no experiment should be applied to an installed doser without checking its current
schedule and tubing first.
