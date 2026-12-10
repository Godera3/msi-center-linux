#!/bin/bash
# Installer for msi-center-linux.
# - Installs the package system-wide and console scripts into /usr/local/bin
#   (system-wide, not user-site, so the root fan service runs root-owned code)
# - Removes any user-site install, which would shadow /usr/local/bin in PATH
# - After `git pull`, re-run this script to refresh the installed copy
# - Installs the polkit rule so the whitelisted helper runs passwordless
# - Installs the GUI desktop entry + icon
# - Installs and enables the thermal governor systemd service (runs as root)
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo: sudo ./install.sh" >&2
    exit 1
fi

REAL_USER="${SUDO_USER:-$USER}"

echo "== Removing any user-site install (it shadows /usr/local/bin) =="
sudo -u "$REAL_USER" pip uninstall -y msi-center-linux 2>/dev/null || true
# The user-site helper would shadow /usr/local/bin in PATH; the polkit rule
# only trusts the system path, so pkexec would prompt for a password.
rm -f "/home/$REAL_USER/.local/bin/msi-center-ec-write" "/home/$REAL_USER/.local/bin/msi-center-gui" "/home/$REAL_USER/.local/bin/msi-center-linux" 2>/dev/null || true

echo "== Installing package (system-wide) =="
pip3 install --break-system-packages .

echo "== Installing polkit rule (passwordless whitelisted EC writes) =="
install -d /etc/polkit-1/rules.d
install -m 0644 data/50-msi-center-linux.rules /etc/polkit-1/rules.d/50-msi-center-linux.rules

echo "== Installing desktop entry + icon =="
install -d /usr/share/applications /usr/share/pixmaps /usr/share/icons/hicolor/512x512/apps
install -m 0644 data/msi-center-linux.desktop /usr/share/applications/msi-center-linux.desktop
# user's MSI logo (1200x1200 PNG): pixmaps for generic lookup, hicolor 512 dir so themes scale it
install -m 0644 data/msi-center-linux-icon.png /usr/share/pixmaps/msi-center-linux.png
install -m 0644 data/msi-center-linux-icon.png /usr/share/icons/hicolor/512x512/apps/msi-center-linux.png

echo "== Installing + enabling the thermal governor service =="
install -m 0644 data/msi-center-fan.service /etc/systemd/system/msi-center-fan.service
systemctl daemon-reload
systemctl enable --now msi-center-fan.service
systemctl restart msi-center-fan.service   # pick up new governor code on re-install

echo
echo "== Done =="
echo "GUI:        msi-center-gui   (or the MSI Center desktop entry)"
echo "CLI:        msi-center-linux <ec|thermal|battery|fan|keyboard|scenario|monitor|color|display|diagnostics>"
echo "Governor:   systemctl status msi-center-fan.service"
echo
echo "Uninstall:"
echo "  pip3 uninstall -y msi-center-linux"
echo "  rm /etc/polkit-1/rules.d/50-msi-center-linux.rules"
echo "  systemctl disable --now msi-center-fan.service && rm /etc/systemd/system/msi-center-fan.service"
echo "  rm /usr/share/applications/msi-center-linux.desktop /usr/share/pixmaps/msi-center-linux.png /usr/share/icons/hicolor/512x512/apps/msi-center-linux.png"
