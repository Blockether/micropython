# requires: vis-profile
# XID checks apply to source spelling, before normalization.
for raw, key in (
    ("K", "K"),
    ("𝒳", "X"),
    ("é", "é"),
    ("ﬃ", "ffi"),
    ("ạ́", "ạ́"),
    ("각", "각"),
    ("각", "각"),
    ("Ａ０", "A0"),
    ("ｉｆ", "if"),
    ("x·y", "x·y"),
    ("_١", "_١"),
):
    scope = {}
    exec(raw + " = '" + raw + "'", scope)
    print(scope.get(key) == raw)

for raw in ("́e", "١a", "x²", "x😀", "x‍y", "＿a", "a b"):
    try:
        exec(raw + " = 1", {})
        print(False)
    except SyntaxError:
        print(True)
