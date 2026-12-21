"""Screen awareness — what a person's screen shows, and what the Screen Assistant
fills into it.

DERIVED FROM CRADLE-DECISIONS.md #99 and #100. The Assistant panel sends the
current screen with each message (``description``); the Screen Assistant fills the
open form through the ``fill_form`` runtime tool, which checks each field against
the form, records the fill and sends it to the screen as a ``fill`` event
(``fills``). The person checks it and saves it as themselves.
"""
