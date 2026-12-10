#!/usr/bin/env bash
# Retire ce que scripts/install.sh a installé. Les réglages (~/.config/saturn)
# et les données (~/.local/share/saturn) sont conservés.
set -euo pipefail

UUID="saturn@chaayyn.github.com"
DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
SYSTEM_SHARE="${SATURN_SYSTEM_SHARE:-/usr/share}"  # où le paquet saturn s'installe
# Le paquet système fournit la même extension (même identifiant) : la désactiver le couperait aussi.
PACKAGED=""
[[ -d "${SYSTEM_SHARE}/saturn" ]] && PACKAGED=1

if [[ -z "${PACKAGED}" ]] && command -v gnome-extensions >/dev/null; then
    gnome-extensions disable "${UUID}" 2>/dev/null || true
fi
rm -f "${DATA_HOME}/gnome-shell/extensions/${UUID}"
rm -f "${DATA_HOME}"/dbus-1/services/org.saturn.{Daemon,Ui}.service
rm -f "${DATA_HOME}/applications/saturn.desktop"
rm -f "${XDG_CONFIG_HOME:-${HOME}/.config}/autostart/saturn.desktop"
for size in 16 22 24 32 48 64 128 256 512; do
    rm -f "${DATA_HOME}/icons/hicolor/${size}x${size}/apps/saturn.png"
done
rm -f "${DATA_HOME}/fonts/SpaceGrotesk[wght].ttf"
for name in saturnd saturn; do
    if grep -q "scripts/install.sh" "${HOME}/.local/bin/${name}" 2>/dev/null; then
        rm -f "${HOME}/.local/bin/${name}"
    fi
done
if [[ -n "${PACKAGED}" ]]; then
    echo "L'installation de développement est retirée (réglages conservés dans ~/.config/saturn)."
    echo "Le paquet système saturn reste installé : il prend le relais à la prochaine connexion."
else
    echo "Saturn est désinstallé (réglages conservés dans ~/.config/saturn)."
fi
