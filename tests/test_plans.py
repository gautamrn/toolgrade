from mcp import Tool

from toolgrade.plans import CasePlan, plan_cases

NO_TOOL_PLANS = [
    CasePlan(None, "no_tool", topic="an action"),
    CasePlan(None, "no_tool", topic="a piece of information"),
]


def test_deprecated_tools_are_not_targeted():
    old = Tool(name="old", description="Reads. DEPRECATED: Use new.", input_schema={})
    new = Tool(name="new", description="Lists deprecated APIs.", input_schema={})

    assert plan_cases([old, new]) == [CasePlan(new), *NO_TOOL_PLANS]


def test_plans_cover_normal_limits_and_missing_values():
    tool = Tool(
        name="links",
        input_schema={
            "properties": {
                "topic": {"type": "string"},
                "count": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["topic"],
        },
    )

    assert plan_cases([tool]) == [
        CasePlan(tool),
        CasePlan(tool, "boundary", "count", 1),
        CasePlan(tool, "boundary", "count", 10),
        CasePlan(tool, "missing_info", "topic"),
        *NO_TOOL_PLANS,
    ]


def test_tool_without_arguments_gets_only_a_normal_case():
    tool = Tool(name="ping", input_schema={"type": "object"})

    assert plan_cases([tool]) == [CasePlan(tool), *NO_TOOL_PLANS]


def test_limits_that_are_not_real_boundaries_are_ignored():
    tool = Tool(
        name="odd",
        input_schema={
            "properties": {
                "id": {
                    "type": "integer",
                    "minimum": -9007199254740991,
                    "maximum": 9007199254740991,
                },
                "text": {"type": "string", "minimum": 1},
                "anything": True,
            }
        },
    )

    assert plan_cases([tool]) == [CasePlan(tool), *NO_TOOL_PLANS]
