# Daylight Alarm main program. Runs after boot.py.
#
# Wires the three buttons to the LED strip:
#   left   - 5 % darker; hold to dim continuously
#   middle - light on/off (remembers the brightness); onboard LED shows the state
#   right  - 5 % brighter; hold to brighten continuously
# Pins and timings are in config.py, button handling in button.py,
# the strip in light.py. Buttons publish events (events.py) and this file
# subscribes the light to them; nothing polls, everything waits for interrupts.
#
# Watch the log with `tools/push.py monitor`. WebREPL keeps working while
# this runs, so new code can be uploaded anytime.

import asyncio

import config
from button import Button
from light import Light
from log import log

light = Light()
btn_down = Button("left", config.PIN_BUTTON_DOWN)
btn_toggle = Button("middle", config.PIN_BUTTON_TOGGLE)
btn_up = Button("right", config.PIN_BUTTON_UP)

ramp_per_ms = config.RAMP_PERCENT_PER_S / 1000

btn_toggle.subscribe("press", light.toggle)
# Up/down: a short press steps 5 % when it is let go; holding fades instead.
btn_up.subscribe("click", lambda: light.change(config.STEP_PERCENT))
btn_down.subscribe("click", lambda: light.change(-config.STEP_PERCENT))
btn_up.subscribe("holding", lambda dt: light.change(ramp_per_ms * dt, quiet=True))
btn_down.subscribe("holding", lambda dt: light.change(-ramp_per_ms * dt, quiet=True))
btn_up.subscribe("hold_end", lambda: light.report("level"))
btn_down.subscribe("hold_end", lambda: light.report("level"))

buttons = (btn_down, btn_toggle, btn_up)


async def main():
    light.start()
    for b in buttons:
        b.start()
    await asyncio.Event().wait()  # never set: the tasks above do all the work


asyncio.run(main())
