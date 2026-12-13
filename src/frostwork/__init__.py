"""DroidPy's pure-Python Frostwork compatibility layer.

This is a deliberately small Android-friendly fallback. It implements the
navigation API used by w3lib 2.6 and a practical Page extraction subset.
It does not claim streaming-parser performance or full selector parity.
"""
from __future__ import annotations

from html.parser import HTMLParser
from dataclasses import dataclass
import json
from typing import NamedTuple
from urllib.parse import urljoin
import re

__version__ = "0.3.1+android"

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
         "meta", "param", "source", "track", "wbr"}
_REFRESH = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:(?:[;,]|\s+)\s*url\s*=\s*(.*?))?\s*$", re.I | re.S)


class MetaRefresh(NamedTuple):
    delay: float
    url: str


class Navigation(NamedTuple):
    base_url: str | None
    meta_refresh: MetaRefresh | None


class UnsupportedSelector(ValueError):
    pass


class _Node:
    __slots__ = ("tag", "attrs", "parent", "children")

    def __init__(self, tag="", attrs=None, parent=None):
        self.tag = tag.lower()
        self.attrs = {}
        for key, value in (attrs or ()):
            if key not in self.attrs:
                self.attrs[key] = value or ""
        self.parent = parent
        self.children = []

    def text(self):
        return "".join(child if isinstance(child, str) else child.text()
                       for child in self.children)


class _TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag.lower() not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs, self.stack[-1]))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag.lower():
                del self.stack[index:]
                break

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def _decode(html, encoding=None, content_type=None, url=None):
    if isinstance(html, str):
        return html
    raw = bytes(html)
    from .encoding import bom_encoding, decode, detect_encoding
    bom = bom_encoding(raw)
    if bom is not None:
        label, length = bom
        raw = raw[length:]
    else:
        label = detect_encoding(raw, encoding, content_type=content_type, url=url)
    try:
        return decode(raw, label)
    except LookupError:
        return raw.decode("utf-8", "replace")


def navigation(html, url, encoding=None, *, content_type=None,
               base_url=True, meta_refresh=True, scripting=True):
    """Read browser-style base URL and meta refresh data in one document scan."""
    source = _decode(html, encoding, content_type, url)
    parser = _TreeParser()
    parser.feed(source)
    parser.close()

    effective_base = url
    base_found = False
    refresh_candidate = None
    for node in _walk(parser.root):
        ancestor = node.parent
        ignored = False
        while ancestor is not None:
            if ancestor.tag == "template" or ancestor.tag == "script":
                ignored = True
                break
            if ancestor.tag == "noscript" and scripting:
                ignored = True
                break
            ancestor = ancestor.parent
        if ignored:
            continue

        if node.tag == "base" and not base_found and "href" in node.attrs:
            # The first base element with an href attribute freezes the
            # document base, even when its value is empty or unusable.
            href = node.attrs.get("href", "").strip()
            if href:
                candidate = urljoin(url, href)
                if candidate and not candidate.lower().startswith(("data:", "javascript:")):
                    effective_base = candidate
            base_found = True

        if meta_refresh and node.tag == "meta":
            if node.attrs.get("http-equiv", "").strip().lower() != "refresh":
                continue
            match = _REFRESH.match(node.attrs.get("content", ""))
            if not match:
                continue
            delay = float(int(float(match.group(1))))
            target = match.group(2)
            if target is not None:
                target = target.strip().strip(chr(34) + chr(39))
            if refresh_candidate is None or delay <= refresh_candidate[0]:
                refresh_candidate = (delay, target)

    refresh = None
    if refresh_candidate is not None:
        delay, target = refresh_candidate
        destination = urljoin(effective_base, target) if target else effective_base
        refresh = MetaRefresh(delay, destination)
    return Navigation(effective_base if base_url else None, refresh)


def _walk(node):
    for child in node.children:
        if isinstance(child, _Node):
            yield child
            yield from _walk(child)


