import unittest

from parse_css import AtRule, ParseError, ParseOptions, Rule, StyleRule, parse


class ParserTests(unittest.TestCase):
    def test_preserves_source_and_parses_declarations(self):
        source = "/* keep */\n.card, #main { Color: rgb(1, 2, 3) !important; --x: a:b; }"
        document = parse(source)
        rule = document.rules[0]
        self.assertIsInstance(rule, StyleRule)
        self.assertIsInstance(rule, Rule)
        self.assertEqual(document.to_css(), source)
        self.assertEqual(document.source, source)
        self.assertEqual(rule.selector, ".card, #main")
        self.assertEqual(rule.declarations[0].name, "Color")
        self.assertEqual(rule.declarations[0].value, "rgb(1, 2, 3)")
        self.assertTrue(rule.declarations[0].important)
        self.assertEqual(rule.declarations[1].name, "--x")
        self.assertEqual(rule.declarations[1].value, "a:b")

    def test_nested_grouping_and_opaque_at_rule_blocks(self):
        source = (
            "@media screen { @supports (display: grid) { .a { display: grid } } }"
            "@font-face { font-family: x; src: url('a;b'); }"
        )
        document = parse(source)
        media, font = document.rules
        self.assertIsInstance(media, AtRule)
        self.assertIn("@supports", media.block)
        self.assertIsInstance(media.rules[0], AtRule)
        self.assertEqual(media.rules[0].rules[0].selector, ".a")
        self.assertEqual(media.rules[0].rules[0].declarations[0].value, "grid")
        self.assertIsInstance(font, AtRule)
        self.assertEqual(font.block, " font-family: x; src: url('a;b'); ")
        self.assertEqual(font.rules, ())
        self.assertEqual(document.to_css(), source)

    def test_balanced_tokens_do_not_terminate_values_or_selectors(self):
        source = r""".x[data-v=";}"] { content: "a; } b"; background: url(data:image/svg+xml\,a); }"""
        rule = parse(source).rules[0]
        self.assertEqual(rule.declarations[0].value, '"a; } b"')
        self.assertEqual(rule.declarations[1].value, r"url(data:image/svg+xml\,a)")

    def test_semicolon_at_rule_and_empty_document(self):
        source = "@import url('theme.css') layer(theme);"
        item = parse(source).rules[0]
        self.assertIsInstance(item, AtRule)
        self.assertEqual(item.name, "import")
        self.assertEqual(item.prelude, "url('theme.css') layer(theme)")
        self.assertIsNone(item.block)
        self.assertEqual(parse("").rules, ())

    def test_spans_use_half_open_unicode_code_point_offsets(self):
        source = "/* 🍑 */\n.x { color: red; }"
        document = parse(source)
        rule = document.rules[0]
        declaration = rule.declarations[0]
        self.assertEqual(source[rule.span.start:rule.span.end], ".x { color: red; }")
        self.assertEqual(source[declaration.name_span.start:declaration.name_span.end], "color")
        self.assertEqual(source[declaration.value_span.start:declaration.value_span.end], "red")
        self.assertEqual(document.span.end, len(source))

    def test_reports_syntax_error_location_after_non_bmp_character(self):
        source = "/* 🍑 */\n.x { color red; }"
        with self.assertRaises(ParseError) as raised:
            parse(source)
        error = raised.exception
        self.assertEqual(error.code, "syntax-error")
        self.assertEqual(error.offset, source.index("color"))
        self.assertEqual((error.line, error.column), (2, 6))

    def test_unclosed_string_and_block_have_specific_codes(self):
        with self.assertRaises(ParseError) as string_error:
            parse('.x { content: "unfinished; }')
        self.assertEqual(string_error.exception.code, "unterminated-string")
        with self.assertRaises(ParseError) as block_error:
            parse(".x { color: red;")
        self.assertEqual(block_error.exception.code, "unclosed-block")
        with self.assertRaises(ParseError) as comment_error:
            parse("/* unfinished")
        self.assertEqual(comment_error.exception.code, "unterminated-comment")

    def test_rejects_nesting_and_incomplete_rules(self):
        for source, code in (
            (".a { .b { color: red; } }", "unsupported-nesting"),
            (".a { color: red } trailing", "syntax-error"),
            ("@media screen", "incomplete-at-rule"),
        ):
            with self.subTest(source=source), self.assertRaises(ParseError) as raised:
                parse(source)
            self.assertEqual(raised.exception.code, code)

    def test_limits_are_enforced_and_can_be_lowered(self):
        with self.assertRaises(ParseError) as characters:
            parse(".x {}", ParseOptions(max_characters=4))
        self.assertEqual(characters.exception.code, "max-characters")
        with self.assertRaises(ParseError) as nodes:
            parse(".x { color: red; }", ParseOptions(max_nodes=1))
        self.assertEqual(nodes.exception.code, "max-nodes")
        with self.assertRaises(ParseError) as depth:
            parse("@media x { .x {} }", ParseOptions(max_depth=1))
        self.assertEqual(depth.exception.code, "max-depth")
        with self.assertRaises(ValueError):
            ParseOptions(max_depth=65)

    def test_input_types_are_explicit(self):
        with self.assertRaises(TypeError):
            parse(1)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            parse("", None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
