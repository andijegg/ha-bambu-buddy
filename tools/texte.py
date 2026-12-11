"""Writes strings.json and the translations from one table, so English and
German never drift apart.  python tools/texte.py"""

from __future__ import annotations

import json
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "custom_components" / "bambu_buddy"

# path -> (English, German)
T: dict[str, tuple[str, str]] = {}


def t(path: str, en: str, de: str) -> None:
    T[path] = (en, de)


# --- setting up -------------------------------------------------------------
t("config.step.user.title", "Connect Bambuddy", "Bambuddy verbinden")
t(
    "config.step.user.description",
    "Step 1 of 5. Enter the address you open Bambuddy with in your browser.",
    "Schritt 1 von 5. Trag die Adresse ein, unter der du Bambuddy im Browser öffnest.",
)
t("config.step.user.data.url", "Address", "Adresse")
t("config.step.user.data.verify_ssl", "Verify the SSL certificate", "SSL-Zertifikat prüfen")
t(
    "config.step.user.data_description.url",
    "For example 192.168.1.50:8050 or https://bambuddy.example.com",
    "Zum Beispiel 192.168.1.50:8050 oder https://bambuddy.example.com",
)
t(
    "config.step.user.data_description.verify_ssl",
    "Only matters for an https address. Turn it off for a self-signed certificate.",
    "Zählt nur bei einer https-Adresse. Bei einem selbst ausgestellten Zertifikat ausschalten.",
)
t("config.step.access.title", "Access", "Zugang")
t(
    "config.step.access.description",
    "Step 2 of 5. Bambuddy {version} answered. Home Assistant needs an API key. Sign in and it creates the key "
    "itself, or enter one you created in Bambuddy.",
    "Schritt 2 von 5. Bambuddy {version} hat geantwortet. Home Assistant braucht einen API-Schlüssel. Melde dich an, "
    "dann legt Home Assistant den Schlüssel selbst an, oder trag einen ein, den du in Bambuddy angelegt hast.",
)
t("config.step.access.menu_options.login", "Sign in with my Bambuddy user", "Mit meinem Bambuddy-Benutzer anmelden")
t("config.step.access.menu_options.api_key", "Enter an API key", "API-Schlüssel eingeben")
t("config.step.login.title", "Sign in to Bambuddy", "Bei Bambuddy anmelden")
t(
    "config.step.login.description",
    'Home Assistant signs in once, creates the API key "Home Assistant" and forgets name and password.',
    "Home Assistant meldet sich einmal an, legt den API-Schlüssel „Home Assistant“ an und vergisst Name und Passwort.",
)
t("config.step.login.data.username", "User name", "Benutzername")
t("config.step.login.data.password", "Password", "Passwort")
t("config.step.two_factor.title", "Second factor", "Zweiter Faktor")
t(
    "config.step.two_factor.description",
    "Enter the code from your authenticator app, or the one Bambuddy sent by mail.",
    "Trag den Code aus deiner Authenticator-App ein oder den, den Bambuddy per Mail geschickt hat.",
)
t("config.step.two_factor.data.code", "Code", "Code")
t("config.step.api_key.title", "API key", "API-Schlüssel")
t(
    "config.step.api_key.description",
    'Create the key in Bambuddy ({url}) under Settings, API Keys. It needs "Read Status". With "Control Printer" '
    'the printers can be controlled from Home Assistant, with "Access Cloud" MakerWorld works.',
    "Leg den Schlüssel in Bambuddy ({url}) unter Einstellungen, API-Schlüssel an. Er braucht „Read Status“. Mit "
    "„Control Printer“ lassen sich die Drucker aus Home Assistant steuern, mit „Access Cloud“ geht MakerWorld.",
)
t("config.step.api_key.data.api_key", "API key", "API-Schlüssel")
t("config.step.printers.title", "Printers", "Drucker")
t(
    "config.step.printers.description",
    "Step 3 of 5. These printers are set up in Bambuddy. Untick the ones Home Assistant should not show.\n\n"
    "The key may: control printers {control}, show the camera {camera}, use the Bambu account {cloud}.",
    "Schritt 3 von 5. Diese Drucker sind in Bambuddy eingerichtet. Nimm den Haken bei denen weg, die Home Assistant "
    "nicht zeigen soll.\n\nDer Schlüssel darf: Drucker steuern {control}, Kamera zeigen {camera}, Bambu-Konto "
    "nutzen {cloud}.",
)
t("config.step.printers.data.printers", "Printers", "Drucker")
t("config.step.cloud.title", "Bambu account for MakerWorld", "Bambu-Konto für MakerWorld")
t(
    "config.step.cloud.description",
    "Step 4 of 5. Bambuddy has no Bambu account for this user yet. MakerWorld needs one. Sign in here or skip this "
    "step. The password goes to Bambuddy and is not stored in Home Assistant.",
    "Schritt 4 von 5. Bambuddy hat für diesen Benutzer noch kein Bambu-Konto. MakerWorld braucht eins. Melde dich "
    "hier an oder überspring den Schritt. Das Passwort geht an Bambuddy und wird in Home Assistant nicht gespeichert.",
)
t("config.step.cloud.data.email", "E-mail of the Bambu account", "E-Mail des Bambu-Kontos")
t("config.step.cloud.data.password", "Password", "Passwort")
t("config.step.cloud.data.region", "Region", "Region")
t("config.step.cloud.data.skip", "Skip, connect later in Bambuddy", "Überspringen, später in Bambuddy verbinden")
t("config.step.cloud_code.title", "Confirmation code", "Bestätigungscode")
t(
    "config.step.cloud_code.description",
    "Bambu Lab sent a code to {email}, or asks for the one from your authenticator app.",
    "Bambu Lab hat einen Code an {email} geschickt oder verlangt den aus deiner Authenticator-App.",
)
t("config.step.cloud_code.data.code", "Code", "Code")
t("config.step.scope.title", "What to show", "Umfang")
t(
    "config.step.scope.description",
    "Step 5 of 5. Printers chosen: {printers}. Control {control}, camera {camera}, Bambu account connected "
    "{account}.\n\n"
    'After this the card "Bambu Buddy" is ready in every dashboard under Add card.',
    "Schritt 5 von 5. Gewählte Drucker: {printers}. Steuern {control}, Kamera {camera}, Bambu-Konto verbunden "
    "{account}.\n\n"
    "Danach steht die Karte „Bambu Buddy“ in jedem Dashboard unter Karte hinzufügen bereit.",
)
for step in ("config.step.scope", "options.step.scope"):
    t(f"{step}.data.camera", "Camera", "Kamera")
    t(f"{step}.data.queue", "Queue", "Warteschlange")
    t(f"{step}.data.maintenance", "Maintenance", "Wartung")
    t(f"{step}.data.statistics", "Statistics", "Statistik")
    t(
        f"{step}.data.auto_acknowledge_minutes",
        "Cancelled print back to idle after",
        "Abgebrochener Druck zurück auf Bereit nach",
    )
    t(
        f"{step}.data_description.auto_acknowledge_minutes",
        '0: never by itself. Finished and failed prints always wait for "Plate cleared".',
        "0: nie von selbst. Fertige und fehlgeschlagene Drucke warten immer auf „Platte frei“.",
    )
