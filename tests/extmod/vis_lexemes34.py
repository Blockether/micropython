# requires: vis-profile

import ast


def reject(source):
    try:
        ast.parse(source)
    except SyntaxError:
        return
    raise AssertionError(source[:60])


# Replacement expressions can reuse quotes. Format spec text cannot.
for spec in ('"', 'a"b', '\\\\"', '{n:"}'):
    reject('f"{x:' + spec + '}"')
reject('f"""{x:"""}"""')
for spec in ("'", '\\"', '{x["key"]}', '{n:\\"}'):
    ast.parse('f"{x:' + spec + '}"')
ast.parse('f"""{x:""}"""')

# Python's default decimal integer limit counts digits, not separators.
reject("1" * 4301)
reject("1" + "_0" * 4300)
ast.parse("1" + "_0" * 4299)
ast.parse("0" * 4301)
ast.parse("0x" + "1" * 4301)
ast.parse("1" * 4301 + ".0")
print("ok")