def _split_css(selector):
    parts, buf, depth, quote, pending = [], [], 0, None, None
    for char in selector.strip():
        if quote:
            buf.append(char)
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            buf.append(char)
        elif char == "[":
            depth += 1
            buf.append(char)
        elif char == "]":
            depth -= 1
            buf.append(char)
        elif depth == 0 and char == ">":
            if buf:
                parts.append((">", "".join(buf).strip()))
                buf = []
            elif parts:
                parts[-1] = (">", parts[-1][1])
            pending = None
        elif depth == 0 and char.isspace():
            if buf:
                parts.append((pending or " ", "".join(buf).strip()))
                buf = []
                pending = " "
        else:
            buf.append(char)
    if buf:
        parts.append((pending or " ", "".join(buf).strip()))
    if not parts:
        raise UnsupportedSelector("Empty CSS selector")
    return parts


def _matches(node, compound):
    if not compound or any(token in compound for token in (":", "+", "~", ",")):
        raise UnsupportedSelector("Unsupported CSS pseudo-class, sibling, or grouped selector: " + compound)
    match = re.match(r"^([A-Za-z][\w-]*|\*)?", compound)
    tag = match.group(1) if match else None
    if tag and tag != "*" and node.tag != tag.lower():
        return False
    rest = compound[match.end():] if match else compound
    for token in re.finditer(r"#([\w-]+)|\.([\w-]+)|\[([^\]]+)\]", rest):
        ident, cls, attr = token.groups()
        if ident and node.attrs.get("id") != ident:
            return False
        if cls and cls not in node.attrs.get("class", "").split():
            return False
        if attr:
            pair = re.fullmatch(r"\s*([\w:-]+)\s*(?:=\s*(['\"]?)(.*?)\2\s*)?", attr)
            if not pair:
                raise UnsupportedSelector("Unsupported CSS attribute selector: [" + attr + "]")
            name, _, expected = pair.groups()
            if name not in node.attrs:
                return False
            if expected is not None and node.attrs.get(name) != expected:
                return False
    consumed = re.sub(r"^([A-Za-z][\w-]*|\*)?", "", compound)
    consumed = re.sub(r"#([\w-]+)|\.([\w-]+)|\[([^\]]+)\]", "", consumed)
    if consumed.strip():
        raise UnsupportedSelector("Unsupported CSS selector token: " + consumed)
    return True


def _css_nodes(root, selector):
    parts = _split_css(selector)
    candidates = list(_walk(root))
    result = []
    for node in candidates:
        if not _matches(node, parts[-1][1]):
            continue
        current = node
        matched = True
        for combinator, compound in reversed(parts[:-1]):
            parent = current.parent
            if combinator == ">":
                if parent is None or parent is root or not _matches(parent, compound):
                    matched = False
                    break
                current = parent
            else:
                while parent is not None and parent is not root and not _matches(parent, compound):
                    parent = parent.parent
                if parent is None or parent is root:
                    matched = False
                    break
                current = parent
        if matched:
            result.append(node)
    return result


