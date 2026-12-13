"""Selector backends for Frostwork.

The default browser backend is pure Python (html5lib/cssselect2/elementpath).
An optional lxml backend is enabled when the Android Termux lxml package is
installed; it is never a required dependency of the default package.
"""
from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from . import UnsupportedSelector


def _is_element(value):
    return isinstance(value, ET.Element) or (
        type(value).__module__.startswith("lxml.")
        and hasattr(value, "tag")
        and hasattr(value, "attrib")
    )


def parse_document(source: str, parser="browser"):
    if parser == "lxml":
        try:
            from lxml import html as lxml_html
        except ImportError as exc:
            raise RuntimeError(
                "parser='lxml' requires the Android-compatible lxml package; "
                "install it from the Termux repository or use parser='browser'"
            ) from exc
        try:
            return lxml_html.document_fromstring(source)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"unable to parse HTML with lxml: {exc}") from exc
    if parser != "browser":
        raise ValueError("parser must be 'browser' or 'lxml'")
    import html5lib

    tree = html5lib.parse(
        source,
        treebuilder="etree",
        namespaceHTMLElements=False,
    )
    return tree.getroot() if hasattr(tree, "getroot") else tree


def _split_extension(selector: str):
    value = selector.strip()
    attr = re.search(r"::attr\(([A-Za-z_][\w:.-]*)\)$", value)
    if attr:
        prefix = value[:attr.start()]
        descendant = bool(prefix and prefix[-1].isspace())
        return prefix.strip(), ("attr", attr.group(1)), descendant
    if value.endswith("::text"):
        prefix = value[:-6]
        descendant = bool(prefix and prefix[-1].isspace())
        return prefix.strip(), ("text", None), descendant
    if "::" in value:
        raise UnsupportedSelector(f"Unsupported CSS pseudo-element: {value}")
    return value, None, False


def _css_elements(root, selector: str, parser="browser"):
    if re.search(r":(?:hover|active|focus|visited|link|target|focus-within|focus-visible)\b", selector):
        raise UnsupportedSelector("Dynamic browser-state pseudo-classes are unsupported")

    if parser == "lxml" and hasattr(root, "cssselect"):
        try:
            return root.cssselect(selector)
        except ImportError:
            # cssselect2 below remains a pure-Python fallback for lxml trees.
            pass
        except Exception as exc:
            raise UnsupportedSelector(str(exc)) from exc

    from cssselect2 import ElementWrapper, compile_selector_list
    from cssselect2.parser import SelectorError

    try:
        compiled = compile_selector_list(selector)
    except SelectorError as exc:
        raise UnsupportedSelector(str(exc)) from exc
    if any(item.pseudo_element is not None for item in compiled):
        raise UnsupportedSelector("CSS pseudo-elements other than ::text and ::attr(name) are unsupported")
    wrapper = ElementWrapper.from_html_root(root)
    return [
        node.etree_element
        for node in wrapper.iter_subtree()
        if any(item.test(node) for item in compiled)
    ]


def _text_nodes(element, descendants: bool):
    if element.text:
        yield element.text
    for child in element:
        if descendants:
            yield from _text_nodes(child, True)
        if child.tail:
            yield child.tail


def _attribute_values(element, name: str, descendants: bool):
    nodes = element.iter() if descendants else (element,)
    for node in nodes:
        if name in node.attrib:
            yield node.attrib[name]


def _outer_html(element) -> str:
    if type(element).__module__.startswith("lxml."):
        from lxml import html as lxml_html
        return lxml_html.tostring(element, encoding="unicode", method="html")
    return ET.tostring(element, encoding="unicode", method="html")


def _css_values(root, selector: str, parser="browser"):
    expression, pseudo, descendants = _split_extension(selector)
    if not expression:
        raise UnsupportedSelector("CSS selector is empty")
    elements = _css_elements(root, expression, parser)
    if pseudo is None:
        return [_outer_html(node) for node in elements]
    if pseudo[0] == "text":
        return [value for node in elements for value in _text_nodes(node, descendants)]
    return [
        value
        for node in elements
        for value in _attribute_values(node, pseudo[1], descendants)
    ]


