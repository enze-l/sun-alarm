# Hardware configuration: which GPIO does what, and how it is wired.
# Change things here instead of in the code.

# --- Pins -------------------------------------------------------------------
PIN_BUTTON_DOWN = 3  # left button: darker
PIN_BUTTON_TOGGLE = 7  # middle button: on/off
PIN_BUTTON_UP = 11  # right button: brighter
PIN_STRIP = 21  # gate of the LR7843 MOSFET driving the LED strip
PIN_STATUS_LED = 15  # S2 Mini onboard LED, shows whether the light is on

# --- Button wiring ----------------------------------------------------------
# True:  button connects the pin to GND when pressed (internal pull-up used)
# False: button connects the pin to 3.3V when pressed (internal pull-down used)
BUTTONS_ACTIVE_LOW = True

# --- Button timing ----------------------------------------------------------
DEBOUNCE_MS = 30  # a button must read the same this long to count
HOLD_MS = 500  # pressed this long counts as "held"

# --- LED strip --------------------------------------------------------------
# PWM frequency. Lower = fainter lowest glow (the module needs a minimum pulse
# length, so its faintest light is that pulse x the frequency), but below
# ~200 Hz flicker can become visible. Was 1000.
PWM_FREQ = 300  # Hz
STEP_PERCENT = 5  # one press of up/down (0.1 = 1000 levels, for diagnosing)
# Speed of every fade: holding up/down, a 5 % step, the middle button on/off.
# 0 to 100 % in 7.5 s, so a 5 % step takes about 0.4 s.
RAMP_PERCENT_PER_S = 40 / 3
GAMMA = 2.2  # makes equal steps look equally bright to the eye
# Pulse length of the faintest glow; all brightness above off starts here.
# Picked by hand on the strip as 6.4 us, which the old 13-bit PWM rounded to
# 6.1 us (15 steps), so 6.1 is the glow that was chosen. The module doesn't
# switch on at all below about 2-4 us.
# Too low: a dark pause at the start of a fade. Too high: a pop when it starts.
MIN_PULSE_US = 6.1
START_PERCENT = 50  # brightness the first time the light is turned on

# --- Timing -----------------------------------------------------------------
TICK_MS = 10  # how often a fade or a held button updates; idle, nothing runs

# --- HTTP API ---------------------------------------------------------------
HTTP_PORT = 80  # http://daylight-alarm.local/

# --- Clock and alarm --------------------------------------------------------
NTP_HOST = "pool.ntp.org"
NTP_RESYNC_H = 6  # set the clock from the internet again this often
UTC_OFFSET_H = 1  # local standard time vs UTC (Central Europe: 1)
EU_DST = True  # add an hour of summer time, last Sunday of March to October
SUNRISE_MINUTES = 30  # the light starts brightening this long before the alarm
