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
- Bambuddy 1.3.2 or later, reachable from Home Assistant. Tested with 1.3.2, 1.4.0 and 1.4.1.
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
- Buttons: pause, resume, stop, plate cleared, print next plate, clear HMS messages, refresh status.
- Chamber light, fans, target temperatures, print speed, air duct mode, active nozzle.
- Switches: the printer's detections, AMS backup spool.
- Camera, cover image, the event "Print", firmware.

Per AMS: humidity, temperature, slot 1 to 4 (type, colour, remaining), active, drying, drying time left, drying
temperature, connected nozzle, button "Stop drying". The drying sensor carries `max_temperature`, `remote_start`
and `while_printing`.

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

### The empty plate, seen by an AI or a sensor

Optional, under Configure, "Empty plate: AI and sensors". Either way the result is the same as pressing "Plate
cleared": Bambuddy is told, and its queue may start the next print.

**An AI looks at the camera picture.** Pick an AI task entity (Home Assistant's `ai_task`: Claude, OpenAI, Google,
or a local model that takes pictures). When a print has ended, the model gets the printer's camera picture and
answers whether the bed is empty and what is mounted on it. While the plate waits it looks again at the set
interval (5 minutes by default), and only asks the model when the picture has changed since the last look. Two
looks in a row that find the bed empty with a confidence of at least 70 clear the plate. If the chamber light is
off, it is switched on for the look and off again. No training, no extra software.

This adds, per printer:

- sensor "Plate": `empty`, `occupied`, `unclear`, with the model's confidence and a one-sentence note
- sensor "Plate type": `build_plate`, `laser_platform`, `cutting_mat`, `none`, `unclear`
- button "Check plate": looks now, whatever the printer is doing, for example before a job is sent to check that
  the right plate is in

"What the AI should know" takes a hint in your own words, for things in the picture that are not a print.

**A sensor knows.** Instead, pick per printer a sensor that tells whether the plate is empty, for example a state
classification from Frigate 0.17 or newer (classes `empty` and `occupied`, the crop around the plate). After a
print the plate counts as cleared once that sensor has first reported something other than the empty state and
then the empty state without a break for the set time. A printer with a sensor is not shown to the AI.

For automations: the event entity "Print" per printer (started, paused, resumed, finished, cancelled, failed), and
the same as `bambu_buddy_event` on the event bus.


**Teaching it.** The AI judges better when it has seen this printer's own bed. The action `bambu_buddy.learn_plate`
keeps the camera's present picture as a reference: pick the printer and what the picture shows (empty bed, occupied
bed, laser platform, cutting mat, rotary attachment, bare heat bed). One picture per printer and kind; every look
then sends the references along and tells the model which is which. `bambu_buddy.forget_plate` removes them.
Pictures that hold for every printer can be put by hand into `config/bambu_buddy/plate_examples/all/`, named after
what they show (`laser_platform.jpg`, `cutting_mat_2.jpg`).

**Only after a visit.** Somebody has to come and take the print off. Pick a camera's person detection in the
printers' room and the AI is asked only once somebody was there after the print ended and has left again, and only
about the printer that has finished. If somebody is in the room when the print ends, it waits until they have gone.
A presence or motion sensor can be added as a stand-in: it only counts when the camera saw no visit, because such
sensors often stay on for minutes. Without a camera it decides alone.

**It keeps learning.** After every finished print the integration keeps the camera's picture as "occupied", after
every plate somebody reported clear by hand as "empty": the newest three of each. What the AI itself found empty
is not kept, so it does not teach itself its own mistakes. Of each kind the newest two pictures go along with a look.

## Updating Bambuddy from Home Assistant

A new Bambuddy release shows up as an update in Home Assistant. Bambuddy cannot update itself in Docker, so the
"Install" button needs a small helper on the Docker host (Linux with systemd, Docker Compose, Python 3.11 or later).
Without it, new releases are only shown.

The helper pulls the image, stops Bambuddy, backs up the database and its keys, starts the new version and waits
until it answers. If it does not, the old image and the old database come back. Bambuddy is away for about half a
minute; printers go on printing. The newest three backups (`backups/` next to `docker-compose.yml`) and old images are
kept. Only the Bambuddy service is touched.

On the Docker host, as root, from a copy of this repository:

```bash
install -D -m 755 updater/bambuddy_updater.py /opt/bambuddy-updater/bambuddy_updater.py
install -m 600 updater/bambuddy-updater.env.example /etc/bambuddy-updater.env   # then edit it
install -m 644 updater/bambuddy-updater.service /etc/systemd/system/bambuddy-updater.service
systemctl daemon-reload && systemctl enable --now bambuddy-updater
```

In `/etc/bambuddy-updater.env`, `ALLOW` is Home Assistant's address; nobody else may ask. The helper also checks the
integration's API key with Bambuddy, it needs "Control Printer". It speaks plain HTTP: keep it in your own network.

Then in Home Assistant: Bambu Buddy, Configure, "Update Bambuddy", enter for example `192.168.1.50:8056`.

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

Every AMS 2 Pro and AMS HT carries a "Dry" button. It opens the settings the printer's own screen offers: filament,
temperature (up to 65 °C in an AMS 2 Pro, 85 °C in an AMS HT), duration and whether the spool turns. While a unit
dries, the button shows the time left and opens the stop. A P1P or P1S starts drying only from its own screen; there
the button says so and still shows a drying that runs.

A job with several plates prints its first plate at once; every further plate waits in Bambuddy's queue for a start
by hand (`manual_start`). The button "Print next plate" starts the next one, and the card shows it as "Print plate N"
with a question first, because the plate must be empty. If Bambuddy still counts the last print as on the plate, the
button reports the plate cleared before it starts. It is unavailable while nothing waits, while a print runs, and
while a job that was just released has not started yet, so that a second press cannot send the plate after next onto
a full bed. Its attributes carry `item_id`, `name`, `plate` and `waiting`.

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
- Printers other than the H2C, P1S, A1 mini and A2L. On the A2L only the entities and its AMS Lite were looked at.
- The sensor for the empty plate against a real classifier. Verified is the rule with a stand-in sensor.
- The AI's judgement over many prints. Verified is one look per printer on an H2C, a P1S and an A1 mini with
  Claude, and the rule around it with a stand-in.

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
