from mcp import Tool

from toolgrade.plans import CasePlan, plan_cases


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
    ]


def test_tool_without_arguments_gets_only_a_normal_case():
    tool = Tool(name="ping", input_schema={"type": "object"})

    assert plan_cases([tool]) == [CasePlan(tool)]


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

    assert plan_cases([tool]) == [CasePlan(tool)]
