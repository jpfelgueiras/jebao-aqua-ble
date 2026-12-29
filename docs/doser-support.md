# Doser support investigation

## Current state

The integration currently supports two Gizwits product schemas: Bluetooth return pumps and wavemakers. Its BLE transport, session handling, frame parser, and schema-driven attribute packing can likely be reused for a doser. Dosing pumps are not currently supported.

The Doser 5.6 advertises with the same generic `XPG-GAgent` name family as other Jebao Bluetooth controllers. The advertised name alone is not enough to distinguish a doser from a pump or wavemaker.

## Data needed before implementing doser controls

1. Capture the doser's manufacturer advertisement data and identify its Gizwits product key.
2. Read the doser's initial status using the existing BLE session and record the attribute IDs, types, and values.
3. Map each dosing channel: enable state, dose volume, daily schedule or interval, calibration, and any remaining-volume or fault fields the device reports.
4. Determine which operations the controller supports over BLE and the exact write/read-back behavior. Do not infer write commands from another product's schema.
5. Add anonymized protocol fixtures and parser tests before exposing any write controls.

## Implementation direction

Add a dedicated doser schema and model type only after the product key and attribute layout are verified. Keep doser entities separate from pump and wavemaker controls. Initially expose confirmed read-only state; add schedule and manual-dose controls only after command encoding and units are verified against the device.

## Capture notes

The Jebao mobile app and Home Assistant integration compete for the controller's single BLE connection. Close the app before an integration session. Do not include Bluetooth addresses, passcodes, or unredacted device captures in public issues or commits.

## Live-device observation

Home Assistant discovered the candidate as an `XPG-GAgent` controller and created an integration entry. The first status read could not connect because the device had not advertised recently enough to remain in the scanner's connectable history. The product key and channel schema are still unknown; no dosing commands have been sent.
