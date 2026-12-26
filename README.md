# Home Assistant for Omarchy

View and control your Home Assistant devices from the Omarchy bar.

Quickshell plugin for **Omarchy 4**. Pick the devices and toggle lights, adjust climate, drive media, and open covers.

> Not affiliated with or endorsed by the Home Assistant project.

<p align="center">
  <img src="preview.gif" width="420" alt="Home Assistant panel in demo mode: toggling devices from the keyboard, expanding the thermostat controls, and running a scene">
</p>

## Screenshots

| Tokyo Night | Catppuccin Latte |
|:---:|:---:|
| ![Home Assistant panel in demo mode using the Tokyo Night theme](docs/screenshots/demo-tokyo-night.png) | ![Home Assistant panel in demo mode using the Catppuccin Latte theme](docs/screenshots/demo-catppuccin-latte.png) |
| **Solitude** | **Nord** |
| ![Home Assistant panel in demo mode using the Solitude theme](docs/screenshots/demo-solitude.png) | ![Home Assistant panel in demo mode using the Nord theme](docs/screenshots/demo-nord.png) |

![Home Assistant demo device list and panel favorites using the Solitude theme](docs/screenshots/demo-devices-and-favorites.png)

## Keyboard

With the panel open, `j`/`k` or `↑`/`↓` traverse device rows and their
expanded controls. Inside expanded controls, `←`/`→` move between selectors;
otherwise they switch area tabs. `enter` activates the selected row or opens
the selected dropdown. `e` expands its controls, `s` opens settings, `r`
refreshes, `v` opens the view importer, and `tab` moves to the next bar
panel. Press `o` for the selected device's subview or the page's shortcuts.
`Esc` goes back one level in a subview and closes the panel at the top level.

## Import a dashboard view

Open **Settings → Views**, choose a dashboard and click a view. Review the
entities in their Home Assistant order. Click a row to exclude one entity
or **Skip section** to exclude a whole group. New entities without a state
are disabled. A previously selected entity stays checked while its state
is missing, as long as it still appears in the dashboard.
Choose how to display views with multiple sections.

- **In one tab** shows the view with section headings above its devices.
- **Separate tabs** puts each section on the tab strip. Use the arrows or
  scroll the strip when it overflows.

If just one section remains, its devices appear under the view title.
The plugin remembers your preference if more sections return.

**Include linked subviews** saves the pages reached through navigation
buttons on this dashboard. Open a shortcut in its original section, then
use the back arrow or `Esc` to return. A thermostat followed by status tiles
that all link to the same settings page gets a gear button for that page.
Selecting a status tile opens its linked page without toggling its helper.
A navigation tile stays read-only if its destination is missing, ambiguous
or excluded. Separate shortcuts to the same page remain available. Sections
that contain only shortcuts can also be excluded in the import preview.

The usual controls remain available on the settings page where supported.
Temperature adjustment appears when the thermostat reports a setpoint.

Linked pages keep their device order and open with inline sections. To
choose individual entities for a separate tab, import the subview directly.
To add links to an older import, select its dashboard, enable **Include
linked subviews**, and click **Update view**. This follows explicit local
navigation links only. It never opens external URLs or runs card actions.

Click **Import view**. In the bar panel, the icon next to the gear switches
between these layouts for the current view. Favorites, area groups and room
cards are kept separately.

The plugin reads dashboards on demand through the existing connection. The
section layout and membership are a local snapshot. Entity states remain
live. To pick up changes, open **Views**, reload the dashboard, check any
new entities and click **Update view**. If loading fails, try **Reload**
again. The picker keeps your draft across retries until you close it,
switch sources or disconnect.

The dashboard and view paths identify the saved tab. A view without a path
uses its position. For duplicate paths the plugin also tracks the occurrence
within that path. Use unique, stable paths to keep imports linked across
reordering. A renamed path creates a new import. Choose **Imported views**
in the dashboard menu to manage saved views even when the original has
gone away. Removing a view here only affects Omarchy. Changing the server
address hides views for the other origin. Removing a connection also
removes the views saved for it.

Earlier previews used numbers for positions and suffixes such as `room-2`
for duplicates. These could also be literal paths. To avoid overwriting
the wrong tab, the plugin keeps ambiguous older imports separate. Reimport
the intended view before removing its old tab.

The importer reads explicit entity IDs from cards, sections, badges,
targets, nested stacks and some literal Markdown template references. It
doesn't run templates or actions, evaluate visibility conditions, or
reconstruct dashboards generated in the browser. Review the preview for
custom cards. Duplicate entities appear in their first section. Unnamed
sections use the first heading or a numbered label. Each server supports
32 saved views of up to 256 entities each. Demo views have a separate limit.

## What you can control

| Domain | Control |
|---|---|
| `light` | On/off, plus a brightness slider when the light is dimmable, colour swatches with hue and saturation when it renders colour, and a warmth slider when it does colour temperature |
| `switch`, `fan`, `input_boolean`, `humidifier` | On/off |
| `lock` | Lock/unlock switch |
| `scene`, `script` | Activate button |
| `button`, `input_button` | Press button |
| `media_player` | Previous / play-pause / next, volume slider |
| `cover` | Open / stop / close, plus a position slider when the cover reports one |
| `climate` | On/off when advertised, plus HVAC, fan, preset, swing, and target-temperature or low/high-band controls when advertised |
| `sensor`, `binary_sensor`, everything else | State display only |

Cameras not yet.

## Scripting

The panel is reachable over the shell's IPC, so a device can go on a keybind:

