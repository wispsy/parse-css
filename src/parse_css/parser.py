"""Bounded parsing of CSS stylesheets while preserving their original source."""

from __future__ import annotations

from dataclasses import dataclass
import re


_MAX_CHARACTERS = 1_000_000
_MAX_NODES = 100_000
_MAX_DEPTH = 64
_GROUPING_AT_RULES = frozenset(
    {"container", "document", "layer", "media", "scope", "starting-style", "supports"}
)
_IMPORTANT = re.compile(r"!\s*important\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A half-open range of Unicode code-point offsets in the source."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class ParseOptions:
    """Resource limits for one parse operation."""

    max_characters: int = _MAX_CHARACTERS
    max_nodes: int = _MAX_NODES
    max_depth: int = _MAX_DEPTH

    def __post_init__(self) -> None:
        for field, value, maximum in (
            ("max_characters", self.max_characters, _MAX_CHARACTERS),
            ("max_nodes", self.max_nodes, _MAX_NODES),
            ("max_depth", self.max_depth, _MAX_DEPTH),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
                raise ValueError(f"{field} must be an integer from 1 to {maximum}")


class ParseError(ValueError):
    """CSS syntax or resource-limit error with a source location."""

    def __init__(self, message: str, offset: int, line: int, column: int, code: str) -> None:
        super().__init__(message)
        self.message = message
        self.offset = offset
        self.line = line
        self.column = column
        self.code = code


@dataclass(frozen=True, slots=True)
class Declaration:
    """One declaration; name and value retain their source spelling."""

    name: str
    value: str
    important: bool
    span: SourceSpan
    name_span: SourceSpan
    value_span: SourceSpan


@dataclass(frozen=True, slots=True)
class StyleRule:
    """A qualified rule with a selector prelude and declarations."""

    selector: str
    declarations: tuple[Declaration, ...]
    span: SourceSpan
    selector_span: SourceSpan
    block_span: SourceSpan


@dataclass(frozen=True, slots=True)
class AtRule:
    """An at-rule; opaque blocks are retained verbatim in ``block``."""

    name: str
    prelude: str
    block: str | None
    rules: tuple[AtRule | StyleRule, ...]
    span: SourceSpan
    name_span: SourceSpan
    prelude_span: SourceSpan
    block_span: SourceSpan | None


Rule = AtRule | StyleRule


@dataclass(frozen=True, slots=True)
class Document:
    """Parsed stylesheet whose ``to_css`` method returns the exact input."""

    rules: tuple[Rule, ...]
    span: SourceSpan
    source: str

    def to_css(self) -> str:
        """Return the input stylesheet without normalization or loss."""
        return self.source


class _Parser:
    def __init__(self, source: str, options: ParseOptions) -> None:
        self.source = source
        self.options = options
        self.length = len(source)
        self.index = 0
        self.nodes = 0

    def error(self, message: str, offset: int, code: str = "syntax-error") -> ParseError:
        prefix = self.source[:offset]
        line = 1
        column = 1
        cursor = 0
        while cursor < len(prefix):
            char = prefix[cursor]
            if char == "\r":
                line += 1
                column = 1
                if cursor + 1 < len(prefix) and prefix[cursor + 1] == "\n":
                    cursor += 1
            elif char == "\n":
                line += 1
                column = 1
            else:
                column += 1
            cursor += 1
        return ParseError(message, offset, line, column, code)

    def count_node(self, offset: int) -> None:
        self.nodes += 1
        if self.nodes > self.options.max_nodes:
            raise self.error("Maximum node count exceeded", offset, "max-nodes")

    def skip_trivia(self, limit: int) -> None:
        while self.index < limit:
            if self.source[self.index].isspace():
                self.index += 1
            elif self.source.startswith("/*", self.index):
                end = self.source.find("*/", self.index + 2, limit)
                if end < 0:
                    raise self.error("Unterminated comment", self.index, "unterminated-comment")
                self.index = end + 2
            else:
                return

    def scan_boundary(self, start: int, limit: int, boundaries: str) -> int:
        """Find a delimiter outside strings, comments, escapes and component values."""
        cursor = start
        parens = 0
        brackets = 0
        quote: str | None = None
        while cursor < limit:
            char = self.source[cursor]
            if quote is not None:
                if char == "\\":
                    cursor = self._skip_escape(cursor, limit)
                elif char == quote:
                    quote = None
                    cursor += 1
                elif char in "\r\n\f":
                    raise self.error("Unescaped newline in string", cursor, "newline-in-string")
                else:
                    cursor += 1
            elif self.source.startswith("/*", cursor):
                end = self.source.find("*/", cursor + 2, limit)
                if end < 0:
                    raise self.error("Unterminated comment", cursor, "unterminated-comment")
                cursor = end + 2
            elif char == "\\":
                cursor = self._skip_escape(cursor, limit)
            elif char in "'\"":
                quote = char
                cursor += 1
            elif char == "(":
                parens += 1
                cursor += 1
            elif char == ")":
                if parens == 0:
                    raise self.error("Unmatched closing parenthesis", cursor)
                parens -= 1
                cursor += 1
            elif char == "[":
                brackets += 1
                cursor += 1
            elif char == "]":
                if brackets == 0:
                    raise self.error("Unmatched closing bracket", cursor)
                brackets -= 1
                cursor += 1
            elif parens == 0 and brackets == 0 and char in boundaries:
                return cursor
            else:
                cursor += 1
        if quote is not None:
            raise self.error("Unterminated string", limit, "unterminated-string")
        if parens:
            raise self.error("Unclosed parenthesis", limit)
        if brackets:
            raise self.error("Unclosed bracket", limit)
        return limit

    def _skip_escape(self, cursor: int, limit: int) -> int:
        cursor += 1
        if cursor >= limit:
            raise self.error("Trailing escape", cursor - 1, "trailing-escape")
        if self.source[cursor] in "\r\n\f":
            raise self.error("Escaped newlines are not supported", cursor - 1, "escaped-newline")
        if self.source[cursor] in "0123456789abcdefABCDEF":
            digits = 0
            while cursor < limit and digits < 6 and self.source[cursor] in "0123456789abcdefABCDEF":
                cursor += 1
                digits += 1
            if cursor < limit and self.source[cursor].isspace():
                cursor += 1
        else:
            cursor += 1
        return cursor

    def parse_rules(self, limit: int, depth: int = 0, closing: bool = False) -> tuple[Rule, ...]:
        rules: list[Rule] = []
        while self.index < limit:
            self.skip_trivia(limit)
            if self.index >= limit:
                break
            if closing and self.source[self.index] == "}":
                return tuple(rules)
            if self.source[self.index] == "}":
                raise self.error("Unexpected closing brace", self.index)
            if self.source[self.index] == "@":
                rules.append(self.parse_at_rule(limit, depth))
            else:
                rules.append(self.parse_style_rule(limit, depth))
        if closing:
            return tuple(rules)
        return tuple(rules)

    def parse_at_rule(self, limit: int, depth: int) -> AtRule:
        start = self.index
        self.index += 1
        name_start = self.index
        while self.index < limit:
            char = self.source[self.index]
            if char == "\\":
                self.index = self._skip_escape(self.index, limit)
            elif char.isalnum() or char in "_-":
                self.index += 1
            else:
                break
        if self.index == name_start:
            raise self.error("Expected an at-rule name", name_start)
        name_end = self.index
        self.skip_trivia(limit)
        prelude_start = self.index
        boundary = self.scan_boundary(self.index, limit, ";{")
        if boundary == limit:
            raise self.error("At-rule needs a semicolon or block", limit, "incomplete-at-rule")
        prelude_end = boundary
        prelude = self.source[prelude_start:prelude_end].strip()
        if self.source[boundary] == ";":
            self.index = boundary + 1
            block_span = None
            block = None
            nested: tuple[Rule, ...] = ()
        else:
            if depth >= self.options.max_depth:
                raise self.error("Maximum nesting depth exceeded", boundary, "max-depth")
            open_brace = boundary
            close = self.find_block_end(open_brace, limit)
            inner_start = open_brace + 1
            inner = self.source[inner_start:close]
            block_span = SourceSpan(inner_start, close)
            if self.source[name_start:name_end].lower() in _GROUPING_AT_RULES or self.source[
                name_start:name_end
            ].lower().endswith("keyframes"):
                self.index = inner_start
                nested = self.parse_rules(close, depth + 1, closing=True)
                self.index = close
            else:
                nested = ()
            block = inner
            self.index = close
            self.index += 1
        self.count_node(start)
        return AtRule(
            name=self.source[name_start:name_end],
            prelude=prelude,
            block=block,
            rules=nested,
            span=SourceSpan(start, self.index),
            name_span=SourceSpan(name_start, name_end),
            prelude_span=SourceSpan(prelude_start, prelude_end),
            block_span=block_span,
        )

    def find_block_end(self, open_brace: int, limit: int) -> int:
        cursor = open_brace + 1
        nesting = 1
        quote: str | None = None
        while cursor < limit:
            char = self.source[cursor]
            if quote is not None:
                if char == "\\":
                    cursor = self._skip_escape(cursor, limit)
                elif char == quote:
                    quote = None
                    cursor += 1
                elif char in "\r\n\f":
                    raise self.error("Unescaped newline in string", cursor, "newline-in-string")
                else:
                    cursor += 1
            elif self.source.startswith("/*", cursor):
                end = self.source.find("*/", cursor + 2, limit)
                if end < 0:
                    raise self.error("Unterminated comment", cursor, "unterminated-comment")
                cursor = end + 2
            elif char == "\\":
                cursor = self._skip_escape(cursor, limit)
            elif char in "'\"":
                quote = char
                cursor += 1
            elif char == "{":
                nesting += 1
                cursor += 1
            elif char == "}":
                nesting -= 1
                if nesting == 0:
                    return cursor
                cursor += 1
            else:
                cursor += 1
        if quote is not None:
            raise self.error("Unterminated string", limit, "unterminated-string")
        raise self.error("Unclosed block", limit, "unclosed-block")

    def parse_style_rule(self, limit: int, depth: int) -> StyleRule:
        start = self.index
        boundary = self.scan_boundary(start, limit, "{;}")
        if boundary == limit or self.source[boundary] != "{":
            raise self.error("Qualified rule needs a declaration block", boundary)
        selector = self.source[start:boundary].strip()
        if not selector:
            raise self.error("Expected a selector", start)
        if depth >= self.options.max_depth:
            raise self.error("Maximum nesting depth exceeded", boundary, "max-depth")
        selector_start = start
        while selector_start < boundary and self.source[selector_start].isspace():
            selector_start += 1
        selector_end = boundary
        while selector_end > selector_start and self.source[selector_end - 1].isspace():
            selector_end -= 1
        open_brace = boundary
        close = self.find_block_end(open_brace, limit)
        declarations = self.parse_declarations(open_brace + 1, close)
        self.index = close + 1
        self.count_node(start)
        return StyleRule(
            selector=selector,
            declarations=declarations,
            span=SourceSpan(start, self.index),
            selector_span=SourceSpan(selector_start, selector_end),
            block_span=SourceSpan(open_brace + 1, close),
        )

    def parse_declarations(self, start: int, end: int) -> tuple[Declaration, ...]:
        declarations: list[Declaration] = []
        self.index = start
        while self.index < end:
            self.skip_trivia(end)
            if self.index >= end:
                break
            item_start = self.index
            boundary = self.scan_boundary(self.index, end, ";{}")
            if boundary < end and self.source[boundary] == "{":
                raise self.error("Nested style rules are not supported", boundary, "unsupported-nesting")
            item_end = boundary
            colon = self.scan_boundary(item_start, item_end, ":")
            if colon == item_end:
                raise self.error("Declaration needs a colon", item_start)
            name_start = item_start
            while name_start < colon and self.source[name_start].isspace():
                name_start += 1
            name_end = colon
            while name_end > name_start and self.source[name_end - 1].isspace():
                name_end -= 1
            if name_start == name_end:
                raise self.error("Declaration name cannot be empty", item_start)
            value_start = colon + 1
            while value_start < item_end and self.source[value_start].isspace():
                value_start += 1
            value_end = item_end
            while value_end > value_start and self.source[value_end - 1].isspace():
                value_end -= 1
            important_match = _IMPORTANT.search(self.source[value_start:value_end])
            important = important_match is not None
            if important_match:
                value_end = value_start + important_match.start()
                while value_end > value_start and self.source[value_end - 1].isspace():
                    value_end -= 1
            if value_start == value_end:
                raise self.error("Declaration value cannot be empty", colon + 1)
            self.index = boundary + 1 if boundary < end and self.source[boundary] == ";" else boundary
            declaration_end = self.index
            self.count_node(item_start)
            declarations.append(
                Declaration(
                    name=self.source[name_start:name_end],
                    value=self.source[value_start:value_end],
                    important=important,
                    span=SourceSpan(item_start, declaration_end),
                    name_span=SourceSpan(name_start, name_end),
                    value_span=SourceSpan(value_start, value_end),
                )
            )
        return tuple(declarations)


def parse(source: str, options: ParseOptions = ParseOptions()) -> Document:
    """Parse a bounded CSS stylesheet and retain the exact original source."""
    if not isinstance(source, str):
        raise TypeError("source must be a string")
    if not isinstance(options, ParseOptions):
        raise TypeError("options must be a ParseOptions instance")
    if len(source) > options.max_characters:
        parser = _Parser(source, options)
        raise parser.error("Maximum character count exceeded", options.max_characters, "max-characters")
    parser = _Parser(source, options)
    rules = parser.parse_rules(len(source))
    return Document(rules=rules, span=SourceSpan(0, len(source)), source=source)
