import sys

from .nmhost import is_host_launch

if is_host_launch(sys.argv):
    from .nmhost import relay_main
    sys.exit(relay_main())

from .app import main

sys.exit(main())
