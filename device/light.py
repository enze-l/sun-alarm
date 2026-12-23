# The dimmable LED strip: on/off state, brightness, and smooth PWM output.
# Knows nothing about buttons; main.py decides what each button does.
# Pins and tuning come from config.py. The fade runs as an asyncio task
# (start()) that sleeps while nothing changes.

import time

import asyncio
from machine import Pin

import config
from finepwm import FinePWM
from log import log

MAX_DUTY = FinePWM.MAX


class Light:
    def __init__(self):
        self.pwm = FinePWM(config.PIN_STRIP, config.PWM_FREQ)
        # duty where the strip starts to glow: the module's shortest pulse
        self.min_duty = max(1, int(config.MIN_PULSE_US * config.PWM_FREQ / 1e6 * MAX_DUTY))
        self.fade_per_ms = config.RAMP_PERCENT_PER_S / 1000  # one speed for every fade
        self.status_led = Pin(config.PIN_STATUS_LED, Pin.OUT, value=0)

        self.on = False
        self.level = float(config.START_PERCENT)  # brightness while on, 0..100; kept while off
        self._shown = 0.0  # brightness on the strip right now, 0..100
        self._duty = 0  # PWM duty on the strip right now
        self._changed = asyncio.Event()  # wakes the fade task

    def _say(self, what):
        duty = self._to_duty(self.level)
        log("light: %s (level %.1f %%, duty %d/%d = %.3f %% power, %.1f us pulse)" % (
            what, self.level, duty, MAX_DUTY, 100 * duty / MAX_DUTY, duty / MAX_DUTY * 1e6 / config.PWM_FREQ))

    def _set_on(self, on):
        self.on = on
        self._changed.set()
        self.status_led.value(1 if on else 0)

    def is_lit(self):
        """True while the strip gets any power, including while it fades out."""
        return self._duty > 0

    def toggle(self):
        """Fade off if the strip has any power at all, otherwise fade on."""
        if self.on or self.is_lit():
            self._set_on(False)
            self._say("off")
        else:
            self._set_on(True)
            self._say("on")

    def switch(self, on):
        """Fade on (True) or off (False); nothing happens if it already is."""
        if on and not self.on:
            self._set_on(True)
            self._say("on")
        elif not on and (self.on or self.is_lit()):
            self._set_on(False)
            self._say("off")

    def brightness(self):
        """Brightness it is on at or heading to, 0..100 (0 while off)."""
        return self.level if self.on else 0.0

    def set_level(self, percent):
        """Fade to percent (> 0), turning on if needed. Used by the alarm."""
        if percent <= 0:
            return
        self.level = min(100.0, float(percent))
        if not self.on:
            self._set_on(True)
        self._changed.set()

    def change(self, percent, quiet=False):
        """Brighten (percent > 0) or dim (percent < 0)."""
        if not self.on:
            if percent <= 0:
                if not quiet:
                    self._say("already off, nothing to dim")
                return
            self._set_on(True)
            self.level = 0.0  # turning on with "brighter" starts from dark
        self.level = max(0.0, min(100.0, self.level + percent))
        self._changed.set()
        if self.level == 0:
            self._set_on(False)
            self.level = 10.0  # next toggle-on comes back visible, not black
            self._say("dimmed to off")
            return
        if not quiet:
            self._say("brighter" if percent > 0 else "darker")

    def report(self, what):
        self._say(what)

    # --- output -------------------------------------------------------------

    def _to_duty(self, percent):
        """Brightness 0..100 -> PWM duty, on an exponential curve.

        Anything above 0 starts at min_duty, where the strip begins to glow, so
        no part of the range (or of a fade) is spent dark. From there every
        step multiplies the duty by the same factor up to MAX_DUTY at 100 %,
        which the eye sees as even steps across the whole range."""
        if percent <= 0:
            return 0
        return int(self.min_duty * (MAX_DUTY / self.min_duty) ** (percent / 100))

    def _write(self, duty):
        self._duty = duty
        self.pwm.write(duty)

    def _target(self):
        return self.level if self.on else 0.0

    def _step(self, dt_ms):
        """Move the strip's output dt_ms worth of fade toward the target."""
        # every change fades at the same speed as holding up/down, so its time
        # depends on how far it goes
        step = self.fade_per_ms * dt_ms
        diff = self._target() - self._shown
        self._shown = self._target() if abs(diff) <= step else self._shown + (step if diff > 0 else -step)
        self._write(self._to_duty(self._shown))

    def start(self):
        return asyncio.create_task(self._run())

    async def _run(self):
        last = time.ticks_ms()
        while True:
            # done once the target is reached and the PWM has taken the last value
            if self._shown == self._target() and not self.pwm.pending():
                self._changed.clear()
                await self._changed.wait()  # sleeps until toggle() or change()
                last = time.ticks_ms()
            await asyncio.sleep_ms(config.TICK_MS)
            now = time.ticks_ms()
            self._step(time.ticks_diff(now, last))
            last = now