```bash
omarchy-shell hass toggleEntity light.desk
omarchy-shell hass activate scene.movie_night
omarchy-shell hass activate button.front_door_open  # presses a button
omarchy-shell hass expand climate.hallway   # opens the panel, unfolded
omarchy-shell hass favorite light.desk      # add to / remove from the panel
omarchy-shell hass status
omarchy-shell hass settings             # connection settings
omarchy-shell hass devices              # device picker
omarchy-shell hass views                # view importer
```

## Requirements

- Omarchy 4 (`schemaVersion: 1` plugin API)
- Python 3.11 or newer
- `secret-tool` (libsecret) with a running keyring daemon
- `nmcli` (NetworkManager), only if you use a local network URL

The pure-Python runtime of `websockets` 17.0.1 is bundled with the plugin and
loaded from `vendor/`. Users don't need `python-websockets`, `qt6-websockets`,
`pip`, a virtual environment, or a first-run download.

## Install

```bash
omarchy plugin add https://github.com/konradk/hass.git --enable
```

For local development, symlink the checkout instead:

```bash
ln -sfn "$PWD" ~/.config/omarchy/plugins/hass
omarchy restart shell
omarchy plugin enable hass
```

## Setup

Click the gear in the panel header, or press `s` with the panel open. From a
terminal: `omarchy-shell hass settings`, or `omarchy-shell hass devices`
to open device picker.

Paste your Home Assistant URL and a long-lived access token (Home Assistant →
your profile → Security), or flip on **Demo mode** to try the panel against a
built-in fake house with no instance at all. Then switch to **Devices** and
star the ones you want in the panel.

To disconnect permanently, leave demo mode and confirm **Remove** for the
displayed server. If the keyring succeeds but the settings file cannot be
written, fix its permissions and choose **Retry removal** to finish saving.

The **Room readings** category groups environmental sensors that belong to the
same physical Home Assistant device. Star one device there to add a compact
card for temperature, humidity, particulate matter, VOC, carbon dioxide and
other available readings. Individual sensor entities remain available in the
other categories and can still be starred separately.

Pins that keep expandable rows open are always available in **Devices** settings.
The optional **Show pin shortcut on hover** toggle in **General** also exposes
that action over the normal panel icon while a row is hovered. It is off by
default.

Classification follows Home Assistant's documented
[`SensorDeviceClass`](https://developers.home-assistant.io/docs/core/entity/sensor/)
metadata first. A classless sensor is included only when both its entity name
and unit identify the same environmental measurement, so generic percentage
sensors such as CPU, memory and storage are not mistaken for humidity. Quality
bands are display policy rather than Home Assistant metadata and are applied
only to compatible units. The IKEA VINDSTYRKA's unitless VOC Index uses the
1–150, 150–250, 250–400 and 400–500 purifier levels documented for its
[Sensirion sensor](https://sensirion.com/media/documents/ACD82D45/6294DFC0/Info_Note_Integration_VOC_NOx_Sensor.pdf);
other unitless VOC indices remain neutral.

Optionally, turn on **Local network URL** to add your instance's LAN address.
It's the same Home Assistant instance reached by a different address, so it
reuses the one access token above rather than needing its own. It also asks
for the name of your trusted Wi-Fi network (comma-separate more than one, for
example if your router has separate 2.4GHz/5GHz names): the local URL is only
ever tried while connected to one of those, and the URL above is used
everywhere else. If that field is empty, it'll offer the network you're
currently on as a one-click suggestion.
This matters because the local URL is plaintext-friendly on the assumption
that your home network is trustworthy — without the network-name check, a
laptop that later joins some other Wi-Fi with something answering on that
same address would send it your token.

## Debugging

```bash
omarchy-shell hass status     # what the widget sees
omarchy-shell hass toggle     # open/close the panel
omarchy plugin validate .     # check the manifest before committing
```

## Tests

```bash
python3 tests/test_bridge.py     # bridge, against a fake Home Assistant
python3 tests/test_vendor.py     # pinned dependency, license and offline import
python3 tests/test_service_contract.py
node    tests/test_connection.js # URL/origin and generation rules
node    tests/test_config.js     # config normalization and secret exclusion
node    tests/test_store.js      # state and registry projections
node    tests/test_model.js      # entity formatting and classification
node    tests/test_row_model.js  # ListModel row projection
node    tests/test_panel_state.js # pinned and temporary expansion state
python3 tests/test_qml_style.py  # UI house style (fonts, palette, tokens)
python3 tests/test_views.py      # isolated demo import if Omarchy is available
python3 tests/test_subviews.py   # nested navigation and individual thermostat controls
python3 tests/test_panel_cursor.py # keyboard and mouse regression with QtTest
python3 tests/test_navigation_cursor.py # focus, scroll and refresh safety in subviews
python3 tests/test_save_failure.py # failed writes and retries in a temporary home
python3 tests/test_remove_connection.py # demo isolation and a simulated keyring
```

## Security

Your long-lived access token is stored in the system keyring via `secret-tool`.
Use an `https://` Home Assistant URL whenever possible. If you explicitly use
`http://`, the token is sent without transport encryption; reserve that for a
trusted local network where you understand the risk.

When the checkout is symlinked for local development, runtime settings are
written to `config.json` in the checkout. That file is ignored because it can
contain private instance URLs, area names, entity IDs, and display-name
overrides. The access token is never stored there.

## Bundled dependency maintenance

`websockets` 17.0.1 is redistributed under BSD-3-Clause; provenance, the sdist
SHA-256 and omitted files are recorded in [`vendor/README.md`](vendor/README.md),
with legal notices in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## License

MIT — see [`LICENSE`](LICENSE).
