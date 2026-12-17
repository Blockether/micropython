# requires: vis-profile

from dataclasses import dataclass, field, fields
from types import MappingProxyType

metadata = {}


@dataclass
class Row:
    value: int = field(metadata=metadata)
    label: str = ""


value, label = fields(Row)
metadata["unit"] = "ms"
print(isinstance(value.metadata, MappingProxyType), value.metadata["unit"], len(label.metadata))
try:
    value.metadata["unit"] = "s"
except TypeError:
    print("read-only")
