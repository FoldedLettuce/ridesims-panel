import os

# tests must never register the browser helper in the real home folder
os.environ.setdefault("RIDESIMS_NO_HOST_INSTALL", "1")
