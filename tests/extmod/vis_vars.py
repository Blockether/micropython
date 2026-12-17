# requires: vis-profile

import sys
from dataclasses import dataclass
from typing import Annotated, get_args


@dataclass
class Row:
    __annotations__ = {"value": Annotated[int, "unit"]}


print(vars() is locals(), vars(sys)["version"] == sys.version)
print(get_args(vars(Row)["__annotations__"]["value"])[1])
print(vars(Row(42))["value"])
try:
    vars(1)
except TypeError:
    print("no namespace")
