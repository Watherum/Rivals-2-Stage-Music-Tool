"""Opens the kit ini for a cook: comments the DirectoriesToNeverCook lines that cover the given packages. cook_core.py restores the ini afterwards."""
import sys, re
ini, pkfile = sys.argv[1], sys.argv[2]
pkgs = open(pkfile).read().split("+")
d = open(ini, "rb").read(); lines = d.split(b"\r\n"); n = 0
for i, l in enumerate(lines):
    m = re.match(rb'\+DirectoriesToNeverCook=\(Path="([^"]+)"\)', l)
    if m and any(p.startswith(m.group(1).decode() + "/") for p in pkgs):
        lines[i] = b";" + l; n += 1
    if l == b"bShareMaterialShaderCode=True": lines[i] = b"bShareMaterialShaderCode=False"; print("shader code inline")
open(ini, "wb").write(b"\r\n".join(lines)); print("commented", n)