def _xpath_nodes(root, selector):
    value = selector.strip()
    if value in (".", "self::node()"):
        return [root]
    if not value.startswith(("/", ".")):
        raise UnsupportedSelector("XPath must be an absolute or relative path")
    if any(token in value for token in ("|", "::", "contains(", "starts-with(", "last()")):
        raise UnsupportedSelector("Unsupported XPath expression: " + value)
    attr_name = None
    text_only = value.endswith("/text()")
    if text_only:
        value = value[:-7]
    attr_match = re.search(r"/@([\w:-]+)$", value)
    if attr_match:
        attr_name = attr_match.group(1)
        value = value[:attr_match.start()]

    if value.startswith(".//"):
        index, axis = 3, "descendant"
    elif value.startswith("//"):
        index, axis = 2, "descendant"
    elif value.startswith("./"):
        index, axis = 2, "child"
    elif value.startswith("/"):
        index, axis = 1, "child"
    else:
        raise UnsupportedSelector("Unsupported XPath path: " + value)

    steps = []
    while index < len(value):
        slash = value.find("/", index)
        segment = value[index:] if slash < 0 else value[index:slash]
        if segment:
            steps.append((axis, segment))
        if slash < 0:
            break
        if value.startswith("//", slash):
            axis, index = "descendant", slash + 2
        else:
            axis, index = "child", slash + 1

    current = [root]
    for axis, segment in steps:
        match = re.fullmatch(r"([A-Za-z*][\w*-]*)(?:\[@([\w:-]+)(?:=['\"]([^'\"]*)['\"])?\])?", segment)
        if not match:
            raise UnsupportedSelector("Unsupported XPath step: " + segment)
        tag, attr, expected = match.groups()
        next_nodes = []
        for parent in current:
            pool = list(_walk(parent)) if axis == "descendant" else [
                child for child in parent.children if isinstance(child, _Node)
            ]
            for node in pool:
                if tag != "*" and node.tag != tag.lower():
                    continue
                if attr and attr not in node.attrs:
                    continue
                if expected is not None and node.attrs.get(attr) != expected:
                    continue
                next_nodes.append(node)
        current = next_nodes
    if attr_name:
        return [node.attrs[attr_name] for node in current if attr_name in node.attrs]
    if text_only:
        return [child for node in current for child in node.children if isinstance(child, str)]
    return current

def _query(root, selector, syntax="css"):
    expression = selector.strip()
    pseudo = None
    if syntax == "css":
        attr = re.search(r"::attr\(([\w:-]+)\)$", expression)
        if attr:
            pseudo = ("attr", attr.group(1))
            expression = expression[:attr.start()]
        elif expression.endswith("::text"):
            pseudo = ("text", None)
            expression = expression[:-6]
        nodes = _css_nodes(root, expression)
    elif syntax == "xpath":
        nodes = _xpath_nodes(root, expression)
    else:
        raise ValueError("syntax must be 'css' or 'xpath'")
    if pseudo and pseudo[0] == "attr":
        return [node.attrs[pseudo[1]] for node in nodes if isinstance(node, _Node) and pseudo[1] in node.attrs]
    if pseudo and pseudo[0] == "text":
        return [node.text() for node in nodes if isinstance(node, _Node)]
    return [node.text() if isinstance(node, _Node) else str(node) for node in nodes]


