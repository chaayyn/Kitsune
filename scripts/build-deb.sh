#!/usr/bin/env bash
# Builds Saturn's Debian packages from the files tracked by git (no sudo, nothing installed):
#
#   dist/saturn_<version>_all.deb             Saturn for every user of the machine
#   dist/saturn-default-on_<version>_all.deb  optional: Saturn on for accounts created later
#
# The build is reproducible: same commit, same bytes (SOURCE_DATE_EPOCH = commit time).
# Uncommitted changes to tracked files are included and add "+dirty" to the version.
# Needs dpkg-deb, glib-compile-schemas and gzip. Usage: scripts/build-deb.sh [output dir]
set -euo pipefail
export LC_ALL=C TZ=UTC

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$(mkdir -p "${1:-${REPO}/dist}" && cd "${1:-${REPO}/dist}" && pwd)"
UUID="saturn@chaayyn.github.com"
PKG="${REPO}/packaging/deb"
cd "${REPO}"

for tool in dpkg-deb glib-compile-schemas gzip git; do
    command -v "${tool}" >/dev/null || { echo "Missing: ${tool}" >&2; exit 1; }
done

export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"
upstream="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)"
VERSION="${upstream}+git$(date -d "@${SOURCE_DATE_EPOCH}" +%Y%m%d).$(git rev-parse --short=7 HEAD)"
git diff --quiet HEAD -- . || VERSION="${VERSION}+dirty"

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
umask 022

# Copies tracked files under a path of the checkout ($1) to a folder of the package ($2).
copy_tracked() {
    local src="$1" dest="$2" file
    while IFS= read -r -d '' file; do
        [[ -e "${file}" ]] || continue  # deleted in the working tree
        if [[ -L "${file}" && -d "${file}" ]]; then  # link to a folder of the checkout: copy what it holds
            install -d "${dest}/${file#"${src}"/}"
            cp -RL --no-preserve=all "${file}/." "${dest}/${file#"${src}"/}/"
            continue
        fi
        install -D -m "$([[ -x "${file}" ]] && echo 755 || echo 644)" "${file}" "${dest}/${file#"${src}"/}"
    done < <(git ls-files -z -- "${src}")
}

desktop_file() {  # $1 template, $2 target
    install -d "$(dirname "$2")"
    sed 's|@BIN@|/usr/bin|g' "$1" > "$2"
    chmod 644 "$2"
}

