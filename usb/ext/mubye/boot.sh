#!/bin/sh
# ext/mubye/boot.sh (Dan 12/03): the power button plays the µ box Solitaire fill, psychedelic melt, GPU wave, blackout (mu_bye.py), then power-cycles (reboot); a second press during the show powers off.
# Loaded at boot by /etc/local.d/mu-ext.start. Off: MU_BYE=0 or remove this file (the button goes back to plain poweroff).
H=$(cd "$(dirname "$0")" && pwd); P=/etc/acpi/PWRF/00000080
mkdir -p /etc/acpi/PWRF
if [ "${MU_BYE:-1}" = 0 ]; then printf '#!/bin/sh\npoweroff\n' > $P
else printf '#!/bin/sh\n# µ bye (ext/mubye): fill, melt, GPU wave, blackout, then reboot; plain poweroff if the script is gone\n[ -f %s/mu_bye.py ] && exec python3 -I %s/mu_bye.py\npoweroff\n' "$H" "$H" > $P; fi
chmod 755 $P; for f in /etc/acpi/PWRF/*; do [ "$f" = $P ] || rm -f "$f"; done; rm -f /tmp/mu_bye.lock
exit 0
