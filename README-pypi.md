<table>
  <tr>
    <td valign="middle">
      <img src="https://raw.githubusercontent.com/wispsy/parse-css/main/docs/assets/parse-css-avatar.png" width="75" alt="parse-css mark" />
    </td>
    <td valign="middle">
      <h1>parse-css</h1>
      <a href="#development"><img src="https://img.shields.io/badge/CI%20%F0%9F%8D%91-private-blue" alt="CI 🍑 | private" /></a>
      <a href="https://pypi.org/project/parse-css/"><img src="https://img.shields.io/pypi/v/parse-css" alt="pypi | version" /></a>
      <a href="#quickstart"><img src="https://img.shields.io/badge/python-3.14%2B-blue" alt="python | 3.14+" /></a>
    </td>
  </tr>
</table>

`parse-css` is a bounded, dependency-free Python parser for a documented subset
of CSS stylesheets. It preserves the exact input text and reports source spans
using half-open Unicode code-point offsets.

## Quickstart

```sh
python -m pip install parse-css
```

In an existing [evok](https://github.com/wispsy/evok) project:

```sh
ev add parse-css
ev install
```

```python
from parse_css import AtRule, ParseOptions, StyleRule, parse

document = parse(
    "@media screen { .card { color: rebeccapurple !important; } }",
    ParseOptions(),
)
assert document.to_css() == (
    "@media screen { .card { color: rebeccapurple !important; } }"
)

media = document.rules[0]
assert isinstance(media, AtRule)
rule = media.rules[0]
assert isinstance(rule, StyleRule)
assert rule.declarations[0].important
```

## Supported syntax

The parser recognizes qualified style rules, declaration lists, semicolon-form
at-rules, and block at-rules. It recursively parses rules in common grouping
at-rules (`@media`, `@supports`, `@layer`, `@container`, `@scope`,
`@starting-style`, and `@document`) and keyframes blocks. Other at-rule blocks
are kept as opaque source text. CSS comments, quoted strings, escaped
characters, parentheses, and brackets are accounted for when locating syntax
boundaries. Declaration names, values, and `!important` are exposed without
rewriting the source.

This is not a browser-grade CSS Syntax or selector implementation. It does not
validate selector semantics, property names, value grammars, URL resources,
or at-rule-specific block contents. CSS nesting inside qualified rules and
error recovery are not supported; malformed input raises `ParseError`.

## API and limits

- `parse(source: str, options: ParseOptions = ParseOptions()) -> Document`
- `Document.rules` contains top-level `AtRule` and `StyleRule` values;
  `Document.source` and `Document.to_css()` return the original source exactly.
- `Rule` is the exported `AtRule | StyleRule` type alias.
- `StyleRule` exposes `selector`, `declarations`, and source spans.
- `AtRule` exposes its name, prelude, block, recursively parsed `rules`, and
  source spans. `block` is `None` for semicolon-form at-rules and
  otherwise contains the exact block body. `rules` is always a tuple; it is
  populated for supported grouping at-rules and empty for opaque blocks.
- `Declaration` exposes source-spelled `name` and `value`, `important`, and
  spans. Leading and trailing whitespace is excluded from the name/value.
- `SourceSpan` has only `start` and `end`: start is inclusive and end is
  exclusive, in Unicode code points. `ParseError.offset` uses the same
  coordinate system; line and column are 1-based.
- `ParseOptions` defaults to at most 1,000,000 characters, 100,000 syntax-tree
  nodes, and 64 nested blocks. Each configured limit may be lowered but cannot
  exceed its documented maximum.

## Development

Use CPython 3.14 and run the same locked verification used by the manual CI
workflow:

```sh
python scripts/verify.py --mode all --reports /tmp/parse-css-reports
```

The PyPI release workflow is manually dispatched from a protected version tag.
Publishing is opt-in and uses the `pypi` environment with GitHub OIDC Trusted
Publishing.

## License

[MIT](https://github.com/wispsy/parse-css/blob/main/LICENSE).
