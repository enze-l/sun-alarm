# Finer PWM than machine.PWM, for smooth fades near the faintest glow.
#
# machine.PWM on the ESP32-S2 runs the LEDC timer at 13 bits (8192 steps),
# so near the strip's faintest glow (~15 steps) every step is a visible jump.
# The hardware can do better, and this writes its registers directly:
#   - the timer at 14 bits, the most the ESP32-S2 has (2x finer), and
#   - duty values with the 4 fractional bits the LEDC duty register has: the
#     hardware adds one step to frac/16 of the periods, spread evenly over a
#     16-period cycle (16x finer on average).
# Every write restarts that cycle, and the extra steps only come as it runs:
# rewritten every few periods, a fraction is lost partly or wholly (measured).
# So write() doesn't rewrite an unchanged value, and passes changes smaller
# than one whole step on only once a full cycle has played out. Call it
# again while pending() is True so the last value still gets written.
# Duty here runs 0..FinePWM.MAX = 2**18. machine.PWM still sets the pin up;
# if the registers don't look as expected, this falls back to duty_u16.
#
# Register layout from the ESP32-S2 Technical Reference Manual (LED PWM).

import time

import machine
from machine import PWM, Pin

from log import log

LEDC = 0x3F419000  # LEDC registers
LEDC_CONF = LEDC + 0xD0  # bit 0: timers run from the 80 MHz APB clock
GPIO_OUT_SEL = 0x3F404000 + 0x554  # GPIO_FUNCn_OUT_SEL_CFG, 4 bytes per pin
LEDC_SIG_OUT0 = 79  # GPIO matrix signal of LEDC channel 0
APB_HZ = 80_000_000
RES_BITS = 14
FRAC_BITS = 4


class FinePWM:
    MAX = 1 << (RES_BITS + FRAC_BITS)  # duty for always on

    def __init__(self, pin, freq):
        self.pwm = PWM(Pin(pin), freq=freq, duty_u16=0)
        self.fine = False
        self._want = 0  # duty asked for
        self._written = 0  # duty in the hardware
        self._written_at = time.ticks_ms()
        self._cycle_ms = (16 * 1000 + freq - 1) // freq  # one dither cycle, rounded up
        try:
            self._setup(pin, freq)
        except Exception as e:
            log("finepwm: falling back to machine.PWM (%s)" % e)

    def _setup(self, pin, freq):
        ch = (machine.mem32[GPIO_OUT_SEL + 4 * pin] & 0x1FF) - LEDC_SIG_OUT0
        if not 0 <= ch < 8:
            raise ValueError("pin %d isn't driven by an LEDC channel" % pin)
        if not machine.mem32[LEDC_CONF] & 1:
            raise ValueError("LEDC isn't clocked from APB")
        self._conf0 = LEDC + 0x14 * ch
        self._duty = self._conf0 + 0x8
        self._conf1 = self._conf0 + 0xC
        timer = machine.mem32[self._conf0] & 0x3
        timer_conf = LEDC + 0xA0 + 8 * timer

        # clock divider, fixed point with 8 fractional bits, 10 integer bits
        div = round(APB_HZ * 256 / (freq * (1 << RES_BITS)))
        if not 256 <= div < 1 << 18:
            raise ValueError("can't reach %d Hz at %d bits" % (freq, RES_BITS))
        # duty_res [3:0], clk_div [21:4], low_speed_update (latch) bit 25
        machine.mem32[timer_conf] = RES_BITS | div << 4 | 1 << 25
        self.fine = True
        self._set(0)
        log("finepwm: channel %d, timer %d, %d bits + %d fractional, %.1f Hz" % (
            ch, timer, RES_BITS, FRAC_BITS, APB_HZ * 256 / div / (1 << RES_BITS)))

    def pending(self):
        """True while the last duty asked for isn't in the hardware yet."""
        return self._want != self._written

    def write(self, duty):
        """Ask for a duty, 0..MAX. It may be held back; see the top of the file."""
        self._want = max(0, min(self.MAX, int(duty)))
        if self._want == self._written:
            return
        now = time.ticks_ms()
        small = abs(self._want - self._written) < 1 << FRAC_BITS
        if small and self._want and time.ticks_diff(now, self._written_at) < self._cycle_ms:
            return  # let the running dither cycle finish first
        self._written, self._written_at = self._want, now
        self._set(self._want)

    def _set(self, duty):
        if not self.fine:
            self.pwm.duty_u16(duty * 65535 // self.MAX)
            return
        # The full count (2**14 steps) overflows in the hardware and gives a
        # constant low, i.e. off. Dithering adds a step to some periods, so any
        # fraction on top of 2**14 - 1 steps reaches it too: those periods go
        # off and the light strobes. 2**14 - 1 whole steps, no fraction, is
        # 99.994 %: as good as always on.
        machine.mem32[self._duty] = min(duty, self.MAX - (1 << FRAC_BITS))
        # duty_start bit 31, duty_inc bit 30, duty_num 1 [29:20], duty_cycle 1 [19:10]:
        # take the new duty as is, no hardware fade
        machine.mem32[self._conf1] = 1 << 31 | 1 << 30 | 1 << 20 | 1 << 10
        machine.mem32[self._conf0] |= 1 << 4  # low_speed_update: latch it
