"""Make pybind11 signatures readable in the autodoc output.

pybind11 spells out every type in full, e.g.
``typing.Annotated[numpy.typing.ArrayLike, numpy.float64, "[7, 1]"]``, prints
Eigen default arguments as multi-line numpy array literals and documents
overloads as a numbered list inside the docstring. This extension shortens
the types, replaces array defaults with ``...`` and turns each overload into
its own signature line, with the overload docstrings as plain paragraphs.
"""

import re

import sphinx

OVERLOAD_HEADER = "Overloaded function."
OVERLOAD_SIGNATURE = re.compile(r"^(\d+)\. (\w+)(\(.*\))(?: -> (.+))?$")

# Applied in order to signature strings.
TYPE_REWRITES = [
    (
        re.compile(r"\b(?:typing\.)?SupportsFloat \| (?:typing\.)?SupportsIndex\b"),
        "float",
    ),
    (re.compile(r"\b(?:typing\.)?SupportsInt \| (?:typing\.)?SupportsIndex\b"), "int"),
    # Annotated[numpy.typing.ArrayLike, numpy.float64, "[7, 1]"] -> ArrayLike[7]
    (
        re.compile(
            r"""(?:typing\.)?Annotated\[(?:numpy\.typing\.)?(ArrayLike|NDArray)"""
            r"""(?:\[numpy\.float64\])?, (?:numpy\.float64, )?['"]\[(\w+), 1\]['"]\]"""
        ),
        r"\1[\2]",
    ),
    # Annotated[numpy.typing.ArrayLike, numpy.float64, "[6, 6]"] -> ArrayLike[6, 6]
    (
        re.compile(
            r"""(?:typing\.)?Annotated\[(?:numpy\.typing\.)?(ArrayLike|NDArray)"""
            r"""(?:\[numpy\.float64\])?, (?:numpy\.float64, )?['"]\[(\w+), (\w+)\]['"]\]"""
        ),
        r"\1[\2, \3]",
    ),
    # Annotated[Sequence[float], "FixedSize(16)"] -> Sequence[float][16], same for list
    (
        re.compile(
            r"""(?:typing\.)?Annotated\[((?:collections\.abc\.)?(?:Sequence|list)\[\w+\]), """
            r"""['"]FixedSize\((\d+)\)['"]\]"""
        ),
        r"\1[\2]",
    ),
    (re.compile(r"\b(?:typing|collections\.abc|numpy\.typing|panda_py\._core)\."), ""),
    (re.compile(r"\bpanda_py\.libfranka\."), "libfranka."),
    # <RealtimeConfig.kIgnore: 1> -> RealtimeConfig.kIgnore
    (re.compile(r"<([\w.]+): -?\d+>"), r"\1"),
]


def _replace_array_defaults(signature):
    """Replaces ``array([...])`` default values with ``...``."""
    out = []
    i = 0
    while True:
        start = signature.find("array(", i)
        if start < 0:
            out.append(signature[i:])
            return "".join(out)
        out.append(signature[i:start] + "...")
        depth = 0
        for j in range(start + len("array"), len(signature)):
            depth += {"(": 1, ")": -1}.get(signature[j], 0)
            if depth == 0:
                break
        i = j + 1


def _drop_self(args):
    return re.sub(r"^\(self(?:: [^,)]+)?(?:, |(?=\)))", "(", args)


def clean_signature(args):
    args = _replace_array_defaults(args)
    for pattern, replacement in TYPE_REWRITES:
        args = pattern.sub(replacement, args)
    return _drop_self(args)


def _overloads(obj, what):
    if what in ("class", "exception"):
        obj = getattr(obj, "__init__", None)
    doc = getattr(obj, "__doc__", None) or ""
    if OVERLOAD_HEADER not in doc:
        return []
    overloads = []
    for line in doc.splitlines():
        match = OVERLOAD_SIGNATURE.match(line.strip())
        if match:
            _, _, args, retann = match.groups()
            if what in ("class", "exception"):
                retann = None
            overloads.append((clean_signature(args), clean_signature(retann or "")))
    return overloads


def process_signature(app, what, name, obj, options, args, retann):
    overloads = _overloads(obj, what)
    if overloads:
        lines = [a + (f" -> {r}" if r else "") for a, r in overloads]
        # Sphinx >= 9 renders the string as is, older versions prefix every
        # line after the first with the object name themselves. The name has
        # to match the one Sphinx gives the first line, i.e. the dotted path
        # within the module (``Class.method`` or ``Class``), or the other
        # lines are indexed as separate objects.
        if sphinx.version_info >= (9,):
            depth = 1 if what in ("class", "exception", "function") else 2
            name = ".".join(name.split(".")[-depth:])
            lines[1:] = [name + line for line in lines[1:]]
        return "\n".join(lines), None
    if args is None:
        return None
    return clean_signature(args), clean_signature(retann) if retann else retann


def process_docstring(app, what, name, obj, options, lines):
    """Replaces the numbered overload list with its docstrings, dedented."""
    if OVERLOAD_HEADER not in lines:
        return
    result = []
    body = []

    def flush():
        indents = [len(l) - len(l.lstrip()) for l in body if l.strip()]
        indent = min(indents, default=0)
        result.extend(l[indent:] for l in body)
        body.clear()

    for line in lines:
        if line.strip() == OVERLOAD_HEADER:
            continue
        if OVERLOAD_SIGNATURE.match(line.strip()):
            flush()
            continue
        body.append(line)
    flush()
    # Collapse the runs of blank lines left behind by the removed headers.
    lines[:] = [
        l
        for i, l in enumerate(result)
        if l.strip() or (i > 0 and result[i - 1].strip())
    ]


def setup(app):
    app.connect("autodoc-process-signature", process_signature)
    app.connect("autodoc-process-docstring", process_docstring)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
