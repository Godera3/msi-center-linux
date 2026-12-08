#!/bin/bash
# Installer for msi-center-linux.
# - Installs the package system-wide and console scripts into /usr/local/bin
#   (system-wide, not user-site, so the root fan service runs root-owned code)
# - Removes any user-site install, which would shadow /usr/local/bin in PATH
# - After `git pull`, re-run this script to refresh the installed copy
# - Installs the polkit rule so the helper runs without a password prompt
# - Optionally installs the thermal governor as a systemd service
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo: sudo ./install.sh" >&2
    exit 1
fi

REAL_USER="${SUDO_USER:-$USER}"

echo "== Removing any user-site install (it shadows /usr/local/bin) =="
sudo -u "$REAL_USER" pip uninstall -y msi-center-linux 2>/dev/null || true

echo "== Installing package (system-wide) =="
pip3 install --break-system-packages .

echo "== Installing polkit rule =="
install -d /etc/polkit-1/rules.d
install -m 0644 data/50-msi-center-linux.rules /etc/polkit-1/rules.d/50-msi-center-linux.rules

echo "== Done =="
echo
echo "Optional: enable the thermal governor as a system service (runs as root):"
echo "  sudo cp data/msi-center-fan.service /etc/systemd/system/"
echo "  sudo systemctl daemon-reload && sudo systemctl enable --now msi-center-fan.service"
echo
echo "Notes:"
echo "  - The polkit rule only trusts the whitelisted helper (msi-center-ec-write)."
echo "  - Removing: sudo rm /etc/polkit-1/rules.d/50-msi-center-linux.rules"
