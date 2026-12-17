# requires: vis-profile

import ast


source = "K = 𝒳.e\u0301(K='K')"
stmt = ast.parse(source).body[0]
target = stmt.targets[0]
assert target.id == "K"
assert (target.col_offset, target.end_col_offset) == (0, 3)
call = stmt.value
assert (call.func.value.id, call.func.attr) == ("X", "é")
assert ast.get_source_segment(source, call.func) == "𝒳.e\u0301"
assert (call.keywords[0].arg, call.keywords[0].value.value) == ("K", "K")

# Only the original spelling determines whether a token is a keyword.
items = ast.parse("ｉｆ, Ｔｒｕｅ, K, K", mode="eval").body.elts
assert [item.id for item in items] == ["if", "True", "K", "K"]
text, field = ast.parse('f"{K=}"', mode="eval").body.values
assert text.value == "K=" and field.value.id == "K"

imp, fn = ast.parse("from K.𝒳 import e\u0301 as K\ndef 𝒳(K): return K").body
assert (imp.module, imp.names[0].name, imp.names[0].asname) == ("K.X", "é", "K")
assert (fn.name, fn.args.args[0].arg, fn.body[0].value.id) == ("X", "K", "K")
print("ok")
