# The wake-up alarm: a sunrise that ends at full brightness at the set time.
#
# config.SUNRISE_MINUTES before the alarm the light starts to brighten,
# from where it is (usually off) to 100 % exactly at the alarm time. If the
# alarm is set closer than that, the sunrise starts right away and is shorter.
# The alarm rings once, then clears itself. Pressing a button (or changing the
# light over HTTP) during the sunrise stops it and leaves the light to you.
#
# The alarm is kept in alarm.txt, so it survives a reboot.

import os
import time

import asyncio

import clock
import config
from log import log

FILE = "alarm.txt"


class Alarm:
    def __init__(self, light):
        self.light = light
        self.at = None  # UTC moment of full brightness, or None
        self.ramping = False
        self._ramp_start = 0  # time.ticks_ms() when the sunrise began
        self._ramp_ms = 0  # how long it lasts
        self._ramp_from = 0.0
        self._changed = asyncio.Event()  # wakes the task when the alarm changes
        try:
            with open(FILE) as f:
                self.at = int(f.read())
        except (OSError, ValueError):
            pass

    def sunrise_start(self):
        return self.at - config.SUNRISE_MINUTES * 60

    def set(self, at):
        self.at = at
        self.ramping = False
        with open(FILE, "w") as f:
            f.write(str(at))
        self._changed.set()
        log("alarm: set for %s, sunrise from %s" % (clock.fmt(at), clock.fmt(self.sunrise_start())))

    def cancel(self, why="cancelled"):
        if self.at is None:
            return
        self.at = None
        self.ramping = False
        try:
            os.remove(FILE)
        except OSError:
            pass
        self._changed.set()
        log("alarm: " + why)

    def interrupt(self, *_):
        """Someone changed the light by hand: a running sunrise stops."""
        if self.ramping:
            self.cancel("sunrise stopped by hand")

    def state(self):
        if self.at is None:
            return {"set": False}
        return {
            "set": True,
            "time": clock.fmt(self.at),
            "sunrise_start": clock.fmt(self.sunrise_start()),
            "ramping": self.ramping,
        }

    def start(self):
        return asyncio.create_task(self._run())

    async def _sleep(self, seconds):
        """Sleep, but wake early if the alarm is set or cancelled."""
        self._changed.clear()
        try:
            await asyncio.wait_for(self._changed.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def _run(self):
        while True:
            if self.at is None:
                await self._sleep(3600)
                continue
            if not clock.synced():  # alarm from alarm.txt, but no time yet
                await self._sleep(10)
                continue

            now = clock.now()
            if now >= self.at + 3600 and not self.ramping:
                self.cancel("missed (board was off), dropped")
                continue
            if now < self.sunrise_start():
                await self._sleep(min(self.sunrise_start() - now, 60))
                continue

            if not self.ramping:
                self.ramping = True
                self._ramp_start = time.ticks_ms()
                self._ramp_ms = max(0, self.at - now) * 1000
                self._ramp_from = self.light.brightness()
                log("alarm: sunrise begins, %d s to full brightness" % (self._ramp_ms // 1000))

            # A new brightness every tick, timed in ms: the light rises
            # continuously instead of in steps.
            elapsed = time.ticks_diff(time.ticks_ms(), self._ramp_start)
            done = 1 if elapsed >= self._ramp_ms else elapsed / self._ramp_ms
            self.light.set_level(self._ramp_from + (100 - self._ramp_from) * done)
            if done >= 1:
                self.cancel("rang, light at full brightness")
                continue
            await self._sleep(config.TICK_MS / 1000)
