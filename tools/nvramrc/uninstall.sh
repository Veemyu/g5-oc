#!/bin/sh
# Turns the g5-oc nvramrc (2.0 or 2.05 GHz) off again (run on the G5: sh uninstall.sh;
# asks for the admin password). The next restart is at stock speed. The nvramrc text
# itself is cleared too.
set -e
sudo nvram "use-nvramrc?=false"
sudo nvram boot-command=mac-boot
sudo nvram nvramrc=""
echo "Removed. Check:"
nvram "use-nvramrc?" boot-command
