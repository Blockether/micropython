# requires: vis-profile

class Matrix:
    def __matmul__(self, other):
        return "forward"

    def __rmatmul__(self, other):
        return "base reverse"


class Child(Matrix):
    def __rmatmul__(self, other):
        return "child reverse"


class Inherited(Matrix):
    pass


class Mutable(Matrix):
    def __imatmul__(self, other):
        print("in-place")
        return self


class Declines(Matrix):
    def __imatmul__(self, other):
        print("declined in-place")
        return NotImplemented

    def __rmatmul__(self, other):
        print("declined reverse")
        return NotImplemented


class BothDecline(Declines):
    def __matmul__(self, other):
        print("declined forward")
        return NotImplemented


class Reject(BothDecline):
    def __rmatmul__(self, other):
        print("rejected")
        return NotImplemented


x = original = Mutable()
x @= Matrix()
print(x is original)
x = Declines()
x @= Matrix()
print(x)
x = Matrix()
x @= Child()
print(x)
print(Matrix() @ Child())
print(Matrix() @ Inherited())
print(Matrix() @ Declines())
print(BothDecline() @ Matrix())
for rhs in (BothDecline(), Reject()):
    try:
        BothDecline() @ rhs
    except TypeError:
        print("unsupported")


class Row(list):
    def __matmul__(self, other):
        return "row forward"


row = Row()
row @= Matrix()
print(row)
