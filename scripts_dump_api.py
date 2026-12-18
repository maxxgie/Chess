import ast, pathlib, sys

files = sys.argv[1:]
for f in files:
    tree = ast.parse(pathlib.Path(f).read_text(encoding="utf-8"))
    print("====", f)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            print("  def", node.name, ast.unparse(node.args))
        elif isinstance(node, ast.ClassDef):
            print("  class", node.name)
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    print("     .", sub.name, ast.unparse(sub.args))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    print("  var", t.id)
