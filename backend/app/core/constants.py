"""Tunable constants of the backend that are not settings (registro de chamadas, D8, D10)."""

# A step is "mechanical" when it only called these tools and wrote little text: the kind of step a
# script could do instead of the model. Initial values, to be calibrated with real calls.
MECHANICAL_TOOLS = frozenset({"Read", "Bash", "Edit"})
MECHANICAL_MAX_TEXT_CHARS = 200
