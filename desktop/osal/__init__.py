"""Only load native bindings for the running system."""
import sys

if sys.platform == "win32":
    from . import win as backend
elif sys.platform == "darwin":
    from . import mac as backend
elif sys.platform.startswith("linux"):
    from . import linux as backend
else:
    raise OSError(f"Unsupported platform: {sys.platform}")
