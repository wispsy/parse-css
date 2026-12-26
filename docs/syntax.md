# Supported CSS syntax

`parse-css` builds source-aware rule and declaration records without claiming
to implement the browser CSS parser.

## Parsed structure

- A stylesheet is a sequence of qualified rules and at-rules.
- Qualified rules contain a selector prelude and a flat declaration list.
- At-rules end in `;` or have a balanced block.
- Blocks for `@media`, `@supports`, `@layer`, `@container`, `@scope`,
  `@starting-style`, `@document`, and names ending in `keyframes` are parsed
  recursively as rules.
- Other at-rule block contents, including declaration-oriented blocks such as
  `@font-face`, are preserved as opaque strings.
- `AtRule.block` is `None` for semicolon-form rules and the literal interior
  text for every block rule. `AtRule.rules` is always a tuple; only the
  grouping/keyframes forms above have parsed children.
- Declarations require a nonempty name and value separated by a colon.
  `!important` is recognized as a trailing, case-insensitive priority flag.
- Comments, quoted strings, escapes, parentheses, and square brackets protect
  delimiter characters while the parser identifies rule and declaration
  boundaries.

## Explicit boundaries

Selector and property/value meaning is not validated. CSS nesting within a
qualified rule, malformed-input recovery, CSSOM normalization, and full
specification handling for escapes and component values are not implemented.
An unsupported or malformed construct can produce `ParseError` rather than a
partial tree. The original source remains available from `Document.to_css()`
regardless of how parsed values are represented.

## Coordinates and resource bounds

`SourceSpan` exposes only half-open `start`/`end` offsets measured in Python
string code points, not UTF-8 bytes. `ParseError` reports the same offset plus
1-based line and column.
The defaults are 1,000,000 source characters, 100,000 rules/declarations, and
64 nested rule blocks. `ParseOptions` can lower these values.
