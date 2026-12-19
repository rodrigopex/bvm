"""Bounded Lizp reader with explicit syntax nodes and source spans."""
from dataclasses import dataclass, field, replace
import re
import sys


@dataclass(frozen=True)
class Span:
    source: str
    start: int
    end: int
    line: int
    column: int
    trace: tuple["Span", ...] = field(default=(), compare=False, repr=False)
    call_origin: "Span | None" = field(default=None, compare=False, repr=False)

    def in_expansion(self, enclosing: tuple["Span", ...]) -> "Span":
        trace = merge_traces(enclosing, self.trace)
        return self if trace == self.trace else replace(self, trace=trace)


def merge_traces(enclosing: tuple[Span, ...], attached: tuple[Span, ...]) -> tuple[Span, ...]:
    """Keep both lineages, counting only their common prefix once."""
    shared = 0
    for outer_frame, attached_frame in zip(enclosing, attached):
        if outer_frame != attached_frame:
            break
        shared += 1
    if shared == len(enclosing):
        return attached
    return enclosing + attached[shared:]


class Diagnostic(ValueError):
    def __init__(self, message, span=None, trace=(), *, code=None):
        trace = tuple(trace)
        span = span.in_expansion(trace) if span is not None else None
        self.message, self.span = message, span
        self.code = code
        self.trace = span.trace if span is not None else trace
        where = f"{span.source}:{span.line}:{span.column}: " if span else ""
        trail = "".join(f"\n  expanded from {x.source}:{x.line}:{x.column}" for x in self.trace)
        super().__init__(where + (f"{code}: " if code else "") + message + trail)

    def in_expansion(self, enclosing: tuple[Span, ...], fallback: Span | None = None) -> "Diagnostic":
        if self.span is not None:
            span = self.span.in_expansion(enclosing)
            return self if span is self.span else Diagnostic(self.message, span, code=self.code)
        trace = merge_traces(enclosing, self.trace)
        return self if trace == self.trace else Diagnostic(self.message, fallback, trace, code=self.code)


@dataclass(frozen=True)
class Symbol:
    name: str
    span: Span


@dataclass(frozen=True)
class Literal:
    value: object
    span: Span


@dataclass(frozen=True)
class ListNode:
    items: tuple
    span: Span
    nodes: int = 0
    height: int = 0

    def __post_init__(self):
        object.__setattr__(self, "nodes", 1 + sum(node_size(x) for x in self.items))
        object.__setattr__(self, "height", 1 + max((node_height(x) for x in self.items), default=0))


class FreshIdentity:
    """Stable identity of one generated identifier, shared by its occurrences."""

    __slots__ = ()


@dataclass(frozen=True, eq=False)
class Fresh:
    span: Span
    identity: FreshIdentity = field(default_factory=FreshIdentity, repr=False)


@dataclass(frozen=True)
class Limits:
    rewrites: int = 128
    depth: int = 128
    evaluator_work: int = 10000
    evaluator_recursion: int = 64
    ast_nodes: int = 100000
    value_nodes: int = 10000
    dotimes: int = 16
    source_bytes: int = 1_000_000
    integer_bits: int = 256


INTEGER = re.compile(r"[+-]?[0-9]+\Z")
RADIX = {
    "#x": (16, re.compile(r"[+-]?[0-9a-fA-F]+\Z")),
    "#b": (2, re.compile(r"[+-]?[01]+\Z")),
    "#o": (8, re.compile(r"[+-]?[0-7]+\Z")),
}
FLOAT = re.compile(r"[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
                   r"|[+-]?[0-9]+[eE][+-]?[0-9]+")
SYMBOL = re.compile(r":?[A-Za-z_&$+*/<>=!?-][A-Za-z0-9_.$+*/<>=!?&-]*\Z")
PREFIX = {"'": "quote", "`": "quasiquote", ",": "unquote", ",@": "splice"}
HOST_RECURSION_DEPTH_LIMIT = 128

def node_size(value):
    return value.nodes if isinstance(value, ListNode) else 1

def node_height(value):
    return value.height if isinstance(value, ListNode) else 1


TOKEN_LENGTH_LIMIT = 256
DELIMITERS = "()'`,"


@dataclass(frozen=True)
class Token:
    """One lexical token. ``kind`` is open, close, prefix, atom, comment or overlong.

    Offsets in ``span`` count Unicode code points, as Python string indices do.
    An overlong token keeps no text; its span covers the first 257 characters.
    """

    kind: str
    text: str
    span: Span


