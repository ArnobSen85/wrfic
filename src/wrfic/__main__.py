"""Lets the tool also run as `python3 -m wrfic`."""
import sys

from .cli import main

sys.exit(main())
