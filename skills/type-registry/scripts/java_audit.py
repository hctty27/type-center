"""Read-only scanner for simple Java integer constants, not a Java parser."""
import re

DECLARATION = re.compile(
    r"\b(?:static\s+final|final\s+static)\s+(?:int|long)\s+([A-Za-z_$][\w$]*)\s*=\s*([^;]+);"
)
LITERAL = re.compile(r"[+-]?(?:0|[1-9][0-9_]*)(?:[lL])?")


def scan_constants(source):
    # Remove comments and string/character literals without treating comment
    # markers inside quoted strings as comments.
    source = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: " " * len(match.group()), source)
    entries, skipped = [], []
    for symbol, expression in DECLARATION.findall(source):
        expression = expression.strip()
        if not LITERAL.fullmatch(expression):
            skipped.append({"symbol": symbol, "expression": expression, "reason": "unsupported Java expression"})
            continue
        value = int(expression.rstrip("lL").replace("_", ""))
        if not -(2**63) <= value < 2**63:
            skipped.append({"symbol": symbol, "reason": "outside signed 64-bit range"})
            continue
        entries.append((symbol, value))
    return entries, skipped