finish() {  # $1 root, $2 control template, $3 package name
    local root="$1" size
    install -d -m 755 "${root}/DEBIAN" "${root}/usr/share/doc/$3"
    printf '%s (%s) unstable; urgency=medium\n\n  * Built from %s.\n\n -- chaayyn <243658593+chaayyn@users.noreply.github.com>  %s\n' \
        "$3" "${VERSION}" "$(git rev-parse HEAD)" "$(date -R -d "@${SOURCE_DATE_EPOCH}")" \
        | gzip -9n > "${root}/usr/share/doc/$3/changelog.Debian.gz"
    { cat "${PKG}/copyright.in"
      printf '\nLicense: OFL-1.1\n'; sed 's/^$/./; s/^/ /' assets/fonts/OFL.txt
      printf '\nLicense: ISC and MIT\n'; sed 's/^$/./; s/^/ /' assets/icons/ui/LICENSE
    } > "${root}/usr/share/doc/$3/copyright"
    chmod 644 "${root}/usr/share/doc/$3/"*
    size="$(du -sk --apparent-size --exclude=DEBIAN "${root}" | cut -f1)"
    sed -e "s/@VERSION@/${VERSION}/g" -e "s/@SIZE@/${size}/" "$2" > "${root}/DEBIAN/control"
    (cd "${root}" && find . -type f ! -path './DEBIAN/*' -printf '%P\0' | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
    chmod 644 "${root}/DEBIAN/control" "${root}/DEBIAN/md5sums"
    find "${root}" -type d -exec chmod 755 {} +
    find "${root}" -exec touch -h -d "@${SOURCE_DATE_EPOCH}" {} +
    dpkg-deb --root-owner-group -Zxz --build "${root}" "${OUT}/$3_${VERSION}_all.deb" >/dev/null
    echo "${OUT}/$3_${VERSION}_all.deb"
}

# -- saturn ------------------------------------------------------------------------------
R="${WORK}/saturn"
copy_tracked saturn "${R}/usr/share/saturn/saturn"
copy_tracked assets/icons "${R}/usr/share/saturn/assets/icons"
# The font is installed once, for the whole system (the GNOME extension needs it too);
# the Qt interface finds it through the link.
install -D -m 644 "assets/fonts/SpaceGrotesk[wght].ttf" "${R}/usr/share/fonts/truetype/saturn/SpaceGrotesk[wght].ttf"
install -d "${R}/usr/share/saturn/assets/fonts"
ln -s "../../../fonts/truetype/saturn/SpaceGrotesk[wght].ttf" "${R}/usr/share/saturn/assets/fonts/SpaceGrotesk[wght].ttf"

for pair in "saturnd:saturn" "saturn:saturn.ui"; do
    install -d "${R}/usr/bin"
    printf '#!/bin/sh\n# Saturn (package saturn). A copy installed by scripts/install.sh in ~/.local/bin comes first in PATH.\nexport PYTHONPATH="/usr/share/saturn${PYTHONPATH:+:${PYTHONPATH}}"\nexec /usr/bin/python3 -m %s "$@"\n' \
        "${pair#*:}" > "${R}/usr/bin/${pair%%:*}"
    chmod 755 "${R}/usr/bin/${pair%%:*}"
done
for pair in "org.saturn.Daemon:saturnd" "org.saturn.Ui:saturn"; do
    install -d "${R}/usr/share/dbus-1/services"
    printf '[D-BUS Service]\nName=%s\nExec=/usr/bin/%s\n' "${pair%%:*}" "${pair#*:}" > "${R}/usr/share/dbus-1/services/${pair%%:*}.service"
    chmod 644 "${R}/usr/share/dbus-1/services/${pair%%:*}.service"
done
desktop_file assets/desktop/saturn.desktop "${R}/usr/share/applications/saturn.desktop"
# Starts Saturn with non-GNOME sessions (NotShowIn=GNOME: there the extension starts it).
desktop_file assets/desktop/saturn-autostart.desktop "${R}/etc/xdg/autostart/saturn.desktop"
for size in 16 22 24 32 48 64 128 256 512; do
    install -D -m 644 "assets/icons/saturn-${size}.png" "${R}/usr/share/icons/hicolor/${size}x${size}/apps/saturn.png"
done

E="${R}/usr/share/gnome-shell/extensions/${UUID}"
copy_tracked "gnome-extension/${UUID}" "${E}"
glib-compile-schemas --strict "${E}/schemas"
chmod 644 "${E}/schemas/gschemas.compiled"

install -d "${R}/DEBIAN"
install -m 755 "${PKG}/postinst" "${PKG}/prerm" "${R}/DEBIAN/"
echo /etc/xdg/autostart/saturn.desktop > "${R}/DEBIAN/conffiles"
chmod 644 "${R}/DEBIAN/conffiles"
finish "${R}" "${PKG}/saturn.control" saturn

# -- saturn-default-on -------------------------------------------------------------------
D="${WORK}/saturn-default-on"
install -D -m 644 "${PKG}/enable-on-first-login" "${D}/etc/skel/.config/saturn/enable-on-first-login"
install -D -m 755 "${PKG}/first-login" "${D}/usr/libexec/saturn/first-login"
install -D -m 644 "${PKG}/saturn-first-login.desktop" "${D}/etc/xdg/autostart/saturn-first-login.desktop"
install -d "${D}/DEBIAN"
printf '%s\n' /etc/skel/.config/saturn/enable-on-first-login /etc/xdg/autostart/saturn-first-login.desktop > "${D}/DEBIAN/conffiles"
chmod 644 "${D}/DEBIAN/conffiles"
finish "${D}" "${PKG}/saturn-default-on.control" saturn-default-on
