# A push button: reads one GPIO, debounces it and turns it into events.
#
# Call update() regularly (every few ms). It calls the handlers you set:
#   on_press()          as soon as the button goes down (debounced)
#   on_click()          on release, if it was let go before hold_ms (a short press)
#   on_hold()           once, when it has been down for hold_ms
#   on_holding(dt_ms)   on every update() while held, with the ms since the last one
#   on_hold_end()       on release, if it was held
#   on_release()        on every release, after on_click / on_hold_end
# Every handler is optional.

import time

from machine import Pin


class Button:
    def __init__(self, name, pin, active_low=True, debounce_ms=30, hold_ms=500, log=None):
        self.name = name
        self.active_low = active_low
        self.debounce_ms = debounce_ms
        self.hold_ms = hold_ms
        self.log = log
        self.pin = Pin(pin, Pin.IN, Pin.PULL_UP if active_low else Pin.PULL_DOWN)

        self.on_press = None
        self.on_click = None
        self.on_hold = None
        self.on_holding = None
        self.on_hold_end = None
        self.on_release = None

        self.pressed = False  # debounced state
        self.held = False
        self._raw = self.is_down()
        self._raw_since = time.ticks_ms()
        self._pressed_since = 0
        self._last_update = time.ticks_ms()

    def is_down(self):
        """Raw (not debounced) reading: is the button pressed right now?"""
        return (self.pin.value() == 0) == self.active_low

    def _emit(self, handler, *args):
        if handler:
            handler(*args)

    def _say(self, what):
        if self.log:
            self.log("button %s: %s" % (self.name, what))

    def update(self, now=None):
        if now is None:
            now = time.ticks_ms()
        dt = time.ticks_diff(now, self._last_update)
        self._last_update = now

        raw = self.is_down()
        if raw != self._raw:
            self._raw = raw
            self._raw_since = now

        stable = time.ticks_diff(now, self._raw_since) >= self.debounce_ms
        if stable and raw != self.pressed:
            self.pressed = raw
            if raw:
                self._pressed_since = now
                self._say("pressed")
                self._emit(self.on_press)
            else:
                was_held, self.held = self.held, False
                if was_held:
                    self._say("released after hold")
                    self._emit(self.on_hold_end)
                else:
                    self._say("clicked")
                    self._emit(self.on_click)
                self._emit(self.on_release)
            return

        if self.pressed:
            if not self.held and time.ticks_diff(now, self._pressed_since) >= self.hold_ms:
                self.held = True
                self._say("held")
                self._emit(self.on_hold)
            if self.held:
                self._emit(self.on_holding, dt)
