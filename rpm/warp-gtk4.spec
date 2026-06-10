Name:           warp-gtk4
Version:        0.2.2
Release:        1%{?dist}
Summary:        Native GTK4 GUI for the Cloudflare WARP CLI (warp-cli)

License:        MIT
URL:            https://github.com/s4rt4/warp-gtk4
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch

BuildRequires:  python3

Requires:       python3
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
Requires:       cloudflare-warp

%description
A minimal native GTK4/libadwaita GUI that drives the headless warp-cli daemon,
built for systems where the official Cloudflare WARP GUI is unusable (e.g.
Fedora 43, which dropped webkit2gtk3). No WebKit is required. Scope is limited to
free/consumer WARP features (connect/disconnect, mode, tunnel protocol, Families
Mode, DNS logging, trusted networks, diagnostics and account maintenance).

%prep
%autosetup -n %{name}-%{version}

%build
# Pure Python — nothing to compile.

%install
install -Dm0644 warp_gtk4.py %{buildroot}%{_datadir}/%{name}/warp_gtk4.py

install -dm0755 %{buildroot}%{_bindir}
printf '#!/bin/sh\nexec python3 %{_datadir}/%{name}/warp_gtk4.py "$@"\n' \
    > %{buildroot}%{_bindir}/%{name}
chmod 0755 %{buildroot}%{_bindir}/%{name}

install -Dm0644 data/dev.local.warp_gtk4.desktop \
    %{buildroot}%{_datadir}/applications/dev.local.warp_gtk4.desktop
install -Dm0644 data/warp-gtk4.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg

%files
%license LICENSE
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_datadir}/applications/dev.local.warp_gtk4.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg

%changelog
* Wed Jun 10 2026 s4rt4 <surat.sarta@gmail.com> - 0.2.2-1
- Use the official WARP app icon for the window and About dialog too (resolved
  on disk via the icon theme, not bundled).

* Wed Jun 10 2026 s4rt4 <surat.sarta@gmail.com> - 0.2.1-1
- Load status SVGs from the official WARP assets/svgs/ subdir (icons were
  falling back to stock symbols when packaged).
- Use the official WARP app icon for the launcher (referenced on disk, not
  bundled).

* Wed Jun 10 2026 s4rt4 <surat.sarta@gmail.com> - 0.2.0-1
- Initial package: minimal/advanced GTK4 GUI for warp-cli, dark theme,
  pill-shaped connect toggle, diagnostics and maintenance actions.
