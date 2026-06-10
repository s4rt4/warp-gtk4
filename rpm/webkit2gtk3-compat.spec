Name:           webkit2gtk3-compat
Version:        1.0
Release:        1%{?dist}
Summary:        Metadata-only shim that satisfies the webkit2gtk3 dependency

License:        MIT
URL:            https://github.com/s4rt4/warp-gtk4

# This package ships NO files. It exists solely to satisfy packages (such as
# cloudflare-warp) that hard-require webkit2gtk3 on distributions where that
# library was removed (e.g. Fedora 43). It does NOT provide a working WebKit; it
# is only safe when nothing actually loads libwebkit2gtk — which is the case once
# the Cloudflare WARP Flutter GUI is replaced by warp-gtk4.
Provides:       webkit2gtk3 = 2.46.0
Provides:       libwebkit2gtk-4.0.so.37()(64bit)

%description
A metadata-only compatibility shim. It declares that webkit2gtk3 (and the
libwebkit2gtk-4.0.so.37 soname) are present, so that proprietary packages which
hard-require WebKit can be installed on systems where Fedora removed it. No
library is installed. Only use this if nothing on your system actually needs a
functional WebKit2GTK.

%files
# Intentionally empty: this package provides capabilities, not files.

%changelog
* Wed Jun 10 2026 s4rt4 <surat.sarta@gmail.com> - 1.0-1
- Initial shim providing webkit2gtk3 and libwebkit2gtk-4.0.so.37 (no files).
