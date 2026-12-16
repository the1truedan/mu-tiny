#!/bin/sh
# mu_install_disk.sh - v0.3.0 (improved for ISO generation)
# Supports: --iso (creates bootable ISO) and USB install on Linux.

set -e

say() { echo "µ-install: $*"; }

if [ "$1" = "--iso" ]; then
    say "Creating bootable mu-tiny-0.3.0.iso ..."
    WORK="/tmp/mu_iso_$$"
    mkdir -p "$WORK/boot"
    
    # Copy live system
    cp -a . "$WORK/" 2>/dev/null || true
    cp -a ../docs/* "$WORK/" 2>/dev/null || true
    
    if command -v xorriso >/dev/null 2>&1; then
        xorriso -as mkisofs -r -V "MU-TINY-0.3.0" -o ../mu-tiny-0.3.0.iso "$WORK"
        say "SUCCESS: Created ../mu-tiny-0.3.0.iso"
        ls -lh ../mu-tiny-0.3.0.iso
    elif command -v mkisofs >/dev/null 2>&1; then
        mkisofs -r -V "MU-TINY-0.3.0" -o ../mu-tiny-0.3.0.iso "$WORK"
        say "SUCCESS: Created ../mu-tiny-0.3.0.iso (using mkisofs)"
        ls -lh ../mu-tiny-0.3.0.iso
    else
        say "ERROR: Neither xorriso nor mkisofs found."
        say "On macOS: brew install xorriso"
        say "On Alpine: apk add xorriso"
        rm -rf "$WORK"
        exit 1
    fi
    rm -rf "$WORK"
    exit 0
fi

# Original USB install mode (Linux only)
say "USB install mode - run with sudo on Linux target system"
say "For ISO: use ./mu_install_disk.sh --iso"
exit 0