class Item:
    """Values extracted for one page, with raw matches and cardinality-shaped values."""

    def __init__(self, fields, columns, groups=None):
        self._fields = fields
        self._columns = columns
        self._groups = groups or {}

    def get(self, name, default=None):
        if name in self._groups:
            value = self._groups[name]
            return value[0] if isinstance(value, list) and value else value if not isinstance(value, list) else default
        values = self._columns.get(name, [])
        return values[0] if values else default

    def get_all(self, name):
        if name in self._groups:
            value = self._groups[name]
            return list(value) if isinstance(value, list) else [value] if value is not None else []
        field = self._fields.get(name)
        if field is None:
            return []
        values = self._columns.get(name, [])
        return values[:1] if field["mode"] == "first" else list(values)

    def value(self, name, default=None):
        if name in self._groups:
            return self._groups[name]
        field = self._fields.get(name)
        if field is None:
            return default
        values = self._columns.get(name, [])
        if field["mode"] == "all":
            value = list(values)
        elif field["mode"] == "join":
            value = field["separator"].join(values)
        else:
            value = values[0] if values else None
        mapper = field["map"]
        if mapper is not None:
            try:
                return mapper(value)
            except Exception as exc:
                raise FieldProcessingError(name, field["selector"], exc) from exc
        return value

    def empty_fields(self):
        empty = [name for name, values in self._columns.items() if not values]
        for name, value in self._groups.items():
            if not value:
                empty.append(name)
        return empty

    def validate(self, *, required=(), counts=None, group_required=None):
        required = set(required)
        counts = counts or {}
        group_required = group_required or {}
        processed = {}
        states = {}
        issues = []
        for name, field in self._fields.items():
            raw = self._columns.get(name, [])
            if not raw:
                value = None if field["mode"] == "first" else [] if field["mode"] == "all" else ""
                processed[name] = value
                state = "no_match"
            else:
                try:
                    value = self.value(name)
                    processed[name] = value
                    state = "matched_empty" if _is_empty(raw[0]) else "processed_empty" if _is_empty(value) else "filled"
                except FieldProcessingError as exc:
                    state = "processing_failed"
                    issues.append(ValidationIssue(name, "processing_failed", str(exc)))
            states[name] = state
            if name in required and state != "processing_failed" and _is_empty(processed.get(name)):
                issues.append(ValidationIssue(name, "required", f"required value is empty ({state})"))
            if name in counts:
                low, high = counts[name]
                if len(raw) < low or (high is not None and len(raw) > high):
                    issues.append(ValidationIssue(name, "count", f"matched {len(raw)}; expected {low}..{high if high is not None else 'unbounded'}"))
        for name, rows_value in self._groups.items():
            rows = rows_value if isinstance(rows_value, list) else [rows_value] if rows_value is not None else []
            states[name] = "no_match" if not rows else "filled"
            if name in required and not rows:
                issues.append(ValidationIssue(name, "required", "required group has no rows"))
            if name in counts:
                low, high = counts[name]
                if len(rows) < low or (high is not None and len(rows) > high):
                    issues.append(ValidationIssue(name, "count", f"matched {len(rows)} rows; expected {low}..{high if high is not None else 'unbounded'}"))
            for row_index, row in enumerate(rows):
                for subfield in group_required.get(name, ()):
                    if _is_empty(row.get(subfield)):
                        issues.append(ValidationIssue(f"{name}[{row_index}].{subfield}", "required", "required group value is empty"))
            processed[name] = rows_value
        return ValidationReport(processed, states, issues)

    def to_dict(self):
        result = {name: self.value(name) for name in self._fields}
        result.update(self._groups)
        return result

    def to_json(self, **kwargs):
        kwargs.setdefault("ensure_ascii", False)
        return json.dumps(self.to_dict(), **kwargs)

    def __iter__(self):
        return iter(self.to_dict().items())

    def __len__(self):
        return len(self._fields) + len(self._groups)

    def __repr__(self):
        return f"Item({self.to_dict()!r})"


@dataclass(frozen=True)
class ValidationIssue:
    field: str
    code: str
    message: str


class FieldProcessingError(ValueError):
    def __init__(self, field, selector, cause=None):
        self.field = field
        self.selector = selector
        detail = f": {type(cause).__name__}: {cause}" if cause is not None else ""
        super().__init__(f"Frostwork transform failed for field {field!r}, selector {selector!r}{detail}")


