/* Bambu card: one card for a printer of the Bambu integration.
   Choose the printer in the editor, tick what to show: the printer itself, each of its AMS units, the external
   spools. So the same card shows a whole printer, a printer with some of its units, or one AMS unit alone.

   The card finds its entities through the device and the entity's translation key, never through entity ids:
   renaming an entity breaks nothing. No build step, no dependency. */

const TEXT = {
  en: {
    card_name: 'Bambu',
    card_description: 'A printer of the Bambu integration with its AMS units',
    no_printer: 'Choose a printer in the card editor.',
    printer_missing: 'This printer is no longer set up in the Bambu integration.',
    layer: 'Layer', left: 'left', ends: 'Ends', nozzle: 'Nozzle', nozzle_left: 'Left', nozzle_right: 'Right',
    bed: 'Bed', chamber: 'Chamber', pause: 'Pause', resume: 'Resume', stop: 'Stop', light: 'Light',
    plate_cleared: 'Plate cleared', clear_plate: 'Take the print off the plate, then tap "Plate cleared".',
    stop_title: 'Stop the print?', stop_text: 'The print cannot be continued afterwards.', cancel: 'Cancel',
    next_plate: 'Print next plate', plate_n: 'Print plate {n}', next_title: 'Print the next plate?',
    plate_n_title: 'Print plate {n}?', next_text: 'The plate must be empty. The print starts at once.', print: 'Print',
    dry: 'Dry', dry_title: 'Dry', dry_filament: 'Filament', dry_temperature: 'Temperature', dry_duration: 'Duration',
    dry_rotate: 'Rotate the spool', dry_start: 'Start drying', dry_stop: 'Stop drying', dry_close: 'Close',
    dry_running: 'Drying at', dry_running_plain: 'Drying', dry_left: 'left',
    dry_screen_only: 'This printer starts drying only from its own screen; it does not take the command from afar. A drying that is running shows up here with its temperature and the time left.',
    dry_not_while_printing: 'This printer does not dry while it prints.',
    empty: 'Empty', drying: 'Drying', external: 'External', external_left: 'Ext. left', external_right: 'Ext. right',
    camera: 'Camera', cover: 'Cover', messages: 'messages', message: 'message', min: 'min', h: 'h',
    editor_printer: 'Printer', editor_show: 'Show', editor_show_printer: 'Printer',
    editor_picture: 'Picture', editor_job: 'Job and progress',
    editor_camera: 'Camera', editor_controls: 'Controls', editor_temperatures: 'Temperatures',
    editor_external: 'External spools', editor_ams: 'AMS units', editor_no_ams: 'This printer has no AMS unit.',
    editor_theme: 'Appearance', theme_dark: 'Dark, as the app', theme_auto: 'As the dashboard',
  },
  de: {
    card_name: 'Bambu',
    card_description: 'Ein Drucker der Bambu-Integration mit seinen AMS',
    no_printer: 'Wähl im Editor der Karte einen Drucker.',
    printer_missing: 'Dieser Drucker ist in der Bambu-Integration nicht mehr eingerichtet.',
    layer: 'Schicht', left: 'übrig', ends: 'Fertig um', nozzle: 'Düse', nozzle_left: 'Links', nozzle_right: 'Rechts',
    bed: 'Bett', chamber: 'Kammer', pause: 'Pause', resume: 'Weiter', stop: 'Stopp', light: 'Licht',
    plate_cleared: 'Platte frei', clear_plate: 'Nimm den Druck von der Platte und tipp dann auf „Platte frei“.',
    stop_title: 'Druck stoppen?', stop_text: 'Der Druck lässt sich danach nicht fortsetzen.', cancel: 'Abbrechen',
    next_plate: 'Nächste Platte drucken', plate_n: 'Platte {n} drucken', next_title: 'Nächste Platte drucken?',
    plate_n_title: 'Platte {n} drucken?', next_text: 'Das Bett muss leer sein. Der Druck startet sofort.', print: 'Drucken',
    dry: 'Trocknen', dry_title: 'trocknen', dry_filament: 'Filament', dry_temperature: 'Temperatur', dry_duration: 'Dauer',
    dry_rotate: 'Spule beim Trocknen drehen', dry_start: 'Trocknung starten', dry_stop: 'Trocknung beenden',
    dry_close: 'Schließen', dry_running: 'Trocknet bei', dry_running_plain: 'Trocknet', dry_left: 'noch',
    dry_screen_only: 'Dieser Drucker startet die Trocknung nur an seinem eigenen Bildschirm, aus der Ferne nimmt er den Befehl nicht an. Eine laufende Trocknung erscheint hier mit Temperatur und Restzeit.',
    dry_not_while_printing: 'Während eines Drucks trocknet dieser Drucker nicht.',
    empty: 'Leer', drying: 'Trocknet', external: 'Extern', external_left: 'Ext. links', external_right: 'Ext. rechts',
    camera: 'Kamera', cover: 'Titelbild', messages: 'Meldungen', message: 'Meldung', min: 'min', h: 'h',
    editor_printer: 'Drucker', editor_show: 'Anzeigen', editor_show_printer: 'Drucker',
    editor_picture: 'Bild', editor_job: 'Auftrag und Fortschritt',
    editor_camera: 'Kamera', editor_controls: 'Steuerung', editor_temperatures: 'Temperaturen',
    editor_external: 'Externe Spulen', editor_ams: 'AMS', editor_no_ams: 'Dieser Drucker hat kein AMS.',
    editor_theme: 'Aussehen', theme_dark: 'Dunkel wie die App', theme_auto: 'Wie das Dashboard',
  },
};

const PLATFORM = 'bambu_buddy';
// print status -> colour class
const TONE = {
  printing: 'green', finished: 'green', preparing: 'orange', paused: 'orange', failed: 'red',
  cancelled: 'amber', idle: 'idle', offline: 'off', unknown: 'off',
};
const ENDED = ['finished', 'cancelled', 'failed'];