def _xpath_values(root, selector: str, parser="browser"):
    expression = selector.strip()
    if not expression.startswith(("/", "./", "../", "normalize-space(")):
        raise UnsupportedSelector("XPath must be an absolute or explicit relative path")

    if parser == "lxml":
        try:
            results = root.xpath(expression)
        except Exception as exc:
            raise UnsupportedSelector(str(exc)) from exc
        if isinstance(results, (str, bytes)) or not hasattr(results, "__iter__"):
            results = [results]
        return [
            _outer_html(value) if _is_element(value) else str(value)
            for value in results if value is not None
        ]

    import elementpath
    from elementpath import XPath2Parser

    def evaluate(path):
        return elementpath.select(root, path, parser=XPath2Parser)

    def document_order(nodes):
        positions = {id(node): index for index, node in enumerate(root.iter())}
        return sorted(nodes, key=lambda node: positions.get(id(node), 1 << 60))

    try:
        if expression.endswith("/text()"):
            parent_path = expression[:-7]
            owners = [node for node in evaluate(parent_path) if _is_element(node)]
            values = []
            for owner in document_order(owners):
                if owner.text:
                    values.append(owner.text)
                for child in owner:
                    if child.tail:
                        values.append(child.tail)
            return values

        attr = re.search(r"/@([A-Za-z_][\w:.-]*)$", expression)
        if attr:
            parent_path, name = expression[:attr.start()], attr.group(1)
            if parent_path == "//":
                parent_path = "//*"
            if parent_path.endswith("//"):
                parent_path += "*"
            owners = [node for node in evaluate(parent_path) if _is_element(node)]
            return [
                node.attrib[name]
                for node in document_order(owners)
                if name in node.attrib
            ]

        results = evaluate(expression)
    except Exception as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise UnsupportedSelector(str(exc)) from exc

    if isinstance(results, (str, bytes)) or not hasattr(results, "__iter__"):
        results = [results]
    if results and all(_is_element(result) for result in results):
        results = document_order(results)
    return [
        _outer_html(result) if _is_element(result) else str(result)
        for result in results if result is not None
    ]


def _syntax_for(selector, syntax=None):
    if isinstance(selector, tuple) and len(selector) == 2:
        selector, syntax = selector
    if not isinstance(selector, str):
        raise TypeError(f"selector must be str, got {type(selector).__name__}")
    if syntax not in (None, "css", "xpath"):
        raise ValueError("syntax must be 'css', 'xpath' or None")
    if syntax is None:
        syntax = "xpath" if selector.lstrip().startswith(("/", "./", "../", "normalize-space(")) else "css"
    return selector, syntax


def validate_selector(selector, syntax=None, parser="browser"):
    value, mode = _syntax_for(selector, syntax)
    if parser not in ("browser", "lxml"):
        raise ValueError("parser must be 'browser' or 'lxml'")
    if mode == "css":
        expression, _, _ = _split_extension(value)
        if not expression:
            raise UnsupportedSelector("CSS selector is empty")
        if parser == "lxml":
            dummy = parse_document("<html></html>", "lxml")
        else:
            dummy = parse_document("<html></html>", "browser")
        _css_elements(dummy, expression, parser)
    else:
        if parser == "lxml":
            try:
                from lxml import html as lxml_html
                lxml_html.document_fromstring("<html></html>").xpath(value)
            except ImportError as exc:
                raise RuntimeError("parser='lxml' requires lxml") from exc
            except Exception as exc:
                raise UnsupportedSelector(str(exc)) from exc
        else:
            from elementpath import XPath2Parser
            try:
                XPath2Parser().parse(value)
            except Exception as exc:
                raise UnsupportedSelector(str(exc)) from exc
    return value, mode


def select_values(root, selector, syntax=None, parser="browser"):
    value, mode = _syntax_for(selector, syntax)
    if mode == "css":
        return _css_values(root, value, parser)
    return _xpath_values(root, value, parser)


def extract_columns(root, selectors, *, strict=True, syntax=None, parser="browser"):
    columns = []
    for selector in selectors:
        try:
            value, mode = validate_selector(selector, syntax, parser)
            columns.append(select_values(root, value, mode, parser))
        except UnsupportedSelector:
            if strict:
                raise
            columns.append([])
    return columns


def select_nodes(root, selector, syntax=None, parser="browser"):
    value, mode = validate_selector(selector, syntax, parser)
    if mode == "css":
        expression, pseudo, _ = _split_extension(value)
        if pseudo is not None:
            raise UnsupportedSelector("A container selector must select elements, not values")
        return _css_elements(root, expression, parser)
    if parser == "lxml":
        try:
            results = root.xpath(value)
        except Exception as exc:
            raise UnsupportedSelector(str(exc)) from exc
        return [result for result in results if _is_element(result)]
    import elementpath
    from elementpath import XPath2Parser

    try:
        results = elementpath.select(root, value, parser=XPath2Parser)
    except Exception as exc:
        raise UnsupportedSelector(str(exc)) from exc
    return [result for result in results if _is_element(result)]
