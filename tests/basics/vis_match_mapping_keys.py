# requires: vis-profile
# Literal duplicates must fail even when the match statement never runs.
for keys in (
    "'x': _, 'x': _",
    "b'x': _, b'x': _",
    "None: _, None: _",
    "1: _, True: _",
    "False: _, -0.0: _",
    "-2: _, -2.0: _",
    "1.0: _, K.x: _, 1: _, **rest",
    "'x': _, b'x': _, None: _, False: _, 1: _",
    "9007199254740993: _, 9007199254740992.0: _",
    "K.x: _, K.x: _",
):
    try:
        exec("def f(x):\n    match x:\n        case {" + keys + "}: pass\n")
    except SyntaxError:
        print("SyntaxError")
    else:
        print("compiled")
