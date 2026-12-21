# Publish/subscribe: an object announces named events, others subscribe to them.
#
#   button.subscribe("click", light.toggle)
#   ...
#   self.publish("click")      # calls light.toggle()

import sys


class Publisher:
    EVENTS = ()  # the event names a subclass can publish

    def __init__(self):
        self._subscribers = {event: [] for event in self.EVENTS}

    def subscribe(self, event, handler):
        """Call handler(*args) every time event is published."""
        if event not in self._subscribers:
            raise ValueError("unknown event %r, expected one of %s" % (event, ", ".join(self.EVENTS)))
        self._subscribers[event].append(handler)
        return handler

    def unsubscribe(self, event, handler):
        self._subscribers[event].remove(handler)

    def publish(self, event, *args):
        for handler in self._subscribers[event]:
            try:
                handler(*args)
            except Exception as e:  # one broken handler must not stop the publisher
                print("handler for %r failed:" % event)
                sys.print_exception(e)