const ICON = {
  pause: 'M14 19h4V5h-4M6 19h4V5H6v14Z',
  play: 'M8 5.14v14l11-7-11-7Z',
  stop: 'M18 18H6V6h12v12Z',
  light: 'M12 2a7 7 0 0 0-4 12.74V17a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-2.26A7 7 0 0 0 12 2ZM9 21a1 1 0 0 0 1 1h4a1 1 0 0 0 1-1v-1H9v1Z',
  check: 'M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17Z',
  camera: 'M4 4h3l2-2h6l2 2h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm8 3a5 5 0 1 0 0 10 5 5 0 0 0 0-10Zm0 2a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z',
  image: 'M19 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2ZM8.5 13.5l2.5 3 3.5-4.5 4.5 6H5l3.5-4.5Z',
  drop: 'M12 2c-5.33 4.55-8 8.48-8 11.8 0 4.98 3.8 8.2 8 8.2s8-3.22 8-8.2C20 10.48 17.33 6.55 12 2Z',
};

const STYLE = `
:host{display:block;
  /* As the dashboard: the theme's card, with panels laid over it as a veil of the text colour. That is how the
     other cards of a Home Assistant dashboard are built, and it works in light and dark themes alike. */
  --b-card:var(--ha-card-background,var(--card-background-color,#1c1c1c));
  --b-field:rgba(var(--rgb-primary-text-color,255,255,255),.06);
  --b-text:var(--primary-text-color,#e1e1e1);--b-dim:var(--secondary-text-color,#9b9b9b);
  --b-line:var(--divider-color,rgba(255,255,255,.12));
  --b-radius:var(--ha-card-border-radius,12px);--b-shadow:var(--ha-card-box-shadow,none);
  --b-border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,transparent));
  --b-green:#00ae42;--b-red:#ed4540;--b-yellow:#ffcc00;--b-orange:#ff8f1f;--b-amber:#b98a4a;
  --b-red-text:#c62828;--b-on-text:#7a5600;--b-on:rgba(255,204,0,.3);
  font-family:var(--ha-font-family-body,var(--paper-font-body1_-_font-family,-apple-system,BlinkMacSystemFont,
    "Segoe UI",Roboto,sans-serif));color:var(--b-text)}
:host([dark]){--b-red-text:#ff9d99;--b-on-text:var(--b-yellow);--b-on:rgba(255,204,0,.18);--b-amber:#c9a26a}
/* As the app Bambu Jegg: its own dark colours, whatever the dashboard's theme. */
:host([theme="app"]){--b-card:#1e1e21;--b-field:#2c2c30;--b-text:#fff;--b-dim:rgba(255,255,255,.55);
  --b-line:rgba(255,255,255,.08);--b-radius:16px;--b-shadow:none;--b-border:0;--b-amber:#c9a26a;
  --b-red-text:#ff9d99;--b-on-text:var(--b-yellow);--b-on:rgba(255,204,0,.18);
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,"Segoe UI",Roboto,sans-serif}
*{box-sizing:border-box}
[hidden]{display:none!important}
.card{background:var(--b-card);border-radius:var(--b-radius);border:var(--b-border);box-shadow:var(--b-shadow);
  overflow:hidden;display:flex;flex-direction:column}
.head{display:flex;align-items:center;gap:10px;padding:14px 16px 12px}
.head h2{margin:0;font-size:18px;font-weight:650;line-height:1.2;min-width:0;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap}
.head .model{color:var(--b-dim);font-size:13px;font-weight:500;flex:none}
.chip{margin-left:auto;flex:none;font-size:13px;font-weight:600;padding:5px 11px;border-radius:999px;
  background:var(--b-field);color:var(--b-dim);display:flex;align-items:center;gap:6px;white-space:nowrap}
.chip::before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.chip.green{color:var(--b-green);background:rgba(0,174,66,.16)}
.chip.orange{color:var(--b-orange);background:rgba(255,143,31,.16)}
.chip.red{color:var(--b-red);background:rgba(237,69,64,.16)}
.chip.amber{color:var(--b-amber);background:rgba(201,162,106,.16)}
.chip.idle{color:var(--b-text);opacity:.8}
.stage{position:relative;aspect-ratio:16/9;overflow:hidden;cursor:pointer;
  background:radial-gradient(circle at center,#0d9e45 0,#053319 78%)}
.stage.off{background:radial-gradient(circle at center,#3a3a40 0,#1a1a1d 78%)}
.stage img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}
.stage img.camera{object-fit:cover;background:#000}
.stage .swap{position:absolute;right:10px;bottom:10px;width:40px;height:40px;border-radius:50%;border:0;
  background:rgba(0,0,0,.55);color:#fff;display:flex;align-items:center;justify-content:center;cursor:pointer;
  -webkit-tap-highlight-color:transparent}
.stage .swap svg{width:20px;height:20px;fill:currentColor}
.body{padding:14px 16px 16px;display:flex;flex-direction:column;gap:14px}
.job .name{font-size:15px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.job .line{display:flex;justify-content:space-between;gap:10px;font-size:13px;color:var(--b-dim);margin-top:6px;
  font-variant-numeric:tabular-nums}
.job .line b{color:var(--b-text);font-weight:600}
.bar{height:8px;border-radius:999px;background:var(--b-field);overflow:hidden;margin-top:9px}
.bar i{display:block;height:100%;border-radius:999px;
  background:linear-gradient(90deg,var(--b-green),#9ed61a 60%,var(--b-yellow));transition:width .6s ease}
.note{background:var(--b-field);border-radius:12px;padding:10px 12px;font-size:13.5px;line-height:1.4;
  color:var(--b-dim)}
.note.red{background:rgba(237,69,64,.14);color:var(--b-red-text)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(74px,1fr));gap:8px}
.tile{background:var(--b-field);border-radius:12px;padding:9px 10px;min-width:0}
.tile small{display:block;font-size:11.5px;color:var(--b-dim);font-weight:500;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.tile{white-space:nowrap}
.tile b{font-size:17px;font-weight:650;font-variant-numeric:tabular-nums}
.tile span{font-size:11.5px;color:var(--b-dim);font-variant-numeric:tabular-nums}
.buttons{display:grid;grid-template-columns:repeat(auto-fit,minmax(88px,1fr));gap:8px}
button.act{min-height:48px;border-radius:12px;border:0;background:var(--b-field);color:var(--b-text);font:inherit;
  font-size:14px;font-weight:600;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:7px;
  padding:0 10px;-webkit-tap-highlight-color:transparent;transition:transform .12s ease,opacity .2s ease}
button.act:active{transform:scale(.97)}
button.act[disabled]{opacity:.35;cursor:default;transform:none}
button.act svg{width:20px;height:20px;fill:currentColor;flex:none}
button.act.on{background:var(--b-on);color:var(--b-on-text)}
button.act.stop:not([disabled]){color:var(--b-red-text)}
button.act.go{background:var(--b-green);color:#fff}
.units{display:flex;flex-direction:column;gap:8px}
.unit{background:var(--b-field);border-radius:12px;padding:10px 12px}
.unit header{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--b-dim);margin-bottom:9px}
.unit header b{color:var(--b-text);font-weight:650;font-size:13px}
.unit header .right{margin-left:auto;display:flex;align-items:center;gap:10px;font-variant-numeric:tabular-nums}
.unit header .dry{color:#6cb6ff;display:flex;align-items:center;gap:3px}
.unit header .dry svg{width:12px;height:12px;fill:currentColor}
.unit button.drybtn{border:0;border-radius:999px;background:var(--b-card);color:var(--b-text);font:inherit;font-size:12px;
  font-weight:600;padding:5px 10px;min-height:28px;cursor:pointer;display:flex;align-items:center;gap:4px;
  -webkit-tap-highlight-color:transparent;white-space:nowrap}
.unit button.drybtn svg{width:12px;height:12px;fill:currentColor}
.unit button.drybtn.on{color:#6cb6ff}
.unit button.drybtn.wide{width:100%;justify-content:center;margin-top:8px}
.slots{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.slots.one{grid-template-columns:1fr}
.slot{display:flex;flex-direction:column;align-items:center;gap:4px;min-width:0;padding:6px 2px;border-radius:10px;
  border:1.5px solid transparent}
.slot.active{border-color:var(--b-green);background:rgba(0,174,66,.12)}
.spool{width:34px;height:34px;border-radius:50%;border:2px solid rgba(128,128,128,.45);position:relative;
  background:var(--c,transparent)}
.spool::after{content:"";position:absolute;inset:11px;border-radius:50%;
  background:linear-gradient(var(--b-field),var(--b-field)),var(--b-card);
  border:1.5px solid rgba(128,128,128,.45)}
.slot.empty .spool{border-style:dashed}
.slot .kind{font-size:12px;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.slot .rest{font-size:10.5px;color:var(--b-dim);min-height:13px;font-variant-numeric:tabular-nums}
.row{display:flex;flex-wrap:wrap;gap:8px}
.row .unit{flex:1 1 96px}
.row .unit header{flex-direction:column;align-items:flex-start;gap:2px;margin-bottom:6px}
.row .unit header b{white-space:nowrap}
.row .unit header .right{margin-left:0;gap:8px;min-height:15px}
.empty-card{padding:20px 16px;color:var(--b-dim);font-size:14px}
.ask{position:fixed;inset:0;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;
  z-index:10;padding:16px}
.ask div{background:var(--b-card);color:var(--b-text);border-radius:var(--b-radius);padding:20px;max-width:360px;
  width:100%;box-shadow:0 12px 40px rgba(0,0,0,.45)}
.ask h3{margin:0 0 6px;font-size:18px}
.ask p{margin:0 0 18px;color:var(--b-dim);font-size:14px;line-height:1.4}
.ask nav{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.ask button{min-height:48px;border-radius:12px;border:0;background:var(--b-field);color:var(--b-text);font:inherit;font-size:15px;
  font-weight:600;cursor:pointer}
.ask button.yes{background:var(--b-red);color:#fff}
.ask .dryer{max-width:400px}
.ask .dryer h3{margin-bottom:14px}
.ask .dryer section{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px}
.ask .dryer section button{min-height:36px;padding:0 12px;font-size:13.5px;border-radius:10px}
.ask .dryer section button.sel{background:var(--b-green);color:#fff}
.ask .dryer label{display:block;font-size:14px;color:var(--b-dim);margin-bottom:14px}
.ask .dryer label output{float:right;color:var(--b-text);font-weight:650;font-variant-numeric:tabular-nums}
.ask .dryer input[type=range]{display:block;width:100%;margin:10px 0 0;accent-color:var(--b-green);height:28px}
.ask .dryer label.tog{display:flex;align-items:center;justify-content:space-between;gap:12px;cursor:pointer}
.ask .dryer label.tog input{width:22px;height:22px;accent-color:var(--b-green);flex:none}
.ask .dryer p.err{color:var(--b-red-text);margin-bottom:14px}
.ask .dryer p.now{color:#6cb6ff;font-size:15px}
.ask .dryer nav.one{grid-template-columns:1fr}
.ask button.go{background:var(--b-green);color:#fff}
.ask button[disabled]{opacity:.4;cursor:default}
@media (prefers-reduced-motion:reduce){.bar i,button.act{transition:none}}
`;

