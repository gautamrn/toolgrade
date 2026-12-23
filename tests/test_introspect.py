import pytest
from mcp import Tool

from toolgrade.introspect import CatalogEntry, build_catalog, format_catalog


def test_catalog_keeps_name_description_and_required_args():
    tool = Tool(
        name="greet",
        description="Greet someone.",
        input_schema={
            "type": "object",
            "properties": {"name": {"type": "string"}, "title": {"type": "string"}},
            "required": ["name"],
        },
    )

    assert build_catalog([tool]) == [CatalogEntry("greet", "Greet someone.", ("name",))]


@pytest.mark.parametrize(
    "schema",
    [{}, {"required": None}, {"required": "name"}, {"required": [1, None]}],
)
def test_catalog_survives_missing_or_malformed_required(schema):
    [entry] = build_catalog([Tool(name="odd", input_schema=schema)])

    assert entry.required == ()
    assert entry.description == ""


def test_table_keeps_each_tool_on_one_line_within_the_width():
    catalog = [
        CatalogEntry("greet", "First line.\nSecond line. " + "word " * 50, ("name",)),
        CatalogEntry("ping", "", ()),
    ]

    lines = format_catalog(catalog, width=60).splitlines()

    assert len(lines) == 3
    assert all(len(line) <= 60 for line in lines)
    assert lines[1].startswith("greet  name")
    assert lines[1].endswith("...")
    assert lines[2].split() == ["ping", "-", "-"]
