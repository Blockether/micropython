# requires: vis-profile

import sys
import vis_import_pkg

# The first import and the parent attribute must both see the replacement.
name = "vis_import_pkg.child"
print(__import__(name, globals(), locals(), ("x",)) is sys, vis_import_pkg.child is sys)
del sys.modules[name]
del vis_import_pkg.child

# A star import must also find a child not yet loaded by the package.
from vis_import_pkg import *

print(child is sys, vis_import_pkg.child is sys)

vis_import_pkg.__all__ = ("broken",)
try:
    from vis_import_pkg import *
except ImportError as exc:
    print(str(exc))
