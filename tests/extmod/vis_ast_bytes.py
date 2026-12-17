# requires: vis-profile

import ast


def reject(source):
    try:
        ast.parse(source)
    except SyntaxError:
        return
    raise AssertionError(source)


bom = b"\xef\xbb\xbf"
utf8 = b"x = '\xc3\xa9'"
latin = b"x = '\xe9'"
for prefix in (bom, bom + b"# coding: UTF_8\n", b"# coding: utf-8-sig\n", b"# coding: u8\n"):
    stmt = ast.parse(prefix + utf8).body[0]
    assert stmt.value.value == "é" and stmt.col_offset == 0

for name in (b"latin1", b"LATIN-1", b"iso_8859_1", b"iso8859-1", b"cp819", b"L1"):
    source = b"#!/usr/bin/python\r\n  # -*- coding=\t" + name + b" -*-\r\n" + latin
    stmt = ast.parse(bytearray(source)).body[0]
    assert stmt.value.value == "é" and (stmt.lineno, stmt.end_col_offset) == (3, 8)

assert ast.parse(b"\n# encoding: latin-1\n" + utf8).body[0].value.value == "Ã©"
assert ast.parse(bom + b"'ok'", mode="eval").body.value == "ok"
for name in (b"latin-1", b"utf8", b"unknown"):
    reject(bom + b"# coding: " + name + b"\nx = 1")
assert ast.parse(b"# coding: latin1\r" + latin).body[0].value.value == "é"
reject(b"# coding: unknown\nx = 1")
reject(b"# coding: ascii\n" + utf8)
for invalid in (
    b"\x80",
    b"\xff",
    b"\xc0\xaf",
    b"\xe0\x80\x80",
    b"\xed\xa0\x80",
    b"\xf0\x80\x80\x80",
    b"\xf4\x90\x80\x80",
    b"\xf5\x80\x80\x80",
    b"\xc3",
):
    reject(b"x = '" + invalid + b"'")

for prefix in (b"x = 1  ", b"x = 1\n", b"\n\n", b"# coding: utf8\n"):
    ast.parse(prefix + b"# coding: unknown\nx = 2")
ast.parse("# coding: unknown\nx = 'é'")
print("ok")
