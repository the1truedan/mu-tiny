# ext/deskflow: M4RV keyboard + mouse on a µ node (Dan 12/03)
Loaded at boot by `/etc/local.d/mu-ext.start` (copy of `mu-ext.start` here), which runs every `ext/*/boot.sh` before `mu-pwned.start` opens the DEK menu.
- Deskflow 1.26 client (Alpine edge/testing, `deskflow@edgetesting`) on an invisible Xvfb `:7` at the panel size, server M4RV 192.168.1.100:24800.
- `mu_kvm_bridge.py` records the keys/moves Deskflow fakes into `:7` (X RECORD) and replays them on a `/dev/uinput` device "mu-kvm deskflow"
  (keyboard + relative mouse). The FSR player grabs keyboards once at start, so the device is made first, before the menu.
- The player keeps raw KMS/fb0, so FSR speed-test numbers are unchanged. Logs: `/tmp/mu-kvm/{boot,bridge,xvfb,client}.log`.
- Off: `MU_KVM=0` or remove `boot.sh`. Name: hostname containing acer/asus, or `MU_KVM_NAME`.
- Verified 12/03 19:18 on the Acer: server log `client "acer" has connected` (1366x768); XTest KEY_A + a 40,20 move came out of event11.
- Asus not installed: RAM root 98% and mudata 99% full (12/03 19:20).
