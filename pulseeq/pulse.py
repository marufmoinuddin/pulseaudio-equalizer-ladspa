from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import threading
from dataclasses import dataclass, field, replace
from typing import Optional

from pulseeq.constants import CONFIG_FILE, PRESETS_FILE

# Serialises every command that loads, unloads or reconfigures the module, so
# the worker thread and the UI thread never reload it concurrently.
_backend_lock = threading.Lock()


def detect_mbeq_plugin() -> Optional[str]:
    """Return the basename (without .so) of the first MBEQ LADSPA plugin found."""
    for d in ('/usr/lib/ladspa', '/usr/lib64/ladspa'):
        try:
            for entry in os.listdir(d):
                if entry.startswith('mbeq') and entry.endswith('.so'):
                    return entry[:-3]
        except FileNotFoundError:
            continue
    return None


MBEQ_PLUGIN = detect_mbeq_plugin()
if not MBEQ_PLUGIN:
    sys.stderr.write('error: no MBEQ LADSPA plugin found; install swh-plugins\n')
    sys.exit(1)


@dataclass
class EqualizerState:
    mbeq_plugin: str = MBEQ_PLUGIN
    ladspa_filename: str = ''
    ladspa_name: str = ''
    ladspa_label: str = ''
    preamp: str = ''
    preset: str = ''
    status: int = 0
    persistence: int = 0
    ranges: list[str] = field(default_factory=list)
    num_ladspa_controls: int = 0
    ladspa_controls: list[float] = field(default_factory=list)
    ladspa_inputs: list[float] = field(default_factory=list)
    clearpreset: int = 1
    presetmatch: str = ''
    # Output limiter ceiling in dBFS (equalizerrc line 41). Protects speakers on
    # every device by default; raise towards 0 where no protection is needed.
    limit: float = -3.0

    output_selected: int = 0
    num_profiles: int = 0
    profiles: list[str] = field(default_factory=list)
    profile_sinks: list[str] = field(default_factory=list)
    last_selected_sink: Optional[str] = None
    current_active_sink: Optional[str] = None

    rawpresets: list[str] = field(default_factory=list)


LIMIT_MIN = -20.0
LIMIT_MAX = 0.0
DEFAULT_LIMIT = -3.0
LIMITER_SINK = 'ladspa_output.limiter'