t("config.step.reauth_confirm.title", "New API key", "Neuer API-Schlüssel")
t(
    "config.step.reauth_confirm.description",
    "Bambuddy at {url} no longer accepts the stored key. Create a new one in Bambuddy and enter it here.",
    "Bambuddy unter {url} nimmt den gespeicherten Schlüssel nicht mehr an. Leg in Bambuddy einen neuen an und trag "
    "ihn hier ein.",
)
t("config.step.reauth_confirm.data.api_key", "API key", "API-Schlüssel")
t("config.step.reconfigure.title", "New address", "Neue Adresse")
t(
    "config.step.reconfigure.description",
    "Where Bambuddy is reachable now. The key stays.",
    "Unter welcher Adresse Bambuddy jetzt erreichbar ist. Der Schlüssel bleibt.",
)
t("config.step.reconfigure.data.url", "Address", "Adresse")
t("config.step.reconfigure.data.verify_ssl", "Verify the SSL certificate", "SSL-Zertifikat prüfen")

t(
    "config.error.cannot_connect",
    "Bambuddy does not answer at this address.",
    "Bambuddy antwortet unter dieser Adresse nicht.",
)
t("config.error.invalid_url", "This is not a valid address.", "Das ist keine gültige Adresse.")
t(
    "config.error.invalid_auth",
    "Bambuddy does not know this key, or it is disabled or expired.",
    "Bambuddy kennt diesen Schlüssel nicht, oder er ist abgeschaltet oder abgelaufen.",
)
t(
    "config.error.missing_permission",
    'The key may not read printers. Create a key with "Read Status".',
    "Der Schlüssel darf keine Drucker lesen. Leg einen Schlüssel mit „Read Status“ an.",
)
t("config.error.invalid_login", "User name or password is wrong.", "Benutzername oder Passwort stimmt nicht.")
t("config.error.invalid_code", "The code is wrong or expired.", "Der Code ist falsch oder abgelaufen.")
t(
    "config.error.cloud_failed",
    "Bambu Lab refused the sign-in. Check e-mail, password and region.",
    "Bambu Lab hat die Anmeldung abgelehnt. Prüf E-Mail, Passwort und Region.",
)
t(
    "config.error.other_bambuddy",
    "The Bambuddy at this address does not know the stored key. It is another server.",
    "Das Bambuddy unter dieser Adresse kennt den gespeicherten Schlüssel nicht. Es ist ein anderer Server.",
)
t("config.abort.already_configured", "This Bambuddy is already set up.", "Dieses Bambuddy ist schon eingerichtet.")
t("config.abort.reauth_successful", "The new key works.", "Der neue Schlüssel funktioniert.")
t("config.abort.reconfigure_successful", "The new address works.", "Die neue Adresse funktioniert.")
t("config.abort.cannot_connect", "Bambuddy stopped answering.", "Bambuddy antwortet nicht mehr.")
t(
    "config.abort.taken_over",
    "The entry of the earlier integration \"Bambu\" was taken over with all devices and entities.",
    "Der Eintrag der früheren Integration „Bambu“ wurde mit allen Geräten und Entitäten übernommen.",
)
t(
    "config.abort.take_over_failed",
    "The entry of the earlier integration \"Bambu\" could not be taken over. The log says why.",
    "Der Eintrag der früheren Integration „Bambu“ ließ sich nicht übernehmen. Der Grund steht im Protokoll.",
)
t(
    "config.abort.key_create_denied",
    'This user may not create API keys. Let an administrator give the permission "api_keys:create", or create a '
    'key in Bambuddy under Settings, API Keys and start again with "Enter an API key".',
    "Dieser Benutzer darf keine API-Schlüssel anlegen. Lass dir von einem Administrator das Recht „api_keys:create“ "
    "geben, oder leg in Bambuddy unter Einstellungen, API-Schlüssel einen Schlüssel an und fang mit „API-Schlüssel "
    "eingeben“ neu an.",
)

