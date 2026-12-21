# Daylight Alarm main program. Runs after boot.py.
# Placeholder: a slow heartbeat on the onboard LED. Replace with the real alarm.
# WebREPL keeps working while this loop runs, so new code can be uploaded anytime.

import time

from machine import Pin

led = Pin(15, Pin.OUT)

while True:
    led.value(1)
    time.sleep_ms(50)
    led.value(0)
    time.sleep_ms(1950)