def _parse_limit(raw: str) -> float:
    """Limit from the config line; default when missing/invalid, clamped to range."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(LIMIT_MIN, min(LIMIT_MAX, value))


def _pactl(args: str, timeout: int = 10) -> subprocess.CompletedProcess:
    """Run a pactl command and return the result."""
    return subprocess.run(
        shlex.split(args), capture_output=True, text=True, timeout=timeout
    )


def _run(cmd: str, timeout: int = 10) -> subprocess.CompletedProcess:
    """Run an arbitrary command via shell (needed for pipeline-style calls)."""
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)


def get_settings(state: EqualizerState) -> None:
    """Read current settings from the equalizer backend and populate *state*."""
    _run('pulseaudio-equalizer interface.getsettings')

    rawdata = CONFIG_FILE.read_text().split('\n')

    rawpresets = PRESETS_FILE.read_text().split('\n')
    if rawpresets and rawpresets[-1] == '':
        rawpresets = rawpresets[:-1]

    state.ladspa_filename = MBEQ_PLUGIN
    state.ladspa_name = str(rawdata[1])
    state.ladspa_label = str(rawdata[2])
    state.preamp = rawdata[3]
    state.preset = str(rawdata[4])
    state.status = int(rawdata[5])
    # "Keep settings" is the login autostart unit; systemd is the source of truth.
    state.persistence = int(autostart_enabled())
    state.ranges = rawdata[7:9]
    state.num_ladspa_controls = int(rawdata[9])
    state.ladspa_controls = [float(v) for v in rawdata[10:10 + state.num_ladspa_controls]]
    state.ladspa_inputs = [float(v) for v in rawdata[10 + state.num_ladspa_controls:10 + state.num_ladspa_controls + state.num_ladspa_controls]]
    limit_line = 10 + 2 * state.num_ladspa_controls
    state.limit = _parse_limit(rawdata[limit_line] if len(rawdata) > limit_line else '')

    state.rawpresets = rawpresets
    state.clearpreset = 1
    state.presetmatch = ''
    for p in rawpresets:
        if p == state.preset:
            state.presetmatch = '1'


def initialize_current_output(state: EqualizerState) -> None:
    """Detect the currently running non-LADSPA sink and store it."""
    try:
        master = eq_module_master()
        if master:
            state.last_selected_sink = master
            state.current_active_sink = master
            print(f"Init: detected master sink from equalizer: {master}")
            return

        # No equalizer running; find currently RUNNING non-ladspa sink
        result = _run("pactl list sinks short | grep -v ladspa")
        if result.returncode == 0 and result.stdout.strip():
            for line in result.stdout.strip().split('\n'):
                if 'RUNNING' in line:
                    parts = line.split('\t')
                    if len(parts) >= 2:
                        sink = parts[1]
                        state.last_selected_sink = sink
                        state.current_active_sink = sink
                        return

            first_line = result.stdout.strip().split('\n')[0]
            parts = first_line.split('\t')
            if len(parts) >= 2:
                sink = parts[1]
                state.last_selected_sink = sink
                state.current_active_sink = sink
        else:
            state.last_selected_sink = None
            state.current_active_sink = None
    except Exception as e:
        print(f"Error detecting current output device: {e}")
        state.last_selected_sink = None
        state.current_active_sink = None


EQ_SINK = f'ladspa_output.{MBEQ_PLUGIN}.mbeq'


def eq_module_master() -> Optional[str]:
    """Return the master sink of the loaded equalizer module, or None if the
    equalizer is not loaded."""
    try:
        result = _pactl('pactl list modules short')
    except Exception:
        return None
    if result.returncode != 0:
        return None
    masters: dict[str, str] = {}
    for line in result.stdout.splitlines():
        parts = line.split('\t')
        if len(parts) >= 3 and parts[1] == 'module-ladspa-sink':
            name = re.search(r'sink_name=(\S+)', parts[2])
            master = re.search(r'sink_master=(\S+)', parts[2])
            if name:
                masters[name.group(1)] = master.group(1) if master else ''
    if EQ_SINK not in masters:
        return None
    master = masters[EQ_SINK]
    # The EQ feeds the output limiter; report the limiter's real output.
    if master == LIMITER_SINK:
        return masters.get(LIMITER_SINK, '')
    return master


def save_config(state: EqualizerState) -> None:
    """Write the current state to the equalizer config file without touching audio."""
    data = [
        str(state.ladspa_filename), str(state.ladspa_name),
        str(state.ladspa_label), str(state.preamp),
        str(state.preset), str(state.status), str(state.persistence),
        *map(str, state.ranges), str(state.num_ladspa_controls),
        *(str(v) for v in state.ladspa_controls),
        *(str(v) for v in state.ladspa_inputs),
        f'{_parse_limit(str(state.limit)):.1f}',
    ]
    # Atomic replace: the CLI reads this file while we may be writing it.
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + '.tmp')
    tmp.write_text('\n'.join(data) + '\n')
    os.replace(tmp, CONFIG_FILE)


def apply_settings(state: EqualizerState) -> None:
    """Save settings and apply them. Gain changes on a running equalizer are
    sent live, so playback is not interrupted."""
    with _backend_lock:
        save_config(state)

        if not state.status:
            _run('pulseaudio-equalizer disable')
            return

        # The sink argument is only used if the equalizer has to be loaded.
        cmd = 'pulseaudio-equalizer interface.applysettings'
        if state.last_selected_sink and state.last_selected_sink != 'default':
            cmd += f' {shlex.quote(state.last_selected_sink)}'
        result = _run(cmd)
        if result.returncode != 0:
            print(f"Warning: applying settings failed: {result.stderr}")


def reset_settings() -> None:
    """Flatten the saved curve and the running equalizer."""
    with _backend_lock:
        _run('pulseaudio-equalizer interface.resetsettings')


class AsyncApplier:
    """Runs apply_settings on a worker thread, coalescing rapid requests so
    the UI never blocks on subprocess calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: Optional[EqualizerState] = None
        self._running = False

    def request(self, state: EqualizerState) -> None:
        snapshot = replace(
            state,
            ranges=list(state.ranges),
            ladspa_controls=list(state.ladspa_controls),
            ladspa_inputs=list(state.ladspa_inputs),
        )
        with self._lock:
            self._pending = snapshot
            if self._running:
                return
            self._running = True
        threading.Thread(target=self._work, daemon=True).start()

    def cancel(self) -> None:
        """Drop a queued (not yet started) apply."""
        with self._lock:
            self._pending = None

    def _work(self) -> None:
        while True:
            with self._lock:
                snapshot, self._pending = self._pending, None
                if snapshot is None:
                    self._running = False
                    return
            try:
                apply_settings(snapshot)
            except Exception as e:
                print(f"Error applying settings: {e}")