t("options.step.init.title", "Bambu Buddy", "Bambu Buddy")
t("options.step.init.menu_options.printers", "Choose printers", "Drucker wählen")
t("options.step.init.menu_options.scope", "What to show", "Umfang")
t("options.step.printers.title", "Printers", "Drucker")
t(
    "options.step.printers.description",
    "Ticked printers show in Home Assistant. A printer you untick goes with its AMS units and entities; nothing "
    "changes in Bambuddy.",
    "Drucker mit Haken erscheinen in Home Assistant. Ein Drucker ohne Haken verschwindet mit seinen AMS und "
    "Entitäten. In Bambuddy ändert sich nichts.",
)
t("options.step.printers.data.printers", "Printers", "Drucker")
t("options.step.scope.title", "What to show", "Umfang")
t("options.abort.cannot_connect", "Bambuddy does not answer.", "Bambuddy antwortet nicht.")

t("selector.region.options.global", "Global", "Weltweit")
t("selector.region.options.china", "China", "China")
t("selector.axis.options.x", "X (left and right)", "X (links und rechts)")
t("selector.axis.options.y", "Y (front and back)", "Y (vor und zurück)")
t("selector.axis.options.z", "Z (bed)", "Z (Bett)")
t("selector.axes.options.all", "All axes", "Alle Achsen")
t("selector.axes.options.xy", "X and Y", "X und Y")
t("selector.axes.options.z", "Z", "Z")

# --- entities ---------------------------------------------------------------
t("entity.sensor.print_status.name", "Print status", "Druckstatus")
for key, en, de in (
    ("offline", "Offline", "Offline"),
    ("idle", "Idle", "Bereit"),
    ("preparing", "Preparing", "Bereitet vor"),
    ("printing", "Printing", "Druckt"),
    ("paused", "Paused", "Pausiert"),
    ("finished", "Finished", "Fertig"),
    ("cancelled", "Cancelled", "Abgebrochen"),
    ("failed", "Failed", "Fehlgeschlagen"),
    ("unknown", "Unknown", "Unbekannt"),
):
    t(f"entity.sensor.print_status.state.{key}", en, de)
