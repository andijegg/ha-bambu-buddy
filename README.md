# Bambu Buddy

Home Assistant integration for [Bambuddy](https://github.com/maziggy/bambuddy). It reads all printer data from
Bambuddy instead of talking to the printers itself, and it ships a dashboard card.

This is a community project. It is not part of Bambuddy and not affiliated with Bambu Lab.

## What you get

- Setup in the UI in five steps: address, access (sign in with a Bambuddy user or paste an API key), printers,
  Bambu account for MakerWorld, scope. Later: new key, new address, change printers and scope.
- Devices: Bambuddy, below it the printers, below them their AMS units.
- A print status with its own state for cancelled prints, acknowledged with "Plate cleared".
- The current stage as a fixed key (`paused_user`, `changing_filament`), HMS messages in English and German.
- A live connection over Bambuddy's WebSocket, plus a poll every 30 seconds (every 10 without the live connection).
- The card `bambu-buddy-card` with an editor: pick a printer, tick the AMS units to show.

## Requirements

- Home Assistant 2026.10 or later.
- Bambuddy 1.3.2 or later, reachable from Home Assistant. Tested with 1.3.2 and 1.4.0.
- An API key or a Bambuddy user. Without the right "Control Printer" the integration is read-only and says so
  under Repairs.

## Install

With the Marketplace (called HACS before Home Assistant 2026.11): add
`https://github.com/andijegg/ha-bambu-buddy` as a custom repository of type Integration, install "Bambu Buddy",
restart Home Assistant.

By hand: copy `custom_components/bambu_buddy` to `/config/custom_components/bambu_buddy` and restart Home Assistant.

Then Settings, Devices & services, Add integration, "Bambu Buddy". The card needs no further step: edit a
dashboard, Add card, "Bambu Buddy".

### Coming from the earlier name

Before it was published, this integration was called "Bambu" (`bambu`). If you ran that version: install Bambu
Buddy, restart, then add the integration "Bambu Buddy" once. It takes the old entry over with all devices and
entities; entity ids, names and history stay. Afterwards delete the folder `custom_components/bambu`. The event
on the bus is now `bambu_buddy_event`, the actions are `bambu_buddy.*`, and the card is `custom:bambu-buddy-card`
(`custom:bambu-card` keeps working).

## Entities

Per printer:

- Sensors: print status, last result, stage, progress, remaining time, end time, layers, job, temperatures (left and
  right with two nozzles), nozzle type and diameter, active filament, external spool(s), nozzle rack, maintenance,
  print hours, queue, Wi-Fi signal, HMS messages.
- Binary sensors: printing, connection, door, plate needs clearing, HMS messages, timelapse.
- Buttons: pause, resume, stop, plate cleared, clear HMS messages, refresh status.
- Chamber light, fans, target temperatures, print speed, air duct mode, active nozzle.
- Switches: the printer's detections, AMS backup spool.
- Camera, cover image, the event "Print", firmware.

Per AMS: humidity, temperature, slot 1 to 4 (type, colour, remaining), active, drying, drying time left, drying
temperature, connected nozzle, button "Stop drying".

On the Bambuddy device: prints, successful, failed and cancelled prints, print time, filament used, queue, Bambu
account, update.

A printer only gets what it has (no chamber heater on a P1S, no humidity on an AMS Lite).

## Print status

| State | Condition |
|---|---|
| `offline` | Bambuddy has no connection to the printer |
| `idle` | The printer reports IDLE, or an end state has been acknowledged |
| `preparing` | PREPARE or SLICING |
| `printing` | RUNNING |
| `paused` | PAUSE |
| `finished` | FINISH |
| `cancelled` | FAILED and Bambuddy reports a stop, or FAILED without a reason and without an HMS message |
| `failed` | FAILED with a reason or an HMS message |

A cancelled print returns to `idle` on its own after 10 minutes (configurable, 0 = never). Finished and failed stay
until "Plate cleared" is pressed. The acknowledgement survives a restart.

### A sensor that sees the empty plate

Optional, under Configure, "Sensor for the empty plate": pick, per printer, a sensor that knows whether the plate
is empty. The integration does not look at pictures itself; any sensor will do. Two that fit:

- Frigate 0.17 or newer, state classification: add the printer's camera to Frigate, create a classification of
  type "State" with the classes `empty` and `occupied`, draw the crop around the plate and sort a few dozen
  pictures of each. Frigate's integration then gives a sensor with the class as its state.
- A helper (`input_select`, template sensor) that an automation fills from an AI task looking at the camera
  picture.

After a print the plate counts as cleared once the sensor has first reported something other than the empty state
and then the empty state without a break for the set time (2 minutes by default). A sensor that says "empty" from
the start is not believed, so a classifier that does not recognise a print cannot clear the plate. What happens
then is the same as pressing "Plate cleared": Bambuddy is told, and its queue may start the next print.

For automations: the event entity "Print" per printer (started, paused, resumed, finished, cancelled, failed), and
the same as `bambu_buddy_event` on the event bus.

## Actions

`bambu_buddy.load_filament`, `unload_filament`, `refresh_rfid`, `start_drying`, `stop_drying`, `get_print_objects`,
`skip_objects`, `move_axis`, `home_axes`, `extrude`, `mark_maintenance_done`, `queue_add`, `queue_start`,
`queue_cancel`, `makerworld_import`.

## Card

```yaml
type: custom:bambu-buddy-card
printer: <device id of the printer>
show_printer: true        # false: AMS and spools only
ams: [<device id>, ...]   # leave out: every AMS of the printer
external_spools: true
camera: true
controls: true
temperatures: true
theme: app                # leave out: colours of the dashboard; app: a dark look of its own
```

The editor fills this in. The card finds its entities through the device, not through entity ids.

Preview with sample data: `python3 -m http.server 8765 --directory .`, then
`http://localhost:8765/tests/karte/demo.html`.

## Known limits

- No tool module and no print type: Bambuddy reports neither. A mounted laser module only shows as air duct mode
  "laser".
- After a restart of Home Assistant in the middle of an end state, a pending HMS message counts as a reason for
  "failed", even if it was there before the job.
- No G-code sending, no buzzer, no bed light: Bambuddy has no endpoint for them.
- Entity ids follow the printer's name in Bambuddy. If the Bambu Lab integration runs next to it with the same
  name, Home Assistant appends `_2`. Rename the device first.
- A printer that is off during setup only gets the entities every printer has. The rest appears after reloading
  the integration.

## Not verified

- Every command against a real printer. Verified is that each one reaches Bambuddy in the form its API
  description asks for.
- Signing in with user and password, creating a key, connecting the Bambu account: only against a stand-in.
- A stop at the printer itself. The rule for it (failed without a reason and without an HMS message) is an
  assumption; a stop through Bambuddy is confirmed.
- Printers other than the H2C, P1S and A1 mini.
- The sensor for the empty plate against a real classifier. Verified is the rule with a stand-in sensor.

## Development

- `custom_components/bambu_buddy/api/` runs without Home Assistant (`client.py`, `live.py`, `models.py`, `state.py`).
- `tools/texte.py` writes `strings.json` and the translations from one table. Change texts only there.
- `tools/aufzeichnung_schwaerzen.py` turns raw Bambuddy answers into test data without serial numbers or account
  data.
- `tools/pruefen.py`, `tools/pruefen_live.py`: read-only checks against a real Bambuddy.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component PyTurboJPEG ruff
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

## Third-party parts

The files `hms_de.json.gz` and `hms_en.json.gz` (texts of the printers' HMS and error codes) come from
[ha-bambulab](https://github.com/greghesp/ha-bambulab) and are used under its MIT licence, see
`custom_components/bambu_buddy/hms/LICENSE.txt`.

## Licence

MIT, see `LICENSE`.
