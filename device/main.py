# Daylight Alarm main program. Runs after boot.py.
#
# Wires the three buttons to the LED strip:
#   left   - 5 % darker; hold to dim continuously
#   middle - light on/off (remembers the brightness); onboard LED shows the state
#   right  - 5 % brighter; hold to brighten continuously
# Pins and timings are in config.py, button handling in button.py,
# the strip in light.py.
#
# Watch the log with `tools/push.py monitor`. WebREPL keeps working while
# this loop runs, so new code can be uploaded anytime.

import time

import config
from button import Button
from light import Light


def log(msg):
    t = time.ticks_ms()
    print("[%7d.%03d] %s" % (t // 1000, t % 1000, msg))


light = Light(
    config.PIN_STRIP,
    freq=config.PWM_FREQ,
    gamma=config.GAMMA,
    min_pulse_us=config.MIN_PULSE_US,
    fade_percent_per_s=config.RAMP_PERCENT_PER_S,
    start_percent=config.START_PERCENT,
    status_led_pin=config.PIN_STATUS_LED,
    log=log,
)


def make_button(name, pin):
    return Button(
        name,
        pin,
        active_low=config.BUTTONS_ACTIVE_LOW,
        debounce_ms=config.DEBOUNCE_MS,
        hold_ms=config.HOLD_MS,
        log=log,
    )


btn_down = make_button("left", config.PIN_BUTTON_DOWN)
btn_toggle = make_button("middle", config.PIN_BUTTON_TOGGLE)
btn_up = make_button("right", config.PIN_BUTTON_UP)

ramp_per_ms = config.RAMP_PERCENT_PER_S / 1000

btn_toggle.on_press = light.toggle
# Up/down: a short press steps 5 % when it is let go; holding fades instead.
btn_up.on_click = lambda: light.change(config.STEP_PERCENT)
btn_down.on_click = lambda: light.change(-config.STEP_PERCENT)
btn_up.on_holding = lambda dt: light.change(ramp_per_ms * dt, quiet=True)
btn_down.on_holding = lambda dt: light.change(-ramp_per_ms * dt, quiet=True)
btn_up.on_hold_end = btn_down.on_hold_end = lambda: light.report("level")

buttons = (btn_down, btn_toggle, btn_up)

log(
    "dimmer ready: buttons %s on GPIO %d/%d/%d (%s), strip on GPIO %d"
    % (
        "/".join(b.name for b in buttons),
        config.PIN_BUTTON_DOWN,
        config.PIN_BUTTON_TOGGLE,
        config.PIN_BUTTON_UP,
        "active low" if config.BUTTONS_ACTIVE_LOW else "active high",
        config.PIN_STRIP,
    )
)
log("buttons pressed right now: %s" % ([b.name for b in buttons if b.is_down()] or "none"))

last = time.ticks_ms()
while True:
    now = time.ticks_ms()
    for b in buttons:
        b.update(now)
    light.update(time.ticks_diff(now, last))
    last = now
    time.sleep_ms(config.TICK_MS)