t("entity.sensor.last_result.name", "Last result", "Letztes Ergebnis")
t("entity.sensor.last_result.state.completed", "Finished", "Fertig")
t("entity.sensor.last_result.state.cancelled", "Cancelled", "Abgebrochen")
t("entity.sensor.last_result.state.failed", "Failed", "Fehlgeschlagen")
for key, en, de in (
    ("progress", "Progress", "Fortschritt"),
    ("remaining_time", "Remaining time", "Restzeit"),
    ("end_time", "End time", "Endzeit"),
    ("current_layer", "Current layer", "Aktuelle Schicht"),
    ("total_layers", "Total layers", "Schichten gesamt"),
    ("job_name", "Job", "Auftrag"),
    ("printable_objects", "Printable objects", "Druckbare Objekte"),
    ("nozzle_temperature", "Nozzle temperature", "Düsentemperatur"),
    ("left_nozzle_temperature", "Left nozzle temperature", "Linke Düse Temperatur"),
    ("right_nozzle_temperature", "Right nozzle temperature", "Rechte Düse Temperatur"),
    ("bed_temperature", "Bed temperature", "Betttemperatur"),
    ("chamber_temperature", "Chamber temperature", "Kammertemperatur"),
    ("nozzle_type", "Nozzle type", "Düsentyp"),
    ("nozzle_diameter", "Nozzle diameter", "Düsendurchmesser"),
    ("left_nozzle_type", "Left nozzle type", "Linke Düse Typ"),
    ("left_nozzle_diameter", "Left nozzle diameter", "Linke Düse Durchmesser"),
    ("right_nozzle_type", "Right nozzle type", "Rechte Düse Typ"),
    ("right_nozzle_diameter", "Right nozzle diameter", "Rechte Düse Durchmesser"),
    ("hotend_fan", "Hotend fan", "Hotend-Lüfter"),
    ("wifi_signal", "Wi-Fi signal", "WLAN-Signal"),
    ("hms_count", "HMS message count", "Anzahl HMS-Meldungen"),
    ("nozzle_rack", "Nozzle rack {place}", "Düsenmagazin {place}"),
    ("print_hours", "Print hours", "Druckstunden"),
    ("printer_queue", "Queue", "Warteschlange"),
    ("ams_humidity", "Humidity", "Luftfeuchtigkeit"),
    ("ams_temperature", "Temperature", "Temperatur"),
    ("drying_remaining_time", "Drying time left", "Trocknen Restzeit"),
    ("drying_temperature", "Drying temperature", "Trocknungstemperatur"),
    ("total_prints", "Prints", "Drucke"),
    ("successful_prints", "Successful prints", "Erfolgreiche Drucke"),
    ("failed_prints", "Failed prints", "Fehlgeschlagene Drucke"),
    ("cancelled_prints", "Cancelled prints", "Abgebrochene Drucke"),
    ("print_hours_total", "Print time", "Druckzeit"),
    ("filament_used", "Filament used", "Filament verbraucht"),
    ("queue", "Queue", "Warteschlange"),
):
    t(f"entity.sensor.{key}.name", en, de)
for key, en, de in (
    ("active_filament", "Active filament", "Aktives Filament"),
    ("external_spool", "External spool", "Externe Spule"),
    ("left_external_spool", "Left external spool", "Linke externe Spule"),
    ("right_external_spool", "Right external spool", "Rechte externe Spule"),
    ("tray_1", "Slot 1", "Fach 1"),
    ("tray_2", "Slot 2", "Fach 2"),
    ("tray_3", "Slot 3", "Fach 3"),
    ("tray_4", "Slot 4", "Fach 4"),
):
    t(f"entity.sensor.{key}.name", en, de)
    t(f"entity.sensor.{key}.state.empty", "Empty", "Leer")
t("entity.sensor.active_filament.state.none", "None", "Keins")
t("entity.sensor.nozzle_rack.state.empty", "Empty", "Leer")
t("entity.sensor.connected_nozzle.name", "Connected nozzle", "Verbundene Düse")
t("entity.sensor.connected_nozzle.state.left", "Left", "Links")
t("entity.sensor.connected_nozzle.state.right", "Right", "Rechts")
t("entity.sensor.stage.name", "Stage", "Arbeitsschritt")
_stages = json.loads((Path(__file__).parent / "arbeitsschritte.json").read_text(encoding="utf-8"))
for key in _stages["en"]:
    t(f"entity.sensor.stage.state.{key}", _stages["en"][key], _stages["de"][key])