function words(hass) {
  const language = ((hass && hass.locale && hass.locale.language) || (hass && hass.language) || 'en').slice(0, 2);
  return TEXT[language] || TEXT.en;
}

function esc(value) {
  return String(value === null || value === undefined ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/* What a filament wants: degrees and hours. The same table as the iOS app and the display. */
const DRY_PRESETS = [
  ['PLA', 45, 8], ['PETG', 65, 8], ['ABS', 80, 8], ['ASA', 80, 8], ['TPU', 65, 8], ['PA', 80, 12], ['PC', 80, 8],
  ['PLA-CF', 55, 8], ['PETG-CF', 65, 8], ['PA-CF', 80, 12], ['PVA', 55, 12],
];

function svg(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[name]}"/></svg>`;
}

/* Everything the integration put under a device: "domain.translation_key" -> entity id. */
function entitiesOf(hass, deviceId) {
  const found = {};
  for (const [entityId, entry] of Object.entries(hass.entities || {})) {
    if (entry.platform !== PLATFORM || entry.device_id !== deviceId || !entry.translation_key) continue;
    found[`${entityId.split('.')[0]}.${entry.translation_key}`] = entityId;
  }
  return found;
}

/* Printers: devices that carry a print status. */
function printers(hass) {
  const ids = new Set();
  for (const entry of Object.values(hass.entities || {})) {
    if (entry.platform === PLATFORM && entry.translation_key === 'print_status' && entry.device_id) {
      ids.add(entry.device_id);
    }
  }
  return [...ids].map((id) => (hass.devices || {})[id]).filter(Boolean)
    .sort((a, b) => deviceName(a).localeCompare(deviceName(b)));
}

/* AMS units: devices of ours that hang below the printer. */
function amsUnits(hass, printerId) {
  const ids = new Set();
  for (const entry of Object.values(hass.entities || {})) {
    if (entry.platform === PLATFORM && entry.translation_key === 'tray_1' && entry.device_id) ids.add(entry.device_id);
  }
  return [...ids].map((id) => (hass.devices || {})[id])
    .filter((device) => device && device.via_device_id === printerId)
    .sort((a, b) => deviceName(a).localeCompare(deviceName(b)));
}

function deviceName(device) {
  return device.name_by_user || device.name || '';
}

function number(stateObj) {
  if (!stateObj) return null;
  const value = Number(stateObj.state);
  return Number.isFinite(value) ? value : null;
}

function duration(minutes, t) {
  if (minutes === null) return '';
  if (minutes < 60) return `${Math.round(minutes)} ${t.min}`;
  const rest = Math.round(minutes % 60);
  const hours = Math.floor(minutes / 60);
  return rest ? `${hours} ${t.h} ${rest} ${t.min}` : `${hours} ${t.h}`;
}

function clock(hass, iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const language = (hass.locale && hass.locale.language) || hass.language || 'en';
  const time = date.toLocaleTimeString(language, { hour: '2-digit', minute: '2-digit' });
  if (date.toDateString() === new Date().toDateString()) return time;
  return `${date.toLocaleDateString(language, { weekday: 'short' })} ${time}`;
}

class BambuCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._view = 'cover';
    this._asking = false;
    this._dry = null;
    this._drySignature = '';
    this._signature = '';
  }

  static getConfigElement() {
    return document.createElement('bambu-buddy-card-editor');
  }

  static getStubConfig(hass) {
    const first = printers(hass)[0];
    return { printer: first ? first.id : '' };
  }

  setConfig(config) {
    this._config = {
      show_printer: true, picture: true, job: true, camera: true, controls: true, temperatures: true, external_spools: true,
      ...config,
    };
    // 'dark' was the first name of the app look.
    this.setAttribute('theme', ['app', 'dark'].includes(this._config.theme) ? 'app' : 'dashboard');
    this._signature = '';
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    // Light or dark: the dashboard's theme decides which text colours carry on the panels.
    this.toggleAttribute('dark', !hass.themes || hass.themes.darkMode !== false);
    if (this._config) this._render();
  }

  getCardSize() {
    return this._config && this._config.show_printer ? 8 : 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _state(map, key) {
    const entityId = map[key];
    return entityId ? this._hass.states[entityId] : undefined;
  }

  _label(stateObj) {
    if (!stateObj) return '';
    try {
      if (this._hass.formatEntityState) return this._hass.formatEntityState(stateObj);
    } catch (err) { /* an older frontend: fall through */ }
    return stateObj.state;
  }

  _render() {
    const hass = this._hass;
    const config = this._config;
    const t = words(hass);
    const root = this.shadowRoot;
    if (!config.printer) {
      root.innerHTML = `<style>${STYLE}</style><div class="card"><div class="empty-card">${esc(t.no_printer)}</div></div>`;
      return;
    }
    const device = (hass.devices || {})[config.printer];
    const map = entitiesOf(hass, config.printer);
    if (!device || !map['sensor.print_status']) {
      root.innerHTML = `<style>${STYLE}</style><div class="card"><div class="empty-card">${esc(t.printer_missing)}</div></div>`;
      return;
    }
    const units = amsUnits(hass, config.printer).filter((unit) => !config.ams || config.ams.includes(unit.id));

    // Redraw only when something shown has changed: a camera picture keeps loading, a tap is not lost.
    const watched = [...Object.values(map), ...units.flatMap((unit) => Object.values(entitiesOf(hass, unit.id)))];
    const signature = JSON.stringify([
      config, this._view, this._asking, this._dry && [this._dry.unit, this._dry.filament, this._dry.busy, this._dry.error],
      t === TEXT.de,
      watched.map((id) => {
        const s = hass.states[id];
        return s ? [s.state, s.attributes.color, s.attributes.remaining, s.attributes.entity_picture,
          s.attributes.remote_start, s.attributes.max_temperature, s.attributes.plate] : null;
      }),
    ]);
    if (signature === this._signature) return;
    this._signature = signature;

    const status = this._state(map, 'sensor.print_status');
    const value = status ? status.state : 'unknown';
    const online = value !== 'offline' && value !== 'unavailable';
    const filament = this._filament(t, map, units, online);
    const inner = config.show_printer
      ? this._printer(t, device, map, value, online).replace('<!--filament-->', filament)
      : (filament ? `<div class="body">${filament}</div>` : `<div class="empty-card">${esc(t.editor_no_ams)}</div>`);
    // The printer's values change all the time. The open drying dialog is carried over a redraw untouched as long
    // as nothing it shows has changed, or a slider would be torn from under the finger.
    const drySignature = this._drySig(value);
    const kept = this._dry && drySignature === this._drySignature ? root.querySelector('.ask.drying') : null;
    if (kept) kept.remove();
    this._drySignature = drySignature;
    root.innerHTML = `<style>${STYLE}</style><div class="card">${inner}</div>${this._asking ? this._question(t, map) : ''}${
      this._dry && !kept ? this._dryer(t, value) : ''}`;
    this._wire(map);
    if (kept) root.appendChild(kept);
  }

  _printer(t, device, map, value, online) {
    const config = this._config;
    const status = this._state(map, 'sensor.print_status');
    const active = (this._state(map, 'binary_sensor.printing') || {}).state === 'on';
    const light = this._state(map, 'light.chamber_light');
    const tone = TONE[value] || 'off';

    // --- the picture: cover, or the camera on a tap
    const cover = this._state(map, 'image.cover');
    const camera = config.camera ? this._state(map, 'camera.camera') : undefined;
    // The cover belongs to the running job: once it has ended, the stage shows the camera, or stays empty.
    const coverUrl = active && cover && cover.attributes.entity_picture && !['unknown', 'unavailable'].includes(cover.state)
      ? cover.attributes.entity_picture : '';
    const cameraUrl = camera && camera.attributes.entity_picture
      ? camera.attributes.entity_picture.replace('/api/camera_proxy/', '/api/camera_proxy_stream/') : '';
    const view = this._view === 'camera' && cameraUrl ? 'camera' : (coverUrl ? 'cover' : (cameraUrl ? 'camera' : ''));
    const picture = view === 'camera'
      ? `<img class="camera" src="${esc(cameraUrl)}" alt="${esc(t.camera)}">`
      : (view === 'cover' ? `<img src="${esc(coverUrl)}" alt="${esc(t.cover)}" onerror="this.remove()">` : '');
    const swap = coverUrl && cameraUrl
      ? `<button class="swap" data-do="swap" aria-label="${esc(view === 'camera' ? t.cover : t.camera)}">${
        svg(view === 'camera' ? 'image' : 'camera')}</button>` : '';

    // --- the job
    const job = this._state(map, 'sensor.job_name');
    const progress = number(this._state(map, 'sensor.progress'));
    const layer = number(this._state(map, 'sensor.current_layer'));
    const layers = number(this._state(map, 'sensor.total_layers'));
    const remaining = number(this._state(map, 'sensor.remaining_time'));
    const end = this._state(map, 'sensor.end_time');
    const stage = this._state(map, 'sensor.stage');
    const hasJob = job && !['unknown', 'unavailable', ''].includes(job.state);
    const lines = [];
    if (hasJob) lines.push(`<div class="name">${esc(job.state)}</div>`);
    if (active) {
      const stageText = stage && !['unknown', 'unavailable'].includes(stage.state) ? stage.state : '';
      lines.push(`<div class="bar"><i style="width:${Math.max(0, Math.min(100, progress || 0))}%"></i></div>`);
      lines.push(`<div class="line"><span><b>${Math.round(progress || 0)} %</b>${
        layers ? ` · ${esc(t.layer)} ${layer || 0}/${layers}` : ''}</span><span>${
        remaining !== null ? `${esc(duration(remaining, t))} ${esc(t.left)}` : esc(stageText)}</span></div>`);
      if (end && !['unknown', 'unavailable'].includes(end.state)) {
        lines.push(`<div class="line"><span>${esc(stageText)}</span><span>${esc(t.ends)} <b>${
          esc(clock(this._hass, end.state))}</b></span></div>`);
      }
    } else if (ENDED.includes(value) && layers) {
      lines.push(`<div class="line"><span>${esc(t.layer)} ${layer || 0}/${layers}</span><span></span></div>`);
    }

    // --- what a person should know
    const notes = [];
    const hms = this._state(map, 'binary_sensor.hms_errors');
    if (hms && hms.state === 'on') {
      const errors = hms.attributes.errors || [];
      const first = errors[0] && (errors[0].description || errors[0].code);
      notes.push(`<div class="note red">${esc(first || `${errors.length} ${errors.length === 1 ? t.message : t.messages}`)}${
        errors.length > 1 ? ` (+${errors.length - 1})` : ''}</div>`);
    }
    const plate = (this._state(map, 'binary_sensor.plate_clear_needed') || {}).state === 'on';
    const waiting = ENDED.includes(value);
    if (waiting && plate) notes.push(`<div class="note">${esc(t.clear_plate)}</div>`);

    // --- temperatures
    const tiles = [];
    if (config.temperatures && online) {
      const tile = (label, key, targetKey) => {
        const now = number(this._state(map, `sensor.${key}`));
        if (now === null) return;
        const target = number(this._state(map, `number.${targetKey}`));
        tiles.push(`<div class="tile"><small>${esc(label)}</small><b>${Math.round(now)}°</b>${
          target ? ` <span>/ ${Math.round(target)}°</span>` : ''}</div>`);
      };
      tile(t.nozzle, 'nozzle_temperature', 'nozzle_target_temperature');
      tile(t.nozzle_left, 'left_nozzle_temperature', 'left_nozzle_target_temperature');
      tile(t.nozzle_right, 'right_nozzle_temperature', 'right_nozzle_target_temperature');
      tile(t.bed, 'bed_temperature', 'bed_target_temperature');
      tile(t.chamber, 'chamber_temperature', 'chamber_target_temperature');
    }

    // --- buttons
    const buttons = [];
    if (config.controls) {
      // A further plate of a job with several plates waits in Bambuddy's queue for a start by hand.
      const next = this._state(map, 'button.next_plate');
      if (!active && next && next.state !== 'unavailable') {
        const plate = next.attributes.plate;
        buttons.push(`<button class="act go" data-do="ask-next">${svg('play')}${
          esc(plate ? t.plate_n.replace('{n}', plate) : t.next_plate)}</button>`);
      }
      if (waiting && map['button.plate_cleared']) {
        buttons.push(`<button class="act go" data-do="plate">${svg('check')}${esc(t.plate_cleared)}</button>`);
      }
      if (map['button.pause'] && (active || !waiting)) {
        const paused = value === 'paused';
        buttons.push(`<button class="act" data-do="${paused ? 'resume' : 'pause'}"${
          value === 'printing' || paused ? '' : ' disabled'}>${svg(paused ? 'play' : 'pause')}${
          esc(paused ? t.resume : t.pause)}</button>`);
        buttons.push(`<button class="act stop" data-do="ask"${active ? '' : ' disabled'}>${svg('stop')}${
          esc(t.stop)}</button>`);
      }
      if (light) {
        buttons.push(`<button class="act${light.state === 'on' ? ' on' : ''}" data-do="light"${
          light.state === 'unavailable' ? ' disabled' : ''}>${svg('light')}${esc(t.light)}</button>`);
      }
    }

    return `
      <div class="head"><h2>${esc(deviceName(device))}</h2><span class="model">${esc(device.model || '')}</span>
        <span class="chip ${tone}">${esc(this._label(status))}</span></div>
      ${config.picture ? `<div class="stage${online ? '' : ' off'}" data-do="${swap ? 'swap' : ''}">${picture}${swap}</div>` : ''}
      <div class="body">
        ${config.job && lines.length ? `<div class="job">${lines.join('')}</div>` : ''}
        ${notes.join('')}
        ${tiles.length ? `<div class="tiles">${tiles.join('')}</div>` : ''}
        ${buttons.length ? `<div class="buttons">${buttons.join('')}</div>` : ''}
        <!--filament-->
      </div>`;
  }

  _slot(t, stateObj, external) {
    if (!stateObj) return '';
    const a = stateObj.attributes;
    const empty = a.empty === true || stateObj.state === 'empty' || stateObj.state === 'unavailable';
    // A spool the printer sees but cannot name has no material and an unknown state.
    const named = a.material || (stateObj.state === 'unknown' ? '?' : stateObj.state);
    const kind = empty ? t.empty : named;
    // An external holder cannot weigh or count: its "0 %" means nothing.
    const rest = !empty && !external && typeof a.remaining === 'number' ? `${a.remaining} %` : '';
    return `<div class="slot${empty ? ' empty' : ''}${a.tray_id !== undefined && a.tray_id === this._activeTray ? ' active' : ''}"
      title="${esc(empty ? t.empty : stateObj.state)}"><div class="spool" style="${
      !empty && a.color ? `--c:${esc(a.color)}` : ''}"></div><div class="kind">${esc(kind)}</div><div class="rest">${
      esc(rest)}</div></div>`;
  }

  _filament(t, map, units, online) {
    const hass = this._hass;
    const active = this._state(map, 'sensor.active_filament');
    this._activeTray = active && typeof active.attributes.tray_id === 'number' ? active.attributes.tray_id : null;
    const big = [];
    const small = [];
    for (const unit of units) {
      const own = entitiesOf(hass, unit.id);
      const slots = ['tray_1', 'tray_2', 'tray_3', 'tray_4'].map((key) => hass.states[own[`sensor.${key}`]])
        .filter(Boolean);
      if (!slots.length) continue;
      const humidity = number(hass.states[own['sensor.ams_humidity']]);
      const temperature = number(hass.states[own['sensor.ams_temperature']]);
      const drying = (hass.states[own['binary_sensor.ams_drying']] || {}).state === 'on';
      const dryLeft = number(hass.states[own['sensor.drying_remaining_time']]);
      // The unit's own name without the printer's in front: "AMS A", "AMS HT B".
      const printer = (hass.devices || {})[this._config.printer];
      const full = deviceName(unit);
      const name = printer && full.startsWith(`${deviceName(printer)} `) ? full.slice(deviceName(printer).length + 1) : full;
      // Every unit that can dry gets the button: it opens the settings, or the running drying with its stop.
      const canDry = Boolean(own['binary_sensor.ams_drying']) && online;
      const single = slots.length === 1;
      const dryButton = canDry ? `<button class="drybtn${drying ? ' on' : ''}${single ? ' wide' : ''}" data-do="dry" data-unit="${
        esc(unit.id)}" data-name="${esc(name)}">${svg('drop')}${
        esc(drying ? (dryLeft !== null ? duration(dryLeft, t) : t.drying) : t.dry)}</button>` : '';
      const html = `<div class="unit"><header><b>${esc(name)}</b><span class="right">${
        drying && !canDry ? `<span class="dry">${svg('drop')}${esc(dryLeft !== null ? duration(dryLeft, t) : t.drying)}</span>` : ''}${
        humidity !== null ? `<span>${Math.round(humidity)} %</span>` : ''}${
        temperature !== null ? `<span>${Math.round(temperature)}°</span>` : ''}${single ? '' : dryButton}</span></header>
        <div class="slots${single ? ' one' : ''}">${slots.map((slot) => this._slot(t, slot)).join('')}</div>${
        single ? dryButton : ''}</div>`;
      (slots.length === 1 ? small : big).push(html);
    }
    if (this._config.external_spools && online) {
      const one = this._state(map, 'sensor.external_spool');
      const left = this._state(map, 'sensor.left_external_spool');
      const right = this._state(map, 'sensor.right_external_spool');
      const unit = (label, stateObj) => (stateObj
        ? `<div class="unit"><header><b>${esc(label)}</b></header><div class="slots one">${
          this._slot(t, stateObj, true)}</div></div>` : '');
      small.push(unit(t.external, one), unit(t.external_left, left), unit(t.external_right, right));
    }
    const rows = small.filter(Boolean);
    if (!big.length && !rows.length) return '';
    return `<div class="units">${big.join('')}${rows.length ? `<div class="row">${rows.join('')}</div>` : ''}</div>`;
  }

  _question(t, map) {
    if (this._asking === 'next') {
      const plate = ((this._state(map, 'button.next_plate') || {}).attributes || {}).plate;
      return `<div class="ask" data-do="no"><div role="dialog" aria-modal="true"><h3>${
        esc(plate ? t.plate_n_title.replace('{n}', plate) : t.next_title)}</h3><p>${
        esc(t.next_text)}</p><nav><button data-do="no">${esc(t.cancel)}</button><button class="go" data-do="next">${
        esc(t.print)}</button></nav></div></div>`;
    }
    return `<div class="ask" data-do="no"><div role="dialog" aria-modal="true"><h3>${esc(t.stop_title)}</h3><p>${
      esc(t.stop_text)}</p><nav><button data-do="no">${esc(t.cancel)}</button><button class="yes" data-do="stop">${
      esc(t.stop)}</button></nav></div></div>`;
  }

  /* The drying dialog of one AMS unit: what it dries, how hot, how long. As the printer's own screen offers it. */
  _dryOpen(unitId, name) {
    const hass = this._hass;
    const own = entitiesOf(hass, unitId);
    const sensor = hass.states[own['binary_sensor.ams_drying']] || { attributes: {} };
    const max = Number(sensor.attributes.max_temperature) || 65;
    const loaded = ['tray_1', 'tray_2', 'tray_3', 'tray_4'].map((key) => hass.states[own[`sensor.${key}`]])
      .filter((s) => s && s.attributes.empty !== true).map((s) => String(s.attributes.material || s.state).toUpperCase())[0] || '';
    let index = DRY_PRESETS.findIndex((preset) => preset[0] === loaded);
    if (index < 0) index = DRY_PRESETS.findIndex((preset) => loaded.startsWith(preset[0]));
    if (index < 0) index = 0;
    this._dry = {
      unit: unitId, name, max, filament: index, temperature: Math.min(DRY_PRESETS[index][1], max),
      hours: DRY_PRESETS[index][2], rotate: false, busy: false, error: '',
    };
  }

  _drySig(printerState) {
    const d = this._dry;
    if (!d) return '';
    const own = entitiesOf(this._hass, d.unit);
    const of = (key) => { const s = this._hass.states[own[key]]; return s ? [s.state, s.attributes.remote_start] : null; };
    return JSON.stringify([d.unit, d.filament, d.busy, d.error, printerState, of('binary_sensor.ams_drying'),
      of('sensor.drying_remaining_time'), of('sensor.drying_temperature')]);
  }

  _dryer(t, printerState) {
    const hass = this._hass;
    const d = this._dry;
    const own = entitiesOf(hass, d.unit);
    const sensor = hass.states[own['binary_sensor.ams_drying']] || { state: 'off', attributes: {} };
    const title = t === TEXT.de ? `${d.name} ${t.dry_title}` : `${t.dry_title} ${d.name}`;
    const close = `<button data-do="dry-close">${esc(t.dry_close)}</button>`;
    const error = d.error ? `<p class="err">${esc(d.error)}</p>` : '';
    const box = (inner) => `<div class="ask drying" data-do="dry-close"><div class="dryer" role="dialog" aria-modal="true" data-do=""><h3>${
      esc(title)}</h3>${inner}</div></div>`;
    const remote = sensor.attributes.remote_start !== false;
    if (sensor.state === 'on') {
      const left = number(hass.states[own['sensor.drying_remaining_time']]);
      const target = number(hass.states[own['sensor.drying_temperature']]);
      const line = `${target !== null ? `${t.dry_running} ${Math.round(target)} °C` : t.dry_running_plain}${
        left !== null ? `, ${t.dry_left} ${duration(left, t)}` : ''}.`;
      return box(`<p class="now">${esc(line)}</p>${remote ? '' : `<p>${esc(t.dry_screen_only)}</p>`}${error}<nav${
        remote ? '' : ' class="one"'}>${close}${remote ? `<button class="yes" data-do="dry-stop"${d.busy ? ' disabled' : ''}>${
        esc(t.dry_stop)}</button>` : ''}</nav>`);
    }
    if (!remote) return box(`<p>${esc(t.dry_screen_only)}</p><nav class="one">${close}</nav>`);
    const blocked = (printerState === 'printing' || printerState === 'preparing' || printerState === 'paused')
      && sensor.attributes.while_printing === false;
    return box(`<section>${DRY_PRESETS.map((preset, i) => `<button data-do="dry-filament" data-index="${i}"${
      i === d.filament ? ' class="sel"' : ''}>${esc(preset[0])}</button>`).join('')}</section>
      <label>${esc(t.dry_temperature)}<output data-out="temperature">${d.temperature} °C</output>
        <input type="range" min="45" max="${d.max}" step="5" value="${d.temperature}" data-dry="temperature"></label>
      <label>${esc(t.dry_duration)}<output data-out="hours">${d.hours} ${esc(t.h)}</output>
        <input type="range" min="1" max="24" step="1" value="${d.hours}" data-dry="hours"></label>
      <label class="tog">${esc(t.dry_rotate)}<input type="checkbox" data-dry="rotate"${d.rotate ? ' checked' : ''}></label>
      ${blocked ? `<p>${esc(t.dry_not_while_printing)}</p>` : ''}${error}<nav>${close}<button class="go" data-do="dry-start"${
      d.busy || blocked ? ' disabled' : ''}>${esc(t.dry_start)}</button></nav>`);
  }

  _dryCall(domain, service, data) {
    const d = this._dry;
    d.busy = true;
    d.error = '';
    const done = (error) => {
      if (this._dry !== d) return;
      if (error) { d.busy = false; d.error = (error && error.message) || String(error); } else this._dry = null;
      this._signature = '';
      this._render();
    };
    Promise.resolve(this._hass.callService(domain, service, data)).then(() => done(null), done);
  }

  _press(map, key) {
    const entityId = map[`button.${key}`];
    if (entityId) this._hass.callService('button', 'press', { entity_id: entityId });
  }

  _wire(map) {
    for (const element of this.shadowRoot.querySelectorAll('[data-do]')) {
      const action = element.dataset.do;
      if (!action) continue;
      element.addEventListener('click', (event) => {
        if (event.target.closest('[data-do]') !== element) return;
        event.stopPropagation();
        if (action === 'swap') this._view = this._view === 'camera' ? 'cover' : 'camera';
        else if (action === 'ask') this._asking = 'stop';
        else if (action === 'ask-next') this._asking = 'next';
        else if (action === 'next') { this._asking = false; this._press(map, 'next_plate'); }
        else if (action === 'no') this._asking = false;
        else if (action === 'dry') this._dryOpen(element.dataset.unit, element.dataset.name);
        else if (action === 'dry-close') this._dry = null;
        else if (action === 'dry-filament' && this._dry) {
          const preset = DRY_PRESETS[Number(element.dataset.index)];
          Object.assign(this._dry, { filament: Number(element.dataset.index),
            temperature: Math.min(preset[1], this._dry.max), hours: preset[2] });
        } else if (action === 'dry-start' && this._dry && !this._dry.busy) {
          const d = this._dry;
          this._dryCall(PLATFORM, 'start_drying', { device_id: d.unit, temperature: d.temperature, duration: d.hours,
            filament: DRY_PRESETS[d.filament][0], rotate_tray: d.rotate });
        } else if (action === 'dry-stop' && this._dry && !this._dry.busy) {
          this._dryCall(PLATFORM, 'stop_drying', { device_id: this._dry.unit });
        }
        else if (action === 'stop') { this._asking = false; this._press(map, 'stop'); }
        else if (action === 'pause' || action === 'resume') this._press(map, action);
        else if (action === 'plate') this._press(map, 'plate_cleared');
        else if (action === 'light' && map['light.chamber_light']) {
          this._hass.callService('light', 'toggle', { entity_id: map['light.chamber_light'] });
        }
        this._signature = '';
        this._render();
      });
    }
    // Sliders and the tick write straight into the dialog's state: a redraw would take the slider from the finger.
    for (const element of this.shadowRoot.querySelectorAll('[data-dry]')) {
      element.addEventListener('click', (event) => event.stopPropagation());
      element.addEventListener('input', () => {
        if (!this._dry) return;
        const key = element.dataset.dry;
        if (key === 'rotate') { this._dry.rotate = element.checked; return; }
        this._dry[key] = Number(element.value);
        const out = this.shadowRoot.querySelector(`[data-out="${key}"]`);
        if (out) out.textContent = key === 'temperature' ? `${element.value} °C` : `${element.value} ${out.textContent.split(' ').pop()}`;
      });
    }
  }
}

