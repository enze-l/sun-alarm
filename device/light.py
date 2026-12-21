# The dimmable LED strip: on/off state, brightness, and smooth PWM output.
# Knows nothing about buttons; main.py decides what each button does.

from machine import PWM, Pin

MAX_DUTY = 65535


class Light:
    def __init__(self, pin, freq, gamma, min_pulse_us, fade_percent_per_s, start_percent, status_led_pin=None, log=None):
        self.pwm = PWM(Pin(pin), freq=freq, duty_u16=0)
        self.freq = freq
        self.gamma = gamma
        # duty where the strip starts to glow: the module's shortest pulse
        self.min_duty = max(1, int(min_pulse_us * freq / 1e6 * MAX_DUTY))
        self.fade_per_ms = fade_percent_per_s / 1000  # one speed for every fade
        self.status_led = Pin(status_led_pin, Pin.OUT, value=0) if status_led_pin is not None else None
        self.log = log

        self.on = False
        self.level = float(start_percent)  # brightness while on, 0..100; kept while off
        self._shown = 0.0  # brightness on the strip right now, 0..100
        self._duty = 0  # PWM duty on the strip right now

    def _say(self, what):
        if self.log:
            duty = self._to_duty(self.level)
            self.log("light: %s (level %.1f %%, duty %d/%d = %.3f %% power, %.1f us pulse)" % (
                what, self.level, duty, MAX_DUTY, 100 * duty / MAX_DUTY, duty / MAX_DUTY * 1e6 / self.freq))

    def _set_on(self, on):
        self.on = on
        if self.status_led:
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
        """Brightness 0..100 -> PWM duty.

        Anything above 0 starts at min_duty, where the strip begins to glow, so
        no part of the range (or of a fade) is spent dark. A gamma curve on top
        makes equal steps look equally bright."""
        if percent <= 0:
            return 0
        return int(self.min_duty + (MAX_DUTY - self.min_duty) * (percent / 100) ** self.gamma)

    def _write(self, duty):
        self._duty = duty
        self.pwm.duty_u16(duty)

    def update(self, dt_ms):
        """Move the strip's output toward the target. Call every tick."""
        target = self.level if self.on else 0.0
        if self._shown == target:
            return
        # every change fades at the same speed as holding up/down, so its time
        # depends on how far it goes
        step = self.fade_per_ms * dt_ms
        diff = target - self._shown
        self._shown = target if abs(diff) <= step else self._shown + (step if diff > 0 else -step)
        self._write(self._to_duty(self._shown))
