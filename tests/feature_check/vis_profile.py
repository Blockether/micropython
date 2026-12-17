# Check whether the Vis language profile and its Python modules are built in.
import sys

try:
    print("vis" if sys._vis_profile else "no")
except AttributeError:
    print("no")
