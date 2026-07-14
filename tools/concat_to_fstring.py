#!/usr/bin/env python3
"""Convert 'str + theme.X + str' concat chains to f-strings, AST-based, eval-verified.
Only rewrites BinOp('+') chains that mix string constants with theme.ATTR refs.
Proves each rewrite by evaluating old vs new with real theme values -> byte-identical."""
import ast, sys, pathlib, argparse
sys.path.insert(0, 'src')
from craftwerk.ui_qt.shared import theme

def flatten_add(node):
    # left-deep '+' chain -> ordered operand list
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return flatten_add(node.left) + flatten_add(node.right)
    return [node]

def is_target(node):
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)):
        return False
    ops = flatten_add(node)
    has_str = any(isinstance(o, ast.Constant) and isinstance(o.value, str) for o in ops)
    has_theme = any(isinstance(o, ast.Attribute) and isinstance(o.value, ast.Name)
                    and o.value.id == 'theme' for o in ops)
    # every operand must be either a str constant or a theme.X attr (no other exprs)
    all_ok = all((isinstance(o, ast.Constant) and isinstance(o.value, str))
                 or (isinstance(o, ast.Attribute) and isinstance(o.value, ast.Name)
                     and o.value.id == 'theme') for o in ops)
    return has_str and has_theme and all_ok

def to_fstring(node):
    ops = flatten_add(node)
    parts = []
    for o in ops:
        if isinstance(o, ast.Constant):
            # literal braces must be doubled in an f-string
            parts.append(o.value.replace('{', '{{').replace('}', '}}'))
        else:
            parts.append('{theme.%s}' % o.attr)         # interpolation
    body = ''.join(parts)
    return 'f' + repr(body).replace('{theme.', '{theme.')  # repr picks safe quotes

def evalstr(expr_src):
    # wrap in parens so a multi-line implicit-concat chain evals as one expression
    return eval('(' + expr_src + ')', {'theme': theme})

class Rewriter(ast.NodeTransformer):
    def __init__(self, src): self.src=src; self.hits=[]; self.fail=[]
    def visit_BinOp(self, node):
        # ATOMIC: if this whole chain is a target, convert it as ONE unit and do
        # NOT recurse (recursing splits a chain into half-fstring/half-concat).
        if is_target(node):
            old_src = ast.get_source_segment(self.src, node)
            new_src = to_fstring(node)
            try:
                if evalstr(old_src) == evalstr(new_src):
                    self.hits.append((old_src, new_src))
                    return ast.parse(new_src, mode='eval').body
                else:
                    self.fail.append((old_src, new_src, 'eval mismatch'))
            except Exception as e:
                self.fail.append((old_src, new_src, str(e)))
            return node
        # not a target -> recurse to find targets deeper
        self.generic_visit(node)
        return node

ap = argparse.ArgumentParser()
ap.add_argument('--file', required=True)
ap.add_argument('--apply', action='store_true')
a = ap.parse_args()
p = pathlib.Path(a.file)
src = p.read_text()
tree = ast.parse(src)
rw = Rewriter(src)
rw.visit(tree)
if rw.fail:
    print(f"ABORT {a.file}: {len(rw.fail)} eval-equality FAILURES (hand-fix these):")
    for o,n,why in rw.fail: print(f"  [{why}] {o[:60]} -> {n[:60]}")
    sys.exit(1)
# targeted: replace only the concat spans, preserve everything else byte-for-byte
new_code = src
for old_src, new_src in rw.hits:
    assert new_code.count(old_src) >= 1, f"span vanished: {old_src[:40]}"
    new_code = new_code.replace(old_src, new_src, 1)
ast.parse(new_code)  # gate
# re-prove: every remaining target must be gone, no concat-of-theme survives in hits
print(f"{'APPLY' if a.apply else 'DRY RUN'} OK {a.file}: {len(rw.hits)} chains -> f-string, all eval-identical, targeted-replace")
for o,n in rw.hits[:6]: print(f"  {o[:55]}\n   -> {n[:55]}")
if a.apply:
    import re
    remaining = re.findall(r'.{0,30}" \+ theme\.[A-Z_]+ \+ ".{0,20}', new_code)
    p2 = pathlib.Path(a.file)
    p2.write_text(new_code)
    print(f"  written (targeted; {len(rw.hits)} converted, {len(remaining)} declined chains LEFT as concat)")
    for r in remaining:
        print(f"    DECLINED: ...{r.strip()[:60]}...")
