# requires: vis-profile

from typing import (
    Annotated,
    Generic,
    Literal,
    NamedTuple,
    Optional,
    TypeVar,
    TypedDict,
    Union,
    get_args,
    get_origin,
    get_overloads,
    get_type_hints,
    overload,
)


T = TypeVar("T", bound=str, covariant=True)
assert T.__bound__ is str and T.__covariant__


class Box(Generic[T]):
    value: Annotated[str, "a=#("]


class Message(TypedDict):
    body: str


class Options(TypedDict, total=False):
    value: int


assert Options.__total__ is False and Message.__total__ is True
assert Options() == {}


class Bound(NamedTuple):
    key: str
    limit: int = 3


assert Bound("x") == ("x", 3) and Bound("y", limit=4).limit == 4
assert type(Message(body="x")) is dict
assert get_type_hints(Box)["value"] is str
hint = get_type_hints(Box, include_extras=True)["value"]
assert get_origin(hint) is Annotated and get_args(hint) == (str, "a=#(")
assert get_origin(Optional[int]) is Union and get_args(Optional[int]) == (int, type(None))
assert get_args(Literal["a", "b"]) == ("a", "b")


@overload
def convert(x: str) -> str: ...


@overload
def convert(x: int) -> int: ...


def convert(x):
    return x


assert len(get_overloads(convert)) == 2
print("ok")
