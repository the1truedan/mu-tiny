#!/usr/bin/env python3
# mu_kvm_bridge.py :7  (Dan 12/03): copy the keys and mouse moves Deskflow types into the Xvfb screen onto a /dev/uinput keyboard + mouse.
# X keycode = evdev code + 8 (Xvfb's default evdev keymap). Mouse: relative moves from the X pointer, buttons 1-3, wheel 4/5.
# The uinput device ("mu-kvm deskflow") is made first and stays up while X comes and goes, so the player grabs it at start like any keyboard.
import sys, time
from evdev import UInput, ecodes as e
ui = UInput({e.EV_KEY: list(range(1, 249)) + [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE], e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL]},
            name="mu-kvm deskflow", vendor=0x6d75, product=0x0001)
from Xlib import X, display
from Xlib.ext import record
from Xlib.protocol import rq
BTN = {1: e.BTN_LEFT, 2: e.BTN_MIDDLE, 3: e.BTN_RIGHT}
last = [None, None]
def cb(reply):
    if reply.category != record.FromServer or reply.client_swapped or not reply.data or reply.data[0] < 2: return
    data = reply.data
    while len(data):
        ev, data = rq.EventField(None).parse_binary_value(data, rec.display, None, None)
        t = ev.type
        if t in (X.KeyPress, X.KeyRelease):
            c = ev.detail - 8
            if 0 < c < 249: ui.write(e.EV_KEY, c, 1 if t == X.KeyPress else 0); ui.syn()
        elif t in (X.ButtonPress, X.ButtonRelease):
            b = ev.detail
            if b in BTN: ui.write(e.EV_KEY, BTN[b], 1 if t == X.ButtonPress else 0); ui.syn()
            elif b in (4, 5) and t == X.ButtonPress: ui.write(e.EV_REL, e.REL_WHEEL, 1 if b == 4 else -1); ui.syn()
        elif t == X.MotionNotify:
            x, y = ev.root_x, ev.root_y
            if last[0] is not None and (x != last[0] or y != last[1]):
                ui.write(e.EV_REL, e.REL_X, x - last[0]); ui.write(e.EV_REL, e.REL_Y, y - last[1]); ui.syn()
            last[0], last[1] = x, y
dpy = sys.argv[1] if len(sys.argv) > 1 else ":7"
print("uinput up", flush=True)
while True:
    try:
        ctl, rec = display.Display(dpy), display.Display(dpy)
        ctx = ctl.record_create_context(0, [record.AllClients], [{
            'core_requests': (0, 0), 'core_replies': (0, 0), 'ext_requests': (0, 0, 0, 0), 'ext_replies': (0, 0, 0, 0),
            'delivered_events': (0, 0), 'device_events': (X.KeyPress, X.MotionNotify), 'errors': (0, 0),
            'client_started': False, 'client_died': False}]); ctl.sync()
        print("recording", dpy, flush=True); last[0] = None
        rec.record_enable_context(ctx, cb)
    except Exception as x:
        print("wait X:", repr(x)[:300], flush=True); time.sleep(2)
