# WARP GTK4

A minimal, native **GTK4 / libadwaita** GUI for the Cloudflare **WARP** client,
built for systems where the official WARP app no longer works — most notably
**Fedora 43**, which dropped the legacy `webkit2gtk3` library the official
Flutter GUI depends on.

It does **not** need WebKit. It simply drives the headless `warp-cli` binary
that talks to the running `warp-svc` daemon, so you get a clean desktop
interface for connect/disconnect, status, mode and the other consumer
(free-account) features.

> **Unofficial project.** Not affiliated with or endorsed by Cloudflare.
> "Cloudflare" and "WARP" are trademarks of Cloudflare, Inc. This project does
> not bundle or redistribute Cloudflare's software or artwork — it only talks to
> the separately-installed `warp-cli`.

## Features

**Minimal mode (default)** — just a large connect toggle and a live status
indicator. A small *Advanced mode* switch reveals everything else.

**Advanced mode**

- Connect / disconnect, operating **mode**, and **tunnel protocol**
  (MASQUE / WireGuard)
- **Privacy & DNS:** Families Mode (malware / adult-content filtering),
  DNS query logging
- **Trusted networks:** auto-disable WARP on Wi-Fi / Ethernet
- **Diagnostics:** statistics, tunnel stats, DNS stats, network info, devices on
  the account, certificates, speed test
- **Maintenance:** rotate keys, apply a WARP+ license, reset settings,
  re-register, delete registration
- Dark / light / system theme, minimize-to-background button

> Scope is intentionally limited to **free / consumer** WARP accounts. Zero
> Trust / Teams, MDM, WARP Connector, split tunnel, virtual networks and
> compliance-environment controls are left to `warp-cli`.

## The `webkit2gtk3` problem (and the fix)

The official `cloudflare-warp` RPM hard-requires `webkit2gtk3`, which Fedora 43
removed. That package is needed only by Cloudflare's own GUI — **not** by
`warp-svc` or `warp-cli`. To install `cloudflare-warp` on Fedora 43 you can
satisfy that dependency with a tiny metadata-only shim package that simply
*Provides* `webkit2gtk3` without shipping any library.

This repo ships that shim as **`webkit2gtk3-compat`** alongside the GUI. Because
you replace the broken GUI with this one, the missing WebKit library is never
actually loaded.

## Install (Fedora 43+, x86_64)

Download `warp-gtk4-*.noarch.rpm` and `webkit2gtk3-compat-*.x86_64.rpm` from the
[latest release](https://github.com/s4rt4/warp-gtk4/releases/latest).

1. **Enable Cloudflare's repository** (provides `cloudflare-warp`):

   ```bash
   curl -fsSL https://pkg.cloudflareclient.com/cloudflare-warp-ascii.repo \
     | sudo tee /etc/yum.repos.d/cloudflare-warp.repo
   ```

2. **Install everything in one transaction** — dnf uses the shim's `Provides`
   to satisfy `cloudflare-warp`'s WebKit dependency:

   ```bash
   sudo dnf install ./webkit2gtk3-compat-*.x86_64.rpm \
                    ./warp-gtk4-*.noarch.rpm \
                    cloudflare-warp
   ```

3. **Start the daemon and register**, then launch *WARP GTK4* from your app grid:

   ```bash
   sudo systemctl enable --now warp-svc
   warp-cli registration new
   ```

If you already have `cloudflare-warp` working (e.g. via your own dummy package),
you only need `warp-gtk4`:

```bash
sudo dnf install ./warp-gtk4-*.noarch.rpm
```

## Run from source

```bash
sudo dnf install python3-gobject gtk4 libadwaita
./warp_gtk4.py
```

## Build the RPMs yourself

```bash
sudo dnf install rpm-build rpmdevtools
./build-rpm.sh
# RPMs land in ~/rpmbuild/RPMS/
```

## Requirements

- Fedora 43+ (or any distro with GTK4 ≥ 4.10 and libadwaita)
- `python3`, `python3-gobject`, `gtk4`, `libadwaita`
- `cloudflare-warp` (`warp-cli` + `warp-svc`)

## License

[MIT](LICENSE)
