#!/bin/sh
# --- quiet-boot.sh ---
# Hides the boot messages on the Raspberry Pi's screen so it goes from black
# straight into WiFi Hunter.
#   sudo sh scripts/quiet-boot.sh          apply, then reboot
#   sudo sh scripts/quiet-boot.sh --undo   restore the originals, then reboot
# The original files are kept next to them with a .before-quiet-boot suffix.
# Boot messages aren't lost: read them with `journalctl -b`.

set -eu
BOOT="${BOOT_DIR:-/boot/firmware}"
CMD="$BOOT/cmdline.txt"
CFG="$BOOT/config.txt"
SUFFIX=".before-quiet-boot"

[ -f "$CMD" ] && [ -f "$CFG" ] || { echo "Can't find cmdline.txt / config.txt in $BOOT" >&2; exit 1; }

if [ "${1:-}" = "--undo" ]; then
    [ -f "$CMD$SUFFIX" ] && [ -f "$CFG$SUFFIX" ] || { echo "No saved originals to restore." >&2; exit 1; }
    cp "$CMD$SUFFIX" "$CMD"
    cp "$CFG$SUFFIX" "$CFG"
    sync
    echo "Original boot settings restored. Reboot to apply."
    exit 0
fi

[ -f "$CMD$SUFFIX" ] || cp "$CMD" "$CMD$SUFFIX"
[ -f "$CFG$SUFFIX" ] || cp "$CFG" "$CFG$SUFFIX"

# cmdline.txt must stay a single line. Kernel messages move to an unseen
# console (tty3) and everything chatty is turned down.
line=$(head -n 1 "$CMD")
grep -q "root=" "$CMD" || { echo "cmdline.txt doesn't look right; nothing changed." >&2; exit 1; }
new=""
for word in $line; do
    case "$word" in
        console=tty1) word="console=tty3" ;;
        quiet|loglevel=*|logo.nologo|vt.global_cursor_default=*|systemd.show_status=*|rd.udev.log_level=*) continue ;;
    esac
    new="$new $word"
done
new="${new# } quiet loglevel=3 logo.nologo vt.global_cursor_default=0 systemd.show_status=false rd.udev.log_level=3"
printf '%s\n' "$new" > "$CMD.new"
mv "$CMD.new" "$CMD"

# the rainbow square shown before the kernel starts
grep -q "^disable_splash=1" "$CFG" || printf '\n[all]\ndisable_splash=1\n' >> "$CFG"

sync
echo "Quiet boot set up. Reboot to apply. Undo with: sudo sh scripts/quiet-boot.sh --undo"