def scan(text, source="<string>", *, comments=False):
    """Yield every token without raising, for the reader and editor tooling."""
    index, line, column = 0, 1, 1
    while index < len(text):
        char = text[index]
        if char in " \t\r\n":
            if char == "\n":
                line, column = line + 1, 1
            else:
                column += 1
            index += 1
            continue
        start, start_line, start_column = index, line, column
        if char == ";":
            while index < len(text) and text[index] != "\n":
                index += 1
                column += 1
            if comments:
                yield Token("comment", text[start:index],
                            Span(source, start, index, start_line, start_column))
            continue
        if text.startswith(",@", index):
            index += 2
            kind = "prefix"
        elif char in DELIMITERS:
            index += 1
            kind = {"(": "open", ")": "close"}.get(char, "prefix")
        else:
            kind = "atom"
            while (index < len(text) and text[index] not in
                   "();'`, \t\r\n"):
                index += 1
                if index - start > TOKEN_LENGTH_LIMIT:
                    kind = "overlong"
                    overlong = Span(source, start, index, start_line, start_column)
                    while (index < len(text) and text[index] not in
                           "();'`, \t\r\n"):
                        index += 1
                    break
        column += index - start
        if kind == "overlong":
            yield Token(kind, "", overlong)
        else:
            yield Token(kind, text[start:index], Span(source, start, index, start_line, start_column))


def read(text, source="<string>", limits=Limits()):
    if len(text) > limits.source_bytes or len(text.encode("utf-8")) > limits.source_bytes:
        raise Diagnostic("reader source size limit exceeded")
    # Stream tokens, track locations once, and cap token length before storing
    # token text or converting arbitrary precision integers.
    def tokens():
        for token in scan(text, source):
            if token.kind == "overlong":
                raise Diagnostic("reader token length limit exceeded", token.span)
            yield token.text, token.span
    stream=iter(tokens())
    made=0
    max_depth=min(limits.depth,HOST_RECURSION_DEPTH_LIMIT)
    def parse(token, depth=0):
        nonlocal made
        tok,sp=token
        made+=1
        if made>limits.ast_nodes: raise Diagnostic("AST node limit exceeded",sp)
        if depth>max_depth: raise Diagnostic("reader depth limit exceeded",sp)
        if tok == "(":
            items = []
            item_nodes=1
            while True:
                nxt=next(stream,None)
                if nxt is None: raise Diagnostic("reader: unclosed list",sp)
                if nxt[0]==")":
                    return ListNode(tuple(items),Span(source,sp.start,nxt[1].end,sp.line,sp.column))
                child=parse(nxt,depth+1)
                item_nodes+=node_size(child)
                if item_nodes>limits.ast_nodes: raise Diagnostic("AST node limit exceeded",child.span)
                items.append(child)
        if tok == ")": raise Diagnostic("reader: unexpected close parenthesis",sp)
        if tok in PREFIX:
            made += 1
            if made > limits.ast_nodes: raise Diagnostic("AST node limit exceeded",sp)
            nxt=next(stream,None)
            if nxt is None: raise Diagnostic("reader: missing prefix operand",sp)
            operand=parse(nxt,depth+1)
            return ListNode((Symbol(PREFIX[tok], sp), operand), Span(source, sp.start, operand.span.end, sp.line, sp.column))
        radix = RADIX.get(tok[:2].lower())
        if radix or INTEGER.fullmatch(tok):
            base, digits = 10, tok
            if radix:
                base, pattern = radix
                digits = tok[2:]
                if not pattern.fullmatch(digits):
                    raise Diagnostic(f"reader: invalid radix integer {tok!r}", sp)
            value = int(digits, base)
            if value.bit_length()>limits.integer_bits: raise Diagnostic("reader integer literal limit exceeded",sp)
            return Literal(value, sp)
        if FLOAT.fullmatch(tok):
            raise Diagnostic("reader: floating-point literals are not supported", sp)
        if SYMBOL.fullmatch(tok):
            word = tok.lower()
            return Literal({"t": True, "nil": False}[word], sp) if word in ("t", "nil") else Symbol(word, sp)
        raise Diagnostic(f"reader: invalid token {tok!r}", sp)
    forms = []
    for token in stream: forms.append(parse(token))
    return tuple(forms)