t("entity.sensor.stage.state.unknown", "Unknown", "Unbekannt")
t("entity.sensor.maintenance.name", "Maintenance", "Wartung")
t("entity.sensor.maintenance.state.ok", "OK", "In Ordnung")
t("entity.sensor.maintenance.state.due_soon", "Due soon", "Bald fällig")
t("entity.sensor.maintenance.state.overdue", "Overdue", "Überfällig")

for key, en, de in (
    ("printing", "Print running", "Druck läuft"),
    ("online", "Connection", "Verbindung"),
    ("door", "Door", "Tür"),
    ("plate_clear_needed", "Clear the plate", "Platte räumen"),
    ("hms_errors", "HMS messages", "HMS-Meldungen"),
    ("timelapse", "Timelapse", "Zeitraffer"),
    ("ams_active", "Active", "Aktiv"),
    ("ams_drying", "Drying", "Trocknet"),
    ("cloud_connected", "Bambu account", "Bambu-Konto"),
):
    t(f"entity.binary_sensor.{key}.name", en, de)

for key, en, de in (
    ("pause", "Pause print", "Druck pausieren"),
    ("resume", "Resume print", "Druck fortsetzen"),
    ("stop", "Stop print", "Druck stoppen"),
    ("plate_cleared", "Plate cleared", "Platte frei"),
    ("clear_hms", "Clear HMS messages", "HMS-Meldungen löschen"),
    ("refresh", "Refresh status", "Status neu lesen"),
    ("stop_drying", "Stop drying", "Trocknen stoppen"),
):
    t(f"entity.button.{key}.name", en, de)

t("entity.light.chamber_light.name", "Chamber light", "Kammerlicht")
for key, en, de in (
    ("part_fan", "Part cooling fan", "Bauteillüfter"),
    ("aux_fan", "Auxiliary fan", "Hilfslüfter"),
    ("chamber_fan", "Chamber fan", "Kammerlüfter"),
    ("second_aux_fan", "Second auxiliary fan", "Zweiter Hilfslüfter"),
):
    t(f"entity.fan.{key}.name", en, de)
for key, en, de in (
    ("nozzle_target_temperature", "Nozzle target temperature", "Düse Zieltemperatur"),
    ("left_nozzle_target_temperature", "Left nozzle target temperature", "Linke Düse Zieltemperatur"),
    ("right_nozzle_target_temperature", "Right nozzle target temperature", "Rechte Düse Zieltemperatur"),
    ("bed_target_temperature", "Bed target temperature", "Bett Zieltemperatur"),
    ("chamber_target_temperature", "Chamber target temperature", "Kammer Zieltemperatur"),
):
    t(f"entity.number.{key}.name", en, de)
t("entity.select.print_speed.name", "Print speed", "Druckgeschwindigkeit")
t("entity.select.print_speed.state.silent", "Silent", "Leise")
t("entity.select.print_speed.state.standard", "Standard", "Standard")
t("entity.select.print_speed.state.sport", "Sport", "Sport")
t("entity.select.print_speed.state.ludicrous", "Ludicrous", "Ludicrous")
t("entity.select.airduct_mode.name", "Airduct mode", "Luftkanalmodus")
t("entity.select.airduct_mode.state.cooling", "Cooling", "Kühlen")
t("entity.select.airduct_mode.state.heating", "Heating", "Heizen")
t("entity.select.airduct_mode.state.laser", "Laser", "Laser")
t("entity.select.active_nozzle.name", "Active nozzle", "Aktive Düse")
t("entity.select.active_nozzle.state.left", "Left", "Links")
t("entity.select.active_nozzle.state.right", "Right", "Rechts")
for key, en, de in (
    ("ai_monitoring", "AI print monitoring", "KI-Drucküberwachung"),
    ("spaghetti_detection", "Spaghetti detection", "Spaghetti-Erkennung"),
    ("first_layer_inspection", "First layer inspection", "Prüfung der ersten Schicht"),
    ("build_plate_detection", "Build plate detection", "Druckplatten-Erkennung"),
    ("pileup_detection", "Purge chute pile-up detection", "Stau im Auswurfschacht erkennen"),
    ("clumping_detection", "Nozzle clumping detection", "Verklumpung an der Düse erkennen"),
    ("air_printing_detection", "Air printing detection", "Luftdruck erkennen"),
    ("step_loss_recovery", "Step loss recovery", "Schrittverlust ausgleichen"),
    ("allow_skip_objects", "Allow skipping objects", "Objekte überspringen erlauben"),
    ("ams_filament_backup", "AMS filament backup", "AMS-Reservespule"),
):
    t(f"entity.switch.{key}.name", en, de)
