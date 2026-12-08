#!/bin/bash
# Installer for msi-center-linux.
# - Installs the package (pip) and console scripts
# - Installs the polkit rule so the helper runs without a password prompt
# - Optionally installs the thermal governor as a systemd service
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo: sudo ./install.sh" >&2
    exit 1
fi

REAL_USER="${SUDO_USER:-$USER}"

echo "== Installing package (as $REAL_USER) =="
sudo -u "$REAL_USER" pip install --user .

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
