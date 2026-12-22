"""PyInstaller entry point. A browser starting the sim-link host runs the relay instead of the app."""
import sys

from ridesims_panel.nmhost import is_host_launch

if is_host_launch(sys.argv):
    from ridesims_panel.nmhost import relay_main
    sys.exit(relay_main())

from ridesims_panel.app import main

sys.exit(main())