t("entity.camera.camera.name", "Camera", "Kamera")
t("entity.image.cover.name", "Cover image", "Titelbild")
t("entity.event.print_event.name", "Print", "Druck")
for key, en, de in (
    ("started", "Started", "Gestartet"),
    ("paused", "Paused", "Pausiert"),
    ("resumed", "Resumed", "Fortgesetzt"),
    ("finished", "Finished", "Fertig"),
    ("cancelled", "Cancelled", "Abgebrochen"),
    ("failed", "Failed", "Fehlgeschlagen"),
):
    t(f"entity.event.print_event.state_attributes.event_type.state.{key}", en, de)
t("entity.update.firmware.name", "Firmware", "Firmware")
t("entity.update.bambuddy_update.name", "Bambuddy", "Bambuddy")

# --- errors a person sees after an action -----------------------------------
for key, en, de in (
    (
        "not_allowed",
        'The API key may not do this. It needs "Control Printer".',
        "Der API-Schlüssel darf das nicht. Er braucht „Control Printer“.",
    ),
    ("command_failed", "Bambuddy refused: {reason}", "Bambuddy hat abgelehnt: {reason}"),
    ("not_printing", "No print is running.", "Es läuft kein Druck."),
    ("not_paused", "No print is paused.", "Es ist kein Druck pausiert."),
    ("no_job", "This works only during a print.", "Das geht nur während eines Drucks."),
    ("job_running", "This does not work during a print.", "Das geht nicht während eines Drucks."),
    ("laser_mode", "The printer sets this mode itself.", "Diesen Modus stellt der Drucker selbst ein."),
    ("unknown_device", "This device does not belong to Bambu Buddy.", "Dieses Gerät gehört nicht zu Bambu Buddy."),
    ("not_an_ams", "Choose an AMS unit, not the printer.", "Wähl ein AMS, nicht den Drucker."),
    (
        "not_a_slot",
        "Choose the sensor of an AMS slot or an external spool.",
        "Wähl den Sensor eines AMS-Fachs oder einer externen Spule.",
    ),
    (
        "which_bambuddy",
        "Several Bambuddy servers are set up: name a device of the one you mean.",
        "Es sind mehrere Bambuddy eingerichtet: nenn ein Gerät von dem, das du meinst.",
    ),
    (
        "unknown_task",
        "The printer has no maintenance task with this number.",
        "Der Drucker hat keine Wartungsaufgabe mit dieser Nummer.",
    ),
    ("what_to_print", "Name a library file or an archive.", "Nenn eine Datei aus der Bibliothek oder ein Archiv."),
    (
        "which_model",
        "Name a MakerWorld address or a model number.",
        "Nenn eine MakerWorld-Adresse oder eine Modellnummer.",
    ),
):
    t(f"exceptions.{key}.message", en, de)

# --- repairs ----------------------------------------------------------------
t("issues.printer_gone.title", "A printer is gone from Bambuddy", "Ein Drucker fehlt in Bambuddy")
t(
    "issues.printer_gone.description",
    "{count} chosen printer(s) no longer exist in Bambuddy. Under Configure, Choose printers, save the list again to "
    "remove them here as well.",
    "{count} gewählte Drucker gibt es in Bambuddy nicht mehr. Speicher unter Konfigurieren, Drucker wählen die Liste "
    "neu, dann verschwinden sie auch hier.",
)
t("issues.read_only.title", "Bambu Buddy can only read", "Bambu Buddy kann nur lesen")
t(
    "issues.read_only.description",
    'The API key lacks "Control Printer": buttons, light, fans and temperatures are missing. Bambuddy cannot add a '
    "permission to a key. Create a new key and enter it under Reconfigure.",
    "Dem API-Schlüssel fehlt „Control Printer“: Knöpfe, Licht, Lüfter und Temperaturen fehlen. Bambuddy kann einem "
    "Schlüssel kein Recht nachträglich geben. Leg einen neuen Schlüssel an und trag ihn über Neu konfigurieren ein.",
)
t("issues.cloud_expired.title", "The Bambu account has expired", "Das Bambu-Konto ist abgelaufen")
t(
    "issues.cloud_expired.description",
    "MakerWorld no longer works. Sign in to the Bambu account again in Bambuddy ({url}).",
    "MakerWorld geht nicht mehr. Melde dich in Bambuddy ({url}) neu beim Bambu-Konto an.",
)

