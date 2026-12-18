// requires: vis-profile
// Test that ast.parse runs on the C parser and tokenizer (_vis_pegen,
// _vis_tokens).

const mp = await (await import(process.argv[2])).loadMicroPython();

mp.runPython(`
import ast, ast_parser, ast_tokens, _vis_pegen, _vis_tokens

print(ast_parser._run is _vis_pegen.run)
print(ast_tokens._native is _vis_tokens.tokenize)
print(ast.dump(ast.parse("f(x, *y)", mode="eval")))
`);
