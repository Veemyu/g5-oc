#!/bin/sh
# Installs g5-oc-2.05.nvramrc on the G5 (Mac OS X 10.4). Run it there in Terminal:
#     sh install.sh
# sudo asks for the admin password. Backs up the current NVRAM first. The script is
# stored without its comment lines and indentation (same code, fewer bytes).
# Undo: sh uninstall.sh, or Cmd-Option-P-R at the startup chime.
set -e
here=`dirname "$0"`
backup=~/nvram-backup-`date +%Y%m%d-%H%M%S`.txt
nvram -p > "$backup"
echo "NVRAM backed up to $backup"
rc=`grep -v '^[[:space:]]*\\\\' "$here/g5-oc-2.05.nvramrc" | sed 's/^ *//'`
echo "nvramrc: `printf '%s' "$rc" | wc -c | tr -d ' '` bytes"
sudo nvram nvramrc="$rc"
sudo nvram "use-nvramrc?=true"
sudo nvram boot-command="oc-2.05 mac-boot"
echo "Installed. Check:"
nvram "use-nvramrc?" boot-command
nvram nvramrc
echo "Restart, then check: sysctl hw.cpufrequency (should be 2048000000)."
