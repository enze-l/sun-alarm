# A push button: a GPIO interrupt wakes it, it debounces and publishes events.
#
# Subscribe with button.subscribe(event, handler). Events:
#   "press"            as soon as the button goes down (debounced)
#   "click"            on release, if it was let go before HOLD_MS (a short press)
#   "hold"             once, when it has been down for HOLD_MS
#   "holding" (dt_ms)  every TICK_MS while held, with the ms since the last one
#   "hold_end"         on release, if it was held
#   "release"          on every release, after "click" / "hold_end"
#
# Wiring and timing come from config.py. Nothing polls the pin: the task
# sleeps until the pin changes. Start it with start() from inside a running
# asyncio loop.

import time

import asyncio
from machine import Pin

import config
from events import Publisher
from log import log


class Button(Publisher):
    EVENTS = ("press", "click", "hold", "holding", "hold_end", "release")

    def __init__(self, name, pin):
        super().__init__()
        self.name = name
        self.pin = Pin(pin, Pin.IN, Pin.PULL_UP if config.BUTTONS_ACTIVE_LOW else Pin.PULL_DOWN)

        self.pressed = False  # debounced state
        self.held = False
        self._edge = asyncio.ThreadSafeFlag()  # set by the interrupt on every change
        self.pin.irq(lambda _: self._edge.set(), Pin.IRQ_FALLING | Pin.IRQ_RISING)

    def is_down(self):
        """Raw (not debounced) reading: is the button pressed right now?"""
        return (self.pin.value() == 0) == config.BUTTONS_ACTIVE_LOW

    def start(self):
        return asyncio.create_task(self._run())

    def _say(self, what):
        log("button %s: %s" % (self.name, what))

    async def _settle(self):
        """Wait until the pin has stopped bouncing; return whether it is down."""
        while True:
            try:
                await asyncio.wait_for_ms(self._edge.wait(), config.DEBOUNCE_MS)
            except asyncio.TimeoutError:
                return self.is_down()  # quiet for DEBOUNCE_MS: this is the real state

    async def _released_within(self, ms):
        """True if the button is let go within ms, False if still down after it."""
        deadline = time.ticks_add(time.ticks_ms(), ms)
        while True:
            left = time.ticks_diff(deadline, time.ticks_ms())
            if left <= 0:
                return False
            try:
                await asyncio.wait_for_ms(self._edge.wait(), left)
            except asyncio.TimeoutError:
                return False
            if not await self._settle():
                return True

    async def _run(self):
        if self.is_down():  # already pressed at start: wait for it to be let go first
            while await self._settle():
                await self._edge.wait()

        while True:
            await self._edge.wait()  # sleeps until the pin changes
            if not await self._settle():
                continue  # just noise

            self.pressed = True
            self._say("pressed")
            self.publish("press")

            if await self._released_within(config.HOLD_MS):
                self._say("clicked")
                self.publish("click")
            else:
                self.held = True
                self._say("held")
                self.publish("hold")
                last = time.ticks_ms()
                while not await self._released_within(config.TICK_MS):
                    now = time.ticks_ms()
                    self.publish("holding", time.ticks_diff(now, last))
                    last = now
                self.held = False
                self._say("released after hold")
                self.publish("hold_end")

            self.pressed = False
            self.publish("release")