AUTOSTART_UNIT = 'pulseaudio-equalizer.service'


def autostart_enabled() -> bool:
    """True if the systemd user unit that loads the equalizer at login is enabled."""
    try:
        return _pactl(f'systemctl --user is-enabled {AUTOSTART_UNIT}', timeout=5).returncode == 0
    except Exception:
        return False


def set_autostart(enabled: bool) -> bool:
    """Enable/disable the login unit. Deliberately without --now/stop so the
    currently running equalizer (and audio) is left alone."""
    action = 'enable' if enabled else 'disable'
    try:
        result = _pactl(f'systemctl --user {action} {AUTOSTART_UNIT}', timeout=15)
    except Exception as e:
        print(f"Error changing autostart: {e}")
        return False
    if result.returncode != 0:
        print(f"Error changing autostart: {result.stderr.strip()}")
    return result.returncode == 0


def find_running_sink(sinks: list[str]) -> Optional[str]:
    """Return the first RUNNING non-LADSPA sink that is in *sinks*."""
    try:
        result = _run("pactl list sinks short | grep -v ladspa")
    except Exception as e:
        print(f"Warning: Error finding running device: {e}")
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.strip().split('\n'):
        parts = line.split('\t')
        if 'RUNNING' in line and len(parts) >= 2:
            return parts[1] if parts[1] in sinks else None
    return None


def get_output_devices(state: EqualizerState) -> None:
    """Enumerate non-LADSPA sinks using a single pactl call."""
    state.profiles = []
    state.profile_sinks = []

    try:
        result = _pactl('pactl list sinks')
        if result.returncode != 0:
            raise Exception(f"pactl returned code {result.returncode}")

        sink_name = None
        for line in result.stdout.split('\n'):
            name_match = re.match(r'\s+Name:\s+(.+)', line)
            if name_match and sink_name is None:
                sink_name = name_match.group(1).strip()
                continue

            desc_match = re.match(r'\s+Description:\s+(.+)', line)
            if desc_match and sink_name and 'ladspa' not in sink_name:
                state.profiles.append(desc_match.group(1).strip())
                state.profile_sinks.append(sink_name)
                sink_name = None
            elif name_match and sink_name is not None:
                sink_name = name_match.group(1).strip()
    except Exception as e:
        print(f"Error getting output devices: {e}")

    if not state.profiles:
        state.profiles = ['Default Output']
        state.profile_sinks = ['default']

    state.num_profiles = len(state.profiles)
    print(f"Found {state.num_profiles} output devices: {state.profiles}")


def switch_output(state: EqualizerState, sink_name: str) -> bool:
    """Switch the equalizer to *sink_name*. Returns True on success."""
    try:
        with _backend_lock:
            result = _run(
                f"pulseaudio-equalizer update-output {shlex.quote(sink_name)}"
            )
        if result.returncode == 0:
            state.current_active_sink = sink_name
            print(f"Successfully switched equalizer to: {sink_name}")
            return True
        else:
            print(f"Error switching output: {result.stderr}")
            return False
    except Exception as e:
        print(f"Error switching equalizer output: {e}")
        return False