# --- actions ----------------------------------------------------------------
SERVICES = {
    "load_filament": (
        "Load filament",
        "Filament laden",
        "Loads the filament of a slot or spool holder.",
        "Lädt das Filament eines Fachs oder einer externen Spule.",
        {
            "entity_id": (
                "Slot",
                "Fach",
                "The sensor of the slot or spool holder.",
                "Der Sensor des Fachs oder der Spule.",
            )
        },
    ),
    "unload_filament": (
        "Unload filament",
        "Filament entladen",
        "Pulls the loaded filament back.",
        "Zieht das geladene Filament zurück.",
        {"device_id": ("Printer", "Drucker", "", "")},
    ),
    "refresh_rfid": (
        "Read the spool's chip again",
        "Chip der Spule neu lesen",
        "Reads the chip of the spool in an AMS slot again.",
        "Liest den Chip der Spule in einem AMS-Fach neu.",
        {"entity_id": ("Slot", "Fach", "", "")},
    ),
    "start_drying": (
        "Start drying",
        "Trocknen starten",
        "Dries the filament in an AMS 2 Pro or AMS HT.",
        "Trocknet das Filament in einem AMS 2 Pro oder AMS HT.",
        {
            "device_id": ("AMS unit", "AMS", "", ""),
            "temperature": ("Temperature", "Temperatur", "", ""),
            "duration": ("Duration", "Dauer", "", ""),
            "filament": (
                "Filament",
                "Filament",
                "The material, such as PLA. Optional.",
                "Die Sorte, zum Beispiel PLA. Kann leer bleiben.",
            ),
            "rotate_tray": ("Rotate the spools", "Spulen drehen", "", ""),
        },
    ),
    "stop_drying": (
        "Stop drying",
        "Trocknen stoppen",
        "Ends the drying of an AMS unit.",
        "Beendet das Trocknen eines AMS.",
        {"device_id": ("AMS unit", "AMS", "", "")},
    ),
    "get_print_objects": (
        "Get the job's objects",
        "Objekte des Auftrags holen",
        "Lists the objects of the running job with their numbers.",
        "Listet die Objekte des laufenden Auftrags mit ihren Nummern.",
        {"device_id": ("Printer", "Drucker", "", "")},
    ),
    "skip_objects": (
        "Skip objects",
        "Objekte überspringen",
        "Stops printing the named objects of the running job.",
        "Druckt die genannten Objekte des laufenden Auftrags nicht weiter.",
        {
            "device_id": ("Printer", "Drucker", "", ""),
            "objects": (
                "Objects",
                "Objekte",
                'The numbers from "Get the job\'s objects".',
                "Die Nummern aus „Objekte des Auftrags holen“.",
            ),
        },
    ),
    "move_axis": (
        "Move an axis",
        "Achse bewegen",
        "Moves the toolhead or the bed.",
        "Bewegt den Druckkopf oder das Bett.",
        {
            "device_id": ("Printer", "Drucker", "", ""),
            "axis": ("Axis", "Achse", "", ""),
            "distance": ("Distance", "Strecke", "", ""),
        },
    ),
    "home_axes": (
        "Home the axes",
        "Achsen referenzieren",
        "Moves the axes to their home position.",
        "Fährt die Achsen in ihre Grundstellung.",
        {"device_id": ("Printer", "Drucker", "", ""), "axes": ("Axes", "Achsen", "", "")},
    ),
    "extrude": (
        "Extrude or retract",
        "Fördern oder zurückziehen",
        "Feeds filament through the hot nozzle. Negative retracts.",
        "Fördert Filament durch die heiße Düse. Negativ zieht zurück.",
        {"device_id": ("Printer", "Drucker", "", ""), "distance": ("Distance", "Strecke", "", "")},
    ),
    "mark_maintenance_done": (
        "Mark maintenance done",
        "Wartung als erledigt melden",
        "Tells Bambuddy that a maintenance task was done.",
        "Meldet Bambuddy, dass eine Wartungsaufgabe erledigt ist.",
        {
            "device_id": ("Printer", "Drucker", "", ""),
            "task_id": (
                "Task",
                "Aufgabe",
                'The number from the attribute "tasks" of the maintenance sensor.',
                "Die Nummer aus dem Attribut „tasks“ des Wartungssensors.",
            ),
            "notes": ("Notes", "Notiz", "", ""),
        },
    ),
    "queue_add": (
        "Add to the queue",
        "In die Warteschlange einreihen",
        "Queues a file of Bambuddy's library or an archived print for a printer.",
        "Reiht eine Datei aus Bambuddys Bibliothek oder einen archivierten Druck für einen Drucker ein.",
        {
            "device_id": ("Printer", "Drucker", "", ""),
            "library_file_id": ("Library file", "Datei der Bibliothek", "", ""),
            "archive_id": ("Archive", "Archiv", "", ""),
            "plate_id": ("Plate", "Platte", "", ""),
            "ams_mapping": (
                "Slots",
                "Fächer",
                "Which slot feeds which filament of the file, as a list of tray numbers.",
                "Welches Fach welches Filament der Datei liefert, als Liste von Fachnummern.",
            ),
            "manual_start": ("Wait for a manual start", "Auf Start von Hand warten", "", ""),
            "timelapse": ("Timelapse", "Zeitraffer", "", ""),
        },
    ),
    "queue_start": (
        "Start a queued job",
        "Auftrag der Warteschlange starten",
        "Starts a job that waits in the queue.",
        "Startet einen Auftrag, der in der Warteschlange wartet.",
        {
            "item_id": (
                "Job",
                "Auftrag",
                'The number from the attribute "items" of the queue sensor.',
                "Die Nummer aus dem Attribut „items“ des Warteschlangen-Sensors.",
            ),
            "device_id": (
                "Bambuddy",
                "Bambuddy",
                "Only with several Bambuddy servers.",
                "Nur bei mehreren Bambuddy nötig.",
            ),
        },
    ),
    "queue_cancel": (
        "Cancel a queued job",
        "Auftrag der Warteschlange abbrechen",
        "Removes a waiting job from the queue.",
        "Nimmt einen wartenden Auftrag aus der Warteschlange.",
        {"item_id": ("Job", "Auftrag", "", ""), "device_id": ("Bambuddy", "Bambuddy", "", "")},
    ),
    "makerworld_import": (
        "Import from MakerWorld",
        "Aus MakerWorld importieren",
        "Puts a MakerWorld model into Bambuddy's library. Needs the Bambu account.",
        "Holt ein MakerWorld-Modell in Bambuddys Bibliothek. Braucht das Bambu-Konto.",
        {
            "url": ("Address", "Adresse", "The model's page on MakerWorld.", "Die Seite des Modells bei MakerWorld."),
            "model_id": ("Model number", "Modellnummer", "Instead of the address.", "Statt der Adresse."),
            "profile_id": ("Print profile", "Druckprofil", "", ""),
            "device_id": ("Bambuddy", "Bambuddy", "", ""),
        },
    ),
}
for name, (en, de, en_text, de_text, fields) in SERVICES.items():
    t(f"services.{name}.name", en, de)
    t(f"services.{name}.description", en_text, de_text)
    for field, (fen, fde, fen_text, fde_text) in fields.items():
        t(f"services.{name}.fields.{field}.name", fen, fde)
        # Home Assistant wants a description for every field.
        t(f"services.{name}.fields.{field}.description", fen_text or fen, fde_text or fde)


def build(index: int) -> dict:
    out: dict = {}
    for path, texts in T.items():
        node = out
        *parents, leaf = path.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = texts[index]
    return out


def main() -> None:
    (TARGET / "translations").mkdir(exist_ok=True)
    english = json.dumps(build(0), ensure_ascii=False, indent=2) + "\n"
    (TARGET / "strings.json").write_text(english, encoding="utf-8")
    (TARGET / "translations" / "en.json").write_text(english, encoding="utf-8")
    (TARGET / "translations" / "de.json").write_text(
        json.dumps(build(1), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(len(T), "texts")


if __name__ == "__main__":
    main()
