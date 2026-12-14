%global debug_package %{nil}

Name:           pulseaudio-equalizer-ladspa
Version:        2.8.1
Release:        1%{?dist}.pipewire
Summary:        15-band equalizer for PulseAudio/PipeWire

License:        GPL-3.0-or-later
URL:            https://github.com/pulseaudio-equalizer-ladspa/equalizer
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch

BuildRequires:  gcc
BuildRequires:  glib2-devel
BuildRequires:  gtk3-devel
BuildRequires:  ladspa-swh-plugins
BuildRequires:  meson >= 0.63.0
BuildRequires:  ninja-build
BuildRequires:  python3-devel

Requires:       bash
Requires:       glib2
Requires:       gtk3
Requires:       ladspa-swh-plugins
Requires:       pipewire-pulseaudio
Requires:       pipewire-utils
Requires:       python3
Requires:       python3-gobject
Requires:       systemd

%description
A LADSPA-based multiband equalizer for PulseAudio or PipeWire (with PulseAudio
compatibility). Provides a 15-band graphic equalizer interface built with GTK3
and PyGObject, enabling real-time audio equalization through PulseAudio's
LADSPA sink module or PipeWire's PulseAudio compatibility layer.

%prep
%autosetup -n pulseaudio-equalizer-ladspa-%{version}-pipewire

%build
%meson
%meson_build

%install
%meson_install

%py_byte_compile %{python3} %{buildroot}%{python3_sitelib}

%check
echo "Verifying Python module imports..."
%{python3} -c "
import sys
sys.path.insert(0, '%{buildroot}%{python3_sitelib}')
from pulseeq.constants import CONFIG_DIR, CONFIG_FILE
from pulseeq.pulse import EqualizerState, MBEQ_PLUGIN
state = EqualizerState()
assert state.mbeq_plugin is not None
print(f'OK: pulseeq modules (plugin={state.mbeq_plugin})')
"

%files
%license LICENSE
%doc README.md
%{_bindir}/pulseaudio-equalizer
%{_bindir}/pulseaudio-equalizer-gtk
%{_bindir}/pulseaudio-equalizer-autostart
%{_datadir}/%{name}/
%{_datadir}/applications/com.github.pulseaudio-equalizer-ladspa.Equalizer.desktop
%{_datadir}/icons/hicolor/scalable/apps/pulseaudio-equalizer-ladspa.svg
%{_userunitdir}/pulseaudio-equalizer.service
%{python3_sitelib}/pulseeq/

%post
%systemd_user_post pulseaudio-equalizer.service
gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :

%postun
gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :

%preun
%systemd_user_preun pulseaudio-equalizer.service

%changelog
* Tue Aug 26 2025 maruf <maruf@example.com> - 2.8.1-1.pipewire
- Added systemd auto-start service for LADSPA equalizer
- Fix refresh output sources button to persist current selection
- Prevent reset to laptop output when refreshing devices
- Improved device selection persistence for HDMI and Bluetooth outputs
- Better fallback to RUNNING device when previous selection unavailable

* Mon Aug 26 2024 maruf <maruf@example.com> - 2.8.0-1.pipewire
- Comprehensive code optimization and cleanup
- Fix global variable scope issue in GUI initialization
- Fix GUI initialization to select RUNNING sink device in dropdown
- Fix execute permissions for installed binaries
- Improve output device selection and persistence
- Enhanced GUI output device switching functionality
- Multiple bug fixes and stability improvements

* Tue Jan 09 2024 maruf <maruf@example.com> - 2.7.5-1.pipewire
- Add GUI output device switching functionality
- Enhanced PipeWire compatibility with real-time device switching
- Improved preset discovery and loading capabilities
- Added update-output command for dynamic sink switching
