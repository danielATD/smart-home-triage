# Ticket SHT-04: Cameras and recorder (NVR)

- Customer: CUST-B32B024F
- Created: 2026-12-02 14:00 UTC
- Severity: high
- Status: needs field visit

## Reported by the customer

Four outdoor cameras show offline in the app since last night. Gate code is [REDACTED] if the tech comes.

## Diagnostic story

1. Are all cameras missing, or only some? **some**
2. Are the missing cameras all connected to the same switch? **yes**

Agent notes:

- All four on the garage switch per site record. Indoor cameras fine.
- Recorder at 10.0.20.5 reachable, channels 5 to 8 no video.

## Finding

Switch or its PoE budget failed. Cameras on it have no power.

## Plan B (what keeps the customer going today)

Restart the switch if the customer can safely reach it.

## For the field technician

Check the switch power supply and PoE budget; move the most important cameras to another switch.

Bring: PoE tester, spare switch

## Message sent to the customer

Hi,

Several cameras lost power at the same point. A technician will check that equipment.

A technician will visit to finish the repair. They already have the notes from today, so you will not need to explain it again.

