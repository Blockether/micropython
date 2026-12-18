# The generated C parser for ast.parse; extmod/vis/ast_parser.py falls back
# to its Python rules where a port leaves this module out.
SRC_USERMOD += $(USERMOD_DIR)/ast_parser.c
# ast_tokens.tokenize in C (_vis_tokens).
SRC_USERMOD += $(USERMOD_DIR)/tokens.c
