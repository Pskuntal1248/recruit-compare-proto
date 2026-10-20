"""Contract tests for the REAL model paths using a mock chat model (no network).
Verifies parsing/coercion glue; says nothing about real model quality."""
import asyncio
import os
import sys

os.environ["PROTO_STUB"] = "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pipeline as P


class _Structured:
    def __init__(self, obj):
        self.obj = obj

    async def ainvoke(self, msgs):
        return self.obj


class MockChat:
    def __init__(self, obj):
        self.obj = obj

    def with_structured_output(self, schema):
        return _Structured(self.obj)


async def main():
    ok = 0

    out = await P.llm_propose(MockChat(P.RequirementList(requirements=[
        P.RequirementOut(id="req_python", tier="required", text="Python", canonical="python")])), "JD text")
    assert out[0]["tier"] == "nice", out
    ok += 1

    out = await P.llm_assess(MockChat(P.Assessment(state="amazing", quotes=[], reason="x")),
                             {"id": "req_python", "canonical": "python"}, {"skills": ["python"]})
    assert out["state"] == "cant_tell" and "coerced" in out["reason"], out
    ok += 1

    out = await P.llm_extract(MockChat(P.Facts(skills=["python"], evidence={"python": "Built APIs in Python"})),
                              "resume text")
    assert out["evidence"]["python"]["quote"] == "Built APIs in Python" \
        and out["evidence"]["python"]["term"] == "python", out
    ok += 1

    out = await P.llm_assess(MockChat(P.Assessment(state="supported", quotes=["q"], reason="direct")),
                             {"id": "req_python", "canonical": "python"}, {"skills": ["python"]})
    assert out["state"] == "supported" and out["quotes"] == ["q"], out
    ok += 1

    print("llm contract tests: %d/4 passed (mocked, no network)" % ok)


asyncio.run(main())
