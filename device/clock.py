# Wall-clock time: set from the internet (NTP), shown in local time.
#
# The board's clock counts UTC. Local time is UTC plus config.UTC_OFFSET_H,
# plus one hour of summer time between the last Sundays of March and October
# (the EU rule) when config.EU_DST is set.

import time

import asyncio
import ntptime

import config
from log import log

_synced = False


def synced():
    """True once the clock has been set from the internet."""
    return _synced


def now():
    """Seconds since the epoch, UTC."""
    return time.time()


def sync():
    global _synced
    try:
        ntptime.host = config.NTP_HOST
        ntptime.settime()
    except Exception as e:
        log("clock: NTP sync failed: %r" % e)
        return False
    _synced = True
    log("clock: synced, local time %s" % fmt(now()))
    return True


async def keep_synced():
    """Set the clock now and every few hours; retry every 10 s until it works."""
    while True:
        await asyncio.sleep(config.NTP_RESYNC_H * 3600 if sync() else 10)


# --- time zone ----------------------------------------------------------------


def _summer_time_switch(year, month):
    """UTC moment of the EU switch in month: last Sunday of it, 01:00 UTC."""
    t = time.mktime((year, month, 31, 1, 0, 0, 0, 0))  # March and October have 31 days
    weekday = time.gmtime(t)[6]  # Monday 0 .. Sunday 6
    return t - (weekday + 1) % 7 * 86400


def offset(utc):
    """Seconds local time is ahead of UTC at the moment utc."""
    off = int(config.UTC_OFFSET_H * 3600)
    if config.EU_DST:
        year = time.gmtime(utc)[0]
        if _summer_time_switch(year, 3) <= utc < _summer_time_switch(year, 10):
            off += 3600
    return off


def local(utc):
    """utc as local time, still in seconds since the epoch."""
    return utc + offset(utc)


def fmt(utc):
    t = time.gmtime(local(utc))
    return "%04d-%02d-%02d %02d:%02d:%02d" % t[:6]


def next_time_of_day(hour, minute, second=0):
    """UTC moment of the next local hour:minute:second that is still ahead."""
    t = time.gmtime(local(now()))
    midnight = time.mktime((t[0], t[1], t[2], 0, 0, 0, 0, 0))  # today, local
    for day in range(3):
        target_local = midnight + day * 86400 + hour * 3600 + minute * 60 + second
        # the offset of the target itself, so it holds across a summer time switch
        utc = target_local - offset(target_local - int(config.UTC_OFFSET_H * 3600))
        if utc > now():
            return utc
    raise ValueError("no such time ahead")