/* The editor: the printer, then a tick per thing to show. */
class BambuCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._signature = '';
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _changed(config) {
    this._config = config;
    this.dispatchEvent(new CustomEvent('config-changed', { detail: { config }, bubbles: true, composed: true }));
    this._signature = '';
    this._render();
  }

  _render() {
    const hass = this._hass;
    const config = this._config;
    if (!hass || !config) return;
    const t = words(hass);
    const list = printers(hass);
    const units = config.printer ? amsUnits(hass, config.printer) : [];
    const signature = JSON.stringify([config, list.map((d) => [d.id, deviceName(d)]), units.map((d) => d.id), t === TEXT.de]);
    if (signature === this._signature) return;
    this._signature = signature;

    const on = (key) => config[key] !== false;
    const isApp = ['app', 'dark'].includes(config.theme);
    const tick = (key, label, checked, extra = '') => `<label class="tick"><input type="checkbox" data-key="${
      esc(key)}"${extra}${checked ? ' checked' : ''}><span>${esc(label)}</span></label>`;
    const printer = (hass.devices || {})[config.printer];
    const short = (unit) => {
      const full = deviceName(unit);
      return printer && full.startsWith(`${deviceName(printer)} `) ? full.slice(deviceName(printer).length + 1) : full;
    };
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;font-family:var(--paper-font-body1_-_font-family,inherit);color:var(--primary-text-color)}
        fieldset{border:0;padding:0;margin:0 0 18px;min-width:0}
        legend{font-size:13px;font-weight:600;color:var(--secondary-text-color);padding:0;margin-bottom:8px}
        select{width:100%;min-height:48px;border-radius:8px;border:1px solid var(--divider-color);padding:0 12px;
          background:var(--card-background-color);color:inherit;font:inherit;font-size:15px}
        .ticks{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:2px 12px}
        .tick{display:flex;align-items:center;gap:10px;min-height:44px;cursor:pointer;font-size:15px}
        .tick input{width:20px;height:20px;accent-color:var(--primary-color);flex:none;margin:0}
        p{margin:0;color:var(--secondary-text-color);font-size:14px}
      </style>
      <fieldset><legend>${esc(t.editor_printer)}</legend>
        <select data-key="printer">${config.printer && !printer ? `<option value="${esc(config.printer)}" selected>?</option>` : ''}${
        !config.printer ? '<option value="" selected></option>' : ''}${
        list.map((device) => `<option value="${esc(device.id)}"${device.id === config.printer ? ' selected' : ''}>${
          esc(deviceName(device))}${device.model ? ` (${esc(device.model)})` : ''}</option>`).join('')}</select>
      </fieldset>
      <fieldset><legend>${esc(t.editor_show)}</legend><div class="ticks">
        ${tick('show_printer', t.editor_show_printer, on('show_printer'))}
        ${tick('picture', t.editor_picture, on('picture'))}
        ${tick('job', t.editor_job, on('job'))}
        ${tick('camera', t.editor_camera, on('camera'))}
        ${tick('controls', t.editor_controls, on('controls'))}
        ${tick('temperatures', t.editor_temperatures, on('temperatures'))}
        ${tick('external_spools', t.editor_external, on('external_spools'))}
      </div></fieldset>
      <fieldset><legend>${esc(t.editor_ams)}</legend>${units.length ? `<div class="ticks">${
        units.map((unit) => tick('ams', short(unit), !config.ams || config.ams.includes(unit.id),
          ` data-unit="${esc(unit.id)}"`)).join('')}</div>` : `<p>${esc(t.editor_no_ams)}</p>`}
      </fieldset>
      <fieldset><legend>${esc(t.editor_theme)}</legend>
        <select data-key="theme"><option value="dashboard"${isApp ? '' : ' selected'}>${esc(t.theme_auto)}</option>
          <option value="app"${isApp ? ' selected' : ''}>${esc(t.theme_dark)}</option></select>
      </fieldset>`;

    for (const element of this.shadowRoot.querySelectorAll('[data-key]')) {
      element.addEventListener('change', () => {
        const key = element.dataset.key;
        const next = { ...this._config };
        if (key === 'printer') {
          next.printer = element.value;
          // Another printer has other units: start with all of them.
          delete next.ams;
        } else if (key === 'theme') {
          if (element.value === 'app') next.theme = 'app'; else delete next.theme;
        } else if (key === 'ams') {
          const all = units.map((unit) => unit.id);
          const chosen = new Set(next.ams || all);
          if (element.checked) chosen.add(element.dataset.unit); else chosen.delete(element.dataset.unit);
          const kept = all.filter((id) => chosen.has(id));
          // All ticked is "all": a unit added later then shows by itself.
          if (kept.length === all.length) delete next.ams; else next.ams = kept;
        } else if (element.checked) {
          delete next[key];
        } else {
          next[key] = false;
        }
        this._changed(next);
      });
    }
  }
}

if (!customElements.get('bambu-buddy-card')) customElements.define('bambu-buddy-card', BambuCard);
if (!customElements.get('bambu-buddy-card-editor')) customElements.define('bambu-buddy-card-editor', BambuCardEditor);
// The card was called bambu-card before the integration was renamed. Dashboards that still say so keep working.
if (!customElements.get('bambu-card')) customElements.define('bambu-card', class extends BambuCard {});
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === 'bambu-buddy-card')) {
  window.customCards.push({
    type: 'bambu-buddy-card',
    name: 'Bambu Buddy',
    description: 'A printer of the Bambu Buddy integration with its AMS units',
    preview: true,
    documentationURL: 'https://github.com/andijegg/ha-bambu-buddy',
  });
}
