#!/bin/sh
# Installs g5-oc-<speed>.nvramrc on the G5 (Mac OS X 10.4). Run it there in Terminal:
#     sh install.sh 2.0      (2.006 GHz)
#     sh install.sh 2.05     (2.048 GHz)
# sudo asks for the admin password. Backs up the current NVRAM first. The script is
# stored without its comment lines and indentation (same code, fewer bytes).
# Undo: sh uninstall.sh, or Cmd-Option-P-R at the startup chime.
set -e
case "$1" in
  2.0)  hz=2000000000 ;;
  2.05) hz=2048000000 ;;
  *) echo "usage: sh install.sh 2.0|2.05"; exit 1 ;;
esac
here=`dirname "$0"`
backup=~/nvram-backup-`date +%Y%m%d-%H%M%S`.txt
nvram -p > "$backup"
echo "NVRAM backed up to $backup"
rc=`grep -v '^[[:space:]]*\\\\' "$here/g5-oc-$1.nvramrc" | sed 's/^ *//'`
echo "nvramrc: `printf '%s' "$rc" | wc -c | tr -d ' '` bytes"
sudo nvram nvramrc="$rc"
sudo nvram "use-nvramrc?=true"
sudo nvram boot-command="oc-$1 mac-boot"
echo "Installed. Check:"
nvram "use-nvramrc?" boot-command
nvram nvramrc
echo "Restart, then check: sysctl hw.cpufrequency (should be $hz)."
