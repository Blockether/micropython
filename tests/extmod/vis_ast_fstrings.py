# requires: vis-profile

import ast


# A closing parenthesis must not end the field parser's implicit parentheses.
for source in ('f"{x)(y}"', 'f"{x) + (y!s}"', 'f"{x:{w)(z}}"'):
    try:
        ast.parse(source, mode="eval")
    except SyntaxError:
        pass
    else:
        raise AssertionError(source)

field = ast.parse('f"{(x) + (y)!s:{(w)}}"', mode="eval").body.values[0]
assert field.value.left.id == "x" and field.value.right.id == "y"
assert field.format_spec.values[0].value.id == "w"
print("ok")
