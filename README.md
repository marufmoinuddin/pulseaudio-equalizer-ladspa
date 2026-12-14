# PulseAudio Equalizer LADSPA — PipeWire edition

A 15-band graphic equalizer for **PipeWire** (via `pipewire-pulse`) and
**PulseAudio**, built on the SWH **MBEQ** LADSPA plugin with a GTK3 interface.

Changes are applied **live**: moving a slider, loading a preset or resetting
updates the running filter in place, so music and videos keep playing without
a pause.

## Features

- **15-band equalizer** (50 Hz – 20 kHz, −70 to +30 dB per band)
- **Output limiter (speaker protection)** — on by default at −3 dB, so heavy
  boosts can't clip or overdrive speakers on any device
- **Live changes without interrupting playback** on PipeWire
- **26 built-in presets** (Rock, Classical, Bass Boost, Headphones, …) plus your own
- **Output device selection** — keeps your HDMI / Bluetooth / USB choice
- **Start at login** via a systemd user service, restoring your saved curve
- **Command-line control** for scripts and key bindings
- Packages for **Arch Linux**, **Fedora** and **Debian/Ubuntu**

## Install

Clone the repository first:

```bash
git clone https://github.com/marufmoinuddin/pulseaudio-equalizer-ladspa.git
cd pulseaudio-equalizer-ladspa
```

### Arch Linux / CachyOS / Manjaro

```bash
makepkg -sfi
```

The package version is taken from git (`r<commits>.g<hash>`).

### Fedora

```bash
./build-fedora-rpm.sh
sudo dnf install ~/rpmbuild/RPMS/noarch/pulseaudio-equalizer-ladspa-*.rpm
```

### Debian 12/13, Ubuntu 22.04 – 26.04

```bash
./build-ubuntu-deb.sh
sudo apt install ./dist/deb/pulseaudio-equalizer-ladspa_*.deb
```

The script installs its own build dependencies and prints the exact `.deb`
path at the end. Run `./build-ubuntu-deb.sh --help` for options.

### From source (any distro)

```bash
meson setup build --prefix=/usr
ninja -C build
sudo ninja -C build install
```

## Usage

Start **PulseAudio Equalizer** from your application menu, or run:

```bash
pulseaudio-equalizer-gtk
```

- **Limit** (leftmost slider) — the loudest level that reaches the output,
  −20 to 0 dB, default −3 dB. Keep it low for small or fragile speakers
  (laptops, tablets); raise it towards 0 dB for devices that need no protection.
- **Sliders** — changes are heard immediately while you drag.
- **Preset box** — pick a preset, or type a new name and save the current curve
  as a user preset (stored in `~/.config/pulse/presets/`).
- **Switch** in the header bar — turns the equalizer on or off.
- **Output list** — choose which device the equalizer plays to; the refresh
  button rescans devices and keeps your current choice.
- **Menu → Reset to defaults** — flattens all bands and sets the limit back to −3 dB.
- **Menu → Start at login** — enables or disables the login service.

### Output limiter

Audio flows `apps → equalizer → limiter → output device`. The limiter is a
look-ahead brickwall limiter (`fast_lookahead_limiter` from swh-plugins)
loaded as a second, internal LADSPA sink (`ladspa_output.limiter`). However
far the bands are boosted, the signal never goes above the limit, so it can't
clip into crackling or push a speaker past its range. The limiter sink is never
listed as an output device, and its level is saved on line 41 of
`~/.config/pulse/equalizerrc` (older 40-line configs get the default).

An equalizer that an older version loaded without the limiter is reloaded with
it automatically the next time it is enabled or changed.

### How live changes work

On PipeWire, the equalizer sink is a filter node whose band gains are
runtime parameters (the limit too). The app sets them with `pw-cli set-param`, so the sink is
never unloaded and playing streams are never moved. Only **switching the
output device** reloads the equalizer, because the module's output has to
change.

On a native PulseAudio server (no `pw-cli`), changes fall back to reloading
the module, which causes a short gap in audio.

## Command line

```bash
pulseaudio-equalizer enable                 # load the equalizer with your saved curve
pulseaudio-equalizer disable                # unload it and return to the device it was on
pulseaudio-equalizer toggle                 # enable/disable
pulseaudio-equalizer status                 # default sink, sinks and loaded modules
pulseaudio-equalizer set-controls 3,2,1,0,0,0,0,0,0,0,0,0,0,1,2   # 15 gains in dB, live
pulseaudio-equalizer set-limit -3           # output limit in dB (-20..0), live and saved
pulseaudio-equalizer update-output <sink>   # move the equalizer to another output
pulseaudio-equalizer debug                  # server and module information
```

Sink names come from `pactl list sinks short`. `set-controls` changes the
running equalizer only; the GUI saves the curve to the config file.

## Start at login

```bash
pulseaudio-equalizer-autostart enable    # load the equalizer at every login
pulseaudio-equalizer-autostart disable
pulseaudio-equalizer-autostart status
```

This enables the `pulseaudio-equalizer.service` systemd user unit, which runs
after `pipewire-pulse`, loads your saved curve and makes the equalizer the
default sink. The **Start at login** menu item toggles the same unit; it never
stops or reloads the running equalizer.

## Dependencies

| | Arch | Fedora | Debian / Ubuntu |
|---|---|---|---|
| LADSPA MBEQ plugin | `swh-plugins` | `ladspa-swh-plugins` | `swh-plugins` |
| Live updates (`pw-cli`, `pw-dump`) | `pipewire` | `pipewire-utils` | `pipewire-bin` |
| PulseAudio API (`pactl`) | `libpulse` | `pipewire-pulseaudio` | `pipewire-pulse` or `pulseaudio` |
| GUI | `gtk3`, `python-gobject` | `gtk3`, `python3-gobject` | `gir1.2-gtk-3.0`, `python3-gi` |

Build: `meson` (≥ 0.63), `ninja`, `glib2` (for `glib-compile-resources`), Python 3.

## Files

| Path | Contents |
|---|---|
| `/usr/bin/pulseaudio-equalizer` | Command-line backend |
| `/usr/bin/pulseaudio-equalizer-gtk` | GTK application |
| `/usr/bin/pulseaudio-equalizer-autostart` | Login service helper |
| `/usr/lib/systemd/user/pulseaudio-equalizer.service` | Login service |
| `/usr/share/pulseaudio-equalizer-ladspa/presets/` | Built-in presets |
| `/usr/lib/python3*/site-packages/pulseeq/` | Python modules |
| `~/.config/pulse/equalizerrc` | Your current curve and settings |
| `~/.config/pulse/presets/` | Your saved presets |

## Troubleshooting

- **No sound after enabling** — check the default sink is
  `ladspa_output.mbeq_*.mbeq` with `pulseaudio-equalizer status`, and that the
  equalizer's output is the device you expect.
- **Changes cause a short gap** — `pw-cli` is missing or the server is native
  PulseAudio; install the live-update package from the table above.
- **"no MBEQ LADSPA plugin found"** — install the SWH plugins package.
- **Check PipeWire is running** — `systemctl --user status pipewire pipewire-pulse`.
- **Logs** — run `pulseaudio-equalizer-gtk` from a terminal to see its output.
- Don't run the equalizer as root; it must run in your user session.

## Credits and license

Based on the [pulseaudio-equalizer-ladspa](https://github.com/pulseaudio-equalizer-ladspa/equalizer)
project. Licensed under GPL-3.0-or-later.
