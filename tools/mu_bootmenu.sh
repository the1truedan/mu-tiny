#!/bin/sh
# mu_bootmenu.sh <boot-root>: a boot menu you can see and pick from (Dan 12/11: the Inspiron showed a black screen
# where the Asus showed a menu). UEFI machines boot GRUB (boot/grub/grub.cfg), BIOS machines boot syslinux
# (boot/syslinux/syslinux.cfg); Alpine ships both waiting 1 s with "quiet" on, so UEFI laptops looked dead until
# mu-tiny drew its first screen.
#   - wait MU_BOOT_WAIT seconds (default 5) on both
#   - first entry is "mu-tiny" (unchanged boot line, stays the default)
#   - adds "mu-tiny (show boot text)": the same boot line without "quiet", to watch a boot that hangs
#   - syslinux has no menu.c32 on the stick, so it prints a SAY line naming the two choices at its boot: prompt
# Safe to run twice (skips a file that already has the text entry). Run AFTER the boot line is final
# (apkovl/console flags), since the text entry copies it. Used by tools/mu_build_img.sh.inner and on live sticks.
R=${1:?usage: mu_bootmenu.sh <boot-root>}; W=${MU_BOOT_WAIT:-5}
g=$R/boot/grub/grub.cfg; s=$R/boot/syslinux/syslinux.cfg; rc=0

if [ -f "$g" ] && ! grep -q 'show boot text' "$g"; then
	awk -v w="$W" '
		/^set timeout=/ { print "set timeout=" w; t = 1; next }
		/^menuentry "Linux lts"/ { sub(/"Linux lts"/, "\"mu-tiny\"") }
		/^[ \t]*linux[ \t]/ && !L { L = $0 }
		/^[ \t]*initrd[ \t]/ && !I { I = $0 }
		{ print }
		END {
			if (!L) exit 1
			gsub(/ quiet /, " ", L); sub(/ quiet$/, "", L)
			print ""; print "menuentry \"mu-tiny (show boot text)\" {"; print L; if (I) print I; print "}"
			if (!t) exit 2
		}' "$g" > "$g.new" && mv -f "$g.new" "$g" || { rm -f "$g.new"; echo "grub.cfg: no linux line or no timeout"; rc=1; }
fi

if [ -f "$s" ] && ! grep -q 'show boot text' "$s"; then
	awk -v w="$((W * 10))" '
		/^TIMEOUT / { print "TIMEOUT " w; next }
		/^LABEL / { inl = ($2 == "lts") }
		inl && /^MENU LABEL/ { sub(/Linux lts/, "mu-tiny") }
		inl && /^KERNEL / { K = $0 } inl && /^INITRD / { I = $0 } inl && /^FDTDIR / { F = $0 } inl && /^APPEND / { A = $0 }
		/^DEFAULT / && !said { print "SAY mu-tiny: Enter = normal boot, or type text and Enter = show boot text"; said = 1 }
		{ print }
		END {
			if (!A) exit 1
			gsub(/ quiet /, " ", A); sub(/ quiet$/, "", A)
			print ""; print "LABEL text"; print "MENU LABEL mu-tiny (show boot text)"; print K; print I; if (F) print F; print A
		}' "$s" > "$s.new" && mv -f "$s.new" "$s" || { rm -f "$s.new"; echo "syslinux.cfg: no lts APPEND line"; rc=1; }
fi
exit $rc