class ItemValidationError(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__("Frostwork item validation failed: " + "; ".join(issue.message for issue in report.issues))


@dataclass
class ValidationReport:
    item: dict
    states: dict
    issues: list

    @property
    def ok(self):
        return not self.issues

    def raise_for_status(self):
        if not self.ok:
            raise ItemValidationError(self)
        return self


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value == ""
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


@dataclass(frozen=True)
class FieldReport:
    name: str
    selector: str
    supported: bool
    reason: str | None = None


@dataclass(frozen=True)
class SchemaReport:
    fields: list
    groups: list

    @property
    def unsupported(self):
        result = [field for field in self.fields if not field.supported]
        for _, container, subfields in self.groups:
            if not container.supported:
                result.append(container)
            result.extend(field for field in subfields if not field.supported)
        return result

    @property
    def ok(self):
        return not self.unsupported and all(
            group[1].supported and all(field.supported for field in group[2])
            for group in self.groups
        )

    def raise_for_status(self):
        if not self.ok:
            details = [
                f"{field.name}: {field.selector} ({field.reason})"
                for field in self.unsupported
            ]
            for name, container, subfields in self.groups:
                if not container.supported:
                    details.append(f"{name} container: {container.selector} ({container.reason})")
                details.extend(
                    f"{field.name}: {field.selector} ({field.reason})"
                    for field in subfields if not field.supported
                )
            raise UnsupportedSelector("Unsupported Frostwork schema: " + "; ".join(details))
        return self


def _normalise_queries(queries):
    from collections.abc import Mapping

    if isinstance(queries, (str, bytes)):
        raise TypeError("queries must be an iterable of selector strings, not a single string")
    if isinstance(queries, Mapping):
        raise TypeError("queries must be positional selectors; use Page for {name: selector} schemas")
    return list(queries)


def _parse_source(html, encoding=None, content_type=None, url=None, parser="browser"):
    from .engine import parse_document

    return parse_document(_decode(html, encoding, content_type, url), parser)


def extract(
    html,
    queries,
    encoding=None,
    *,
    content_type=None,
    url=None,
    strict=True,
    syntax=None,
    parser="browser",
):
    """Extract one result column per CSS/XPath selector in query order.

    The default backend is pure-Python html5lib + cssselect2 + elementpath.
    Unsupported selectors raise before returning partial results; strict=False
    gives an empty column for unsupported selectors.
    """
    from .engine import extract_columns, validate_selector

    selectors = _normalise_queries(queries)
    if parser not in ("browser", "lxml"):
        raise ValueError("parser must be 'browser' or 'lxml'")
    if strict:
        for selector in selectors:
            validate_selector(selector, syntax, parser)
    root = _parse_source(html, encoding, content_type, url, parser)
    return extract_columns(root, selectors, strict=strict, syntax=syntax, parser=parser)


def extract_grouped(
    html,
    queries,
    groups,
    encoding=None,
    *,
    content_type=None,
    url=None,
    strict=True,
    syntax=None,
    parser="browser",
):
    """Extract flat columns and repeated container-scoped subfield columns.

    groups is an iterable of (container_selector, {subfield_name: selector})
    pairs. The return shape is (flat_columns, grouped), where grouped is
    [group][row][subfield][value].
    """
    from .engine import extract_columns, select_nodes, validate_selector

    if parser not in ("browser", "lxml"):
        raise ValueError("parser must be 'browser' or 'lxml'")
    selectors = _normalise_queries(queries)
    group_specs = [
        (container, list(subfields.items()) if hasattr(subfields, "items") else list(subfields))
        for container, subfields in groups
    ]
    if strict:
        for selector in selectors:
            validate_selector(selector, syntax, parser)
        for container, pairs in group_specs:
            validate_selector(container, syntax, parser)
            for _, selector in pairs:
                validate_selector(selector, syntax, parser)
    root = _parse_source(html, encoding, content_type, url, parser)
    flat = extract_columns(root, selectors, strict=strict, syntax=syntax, parser=parser)
    grouped = []
    for container_selector, pairs in group_specs:
        try:
            containers = select_nodes(root, container_selector, syntax, parser)
        except UnsupportedSelector:
            if strict:
                raise
            containers = []
        rows = []
        for container in containers:
            columns = extract_columns(
                container,
                [selector for _, selector in pairs],
                strict=strict,
                syntax=syntax,
                parser=parser,
            )
            rows.append(columns)
        grouped.append(rows)
    return flat, grouped


class Page:
    """Reusable declarative schema for extracting named fields and nested groups."""

    def __init__(self, *, strict=True, parser="browser"):
        if parser not in ("browser", "lxml"):
            raise ValueError("parser must be 'browser' or 'lxml'")
        self._strict = strict
        self._parser = parser
        self._fields = {}
        self._groups = {}
        self._validated = False

    @property
    def parser(self):
        return self._parser

    @property
    def field_names(self):
        return [*self._fields, *self._groups]

    def _add_field(self, name, selector, mode, separator=None, mapper=None, syntax=None):
        if name in self._fields or name in self._groups:
            raise ValueError(f"duplicate Page field/group name: {name!r}")
        self._fields[name] = {
            "selector": selector,
            "mode": mode,
            "separator": separator,
            "map": mapper,
            "syntax": syntax,
        }
        self._validated = False
        return self

    def field(self, name, selector, *, map=None, syntax=None):
        return self._add_field(name, selector, "first", mapper=map, syntax=syntax)

    def field_all(self, name, selector, *, map=None, syntax=None):
        return self._add_field(name, selector, "all", mapper=map, syntax=syntax)

    def field_join(self, name, selector, separator="", *, map=None, syntax=None):
        return self._add_field(name, selector, "join", separator, map, syntax)

    def _add_group(self, name, container, subfields, one, syntax=None):
        if name in self._fields or name in self._groups:
            raise ValueError(f"duplicate Page field/group name: {name!r}")
        parsed = {}
        for subname, spec in subfields.items():
            if isinstance(spec, tuple):
                selector = spec[0]
                mode = spec[1] if len(spec) > 1 else "first"
                separator = spec[2] if len(spec) > 2 else ""
            else:
                selector, mode, separator = spec, "first", ""
            if mode not in ("first", "all", "join"):
                raise ValueError(f"unsupported subfield cardinality: {mode!r}")
            parsed[subname] = {
                "selector": selector,
                "mode": mode,
                "separator": separator,
                "map": None,
                "syntax": syntax,
            }
        self._groups[name] = {
            "container": container,
            "subfields": parsed,
            "one": one,
            "syntax": syntax,
        }
        self._validated = False
        return self

    def many(self, name, container, subfields, *, syntax=None):
        return self._add_group(name, container, subfields, False, syntax)

    def one(self, name, container, subfields, *, syntax=None):
        return self._add_group(name, container, subfields, True, syntax)

    def check(self):
        from .engine import validate_selector

        fields = []
        for name, field in self._fields.items():
            try:
                validate_selector(field["selector"], field["syntax"], self._parser)
                fields.append(FieldReport(name, field["selector"], True))
            except UnsupportedSelector as exc:
                fields.append(FieldReport(name, field["selector"], False, str(exc)))
        groups = []
        for name, group in self._groups.items():
            try:
                validate_selector(group["container"], group["syntax"], self._parser)
                container = FieldReport(name + "<container>", group["container"], True)
            except UnsupportedSelector as exc:
                container = FieldReport(name + "<container>", group["container"], False, str(exc))
            subs = []
            for subname, field in group["subfields"].items():
                try:
                    validate_selector(field["selector"], field["syntax"], self._parser)
                    subs.append(FieldReport(subname, field["selector"], True))
                except UnsupportedSelector as exc:
                    subs.append(FieldReport(subname, field["selector"], False, str(exc)))
            groups.append((name, container, subs))
        return SchemaReport(fields, groups)

    def frost_schema(self):
        return {
            "fields": {name: field["selector"] for name, field in self._fields.items()},
            "groups": {
                name: (
                    group["container"],
                    {subname: field["selector"] for subname, field in group["subfields"].items()},
                )
                for name, group in self._groups.items()
            },
        }

    def extract(
        self, html, encoding=None, *, content_type=None, url=None, strict=None
    ):
        from .engine import extract_columns, select_nodes

        use_strict = self._strict if strict is None else strict
        if use_strict and not self._validated:
            self.check().raise_for_status()
            self._validated = True
        root = _parse_source(html, encoding, content_type, url, self._parser)
        names = list(self._fields)
        selectors = [self._fields[name]["selector"] for name in names]
        syntax_values = [self._fields[name]["syntax"] for name in names]
        columns = []
        for selector, field_syntax in zip(selectors, syntax_values):
            columns.extend(extract_columns(root, [selector], strict=use_strict, syntax=field_syntax, parser=self._parser))
        raw = {name: col for name, col in zip(names, columns)}
        groups_out = {}
        for name, group in self._groups.items():
            try:
                containers = select_nodes(root, group["container"], group["syntax"], self._parser)
            except UnsupportedSelector:
                if use_strict:
                    raise
                containers = []
            rows = []
            subnames = list(group["subfields"])
            for container in containers:
                row = {}
                for subname in subnames:
                    field = group["subfields"][subname]
                    col = extract_columns(
                        container,
                        [field["selector"]],
                        strict=use_strict,
                        syntax=field["syntax"],
                        parser=self._parser,
                    )[0]
                    row[subname] = _shape_value(col, field)
                rows.append(row)
            groups_out[name] = (rows[0] if rows else None) if group["one"] else rows
        return Item(self._fields, raw, groups_out)

    def extract_response(self, response, *, strict=None):
        forced = getattr(response, "_encoding", None)
        headers = getattr(response, "headers", None)
        content_type = headers.get("Content-Type") if headers is not None else None
        if isinstance(content_type, (bytes, bytearray)):
            content_type = bytes(content_type).decode("latin-1")
        return self.extract(
            response.body,
            forced,
            content_type=content_type,
            url=getattr(response, "url", None),
            strict=strict,
        )

    def extract_with_navigation(
        self, html, url, encoding=None, *, content_type=None,
        base_url=True, meta_refresh=True, scripting=True, strict=None,
    ):
        item = self.extract(html, encoding, content_type=content_type, url=url, strict=strict)
        nav = navigation(
            html, url, encoding, content_type=content_type,
            base_url=base_url, meta_refresh=meta_refresh, scripting=scripting,
        )
        return item, nav

    def __len__(self):
        return len(self._fields) + len(self._groups)

    def __repr__(self):
        return f"Page({', '.join(self._fields)})"


def _shape_value(values, field):
    mode = field["mode"]
    if mode == "all":
        value = list(values)
    elif mode == "join":
        value = field["separator"].join(values)
    else:
        value = values[0] if values else None
    mapper = field["map"]
    return mapper(value) if mapper is not None else value


def check(queries=None, groups=None, *, syntax=None, parser="browser"):
    if parser not in ("browser", "lxml"):
        raise ValueError("parser must be 'browser' or 'lxml'")
    page = Page(parser=parser)
    if hasattr(queries, "items"):
        for name, selector in queries.items():
            page.field(name, selector, syntax=syntax)
    else:
        for index, selector in enumerate(queries or []):
            if isinstance(selector, tuple):
                page.field(selector[0], selector[1], syntax=syntax)
            else:
                page.field(str(index), selector, syntax=syntax)
    for index, group in enumerate(groups or []):
        if len(group) == 2:
            container, subfields = group
            page.many(f"group[{index}]", container, subfields, syntax=syntax)
        elif len(group) == 3:
            name, container, subfields = group
            page.many(name, container, subfields, syntax=syntax)
        else:
            raise TypeError("group must be (container, subfields) or (name, container, subfields)")
    return page.check()


from .encoding import (
    autodetect_encoding,
    bom_encoding,
    codec_name,
    declared_encoding,
    decode,
    detect_encoding,
    resolve_label,
)


__all__ = [
    "Page", "Item", "UnsupportedSelector", "Navigation", "MetaRefresh",
    "navigation", "extract", "extract_grouped", "check", "FieldReport", "SchemaReport",
    "ValidationIssue", "ValidationReport", "FieldProcessingError", "ItemValidationError",
    "autodetect_encoding", "bom_encoding", "codec_name", "declared_encoding",
    "decode", "detect_encoding", "resolve_label", "__version__",
]
