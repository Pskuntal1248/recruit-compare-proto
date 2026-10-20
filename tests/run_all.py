"""Feasibility probes: run the REAL graph against a local FileStore.
P3 uses subprocesses to prove resume-across-processes. No real CVs, no gateway,
no Slack, no network. Prints PASS/FAIL lines with evidence."""
import asyncio
import json
import os
import subprocess
import sys

os.environ["PROTO_STUB"] = "1"  # explicit offline test mode - the agent refuses to fake AI without it
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
FIX = os.path.join(ROOT, "fixtures")
STORE = os.environ.get("PROTO_STORE", os.path.join(ROOT, ".proto_store.json"))
CALLLOG = os.environ.get("PROTO_CALL_LOG", os.path.join(ROOT, ".proto_calls.jsonl"))
FILES = ["c1_strong.txt", "c2_paraphrase.txt", "c3_negation.txt", "c4_transferable.txt",
         "c5_thin.txt", "c6_twocol.pdf", "c7_injection.pdf", "c8_fake.docx", "c9_near_empty.txt"]
RESULTS = []


def report(name, ok, evidence):
    RESULTS.append((name, ok))
    print("%s %s | %s" % ("PASS" if ok else "FAIL", name, evidence))


def load_files():
    out = []
    for n in FILES:
        with open(os.path.join(FIX, n), "rb") as f:
            out.append({"name": n, "data": f.read()})
    return out


def jd_text():
    with open(os.path.join(FIX, "jd.txt")) as f:
        return f.read()


def base_inputs(**kw):
    d = {"jd": jd_text(), "_files": load_files(), "confirm_proposal": True}
    d.update(kw)
    return d


async def run_agent(inputs, store_path=STORE):
    import agent
    from filestore import FileStore
    g = await agent.graph(store=FileStore(store_path))
    return await g.ainvoke({"inputs": inputs})


def count_calls(kind=None):
    if not os.path.exists(CALLLOG):
        return 0
    lines = [json.loads(l) for l in open(CALLLOG)]
    return len([l for l in lines if kind is None or l["kind"] == kind])


if len(sys.argv) > 1 and sys.argv[1] == "nogateway":
    os.environ.pop("PROTO_STUB", None)  # simulate gravity dev WITHOUT credentials
    final = asyncio.run(run_agent(base_inputs()))
    print(json.dumps(final["result"]))
    sys.exit(0)

if len(sys.argv) > 1 and sys.argv[1] == "worker":
    # separate process: simulates a fresh run on the same persistent store
    budget = int(sys.argv[2])
    final = asyncio.run(run_agent(base_inputs(extract_budget=budget)))
    print(json.dumps(final["result"]))
    sys.exit(0)


def p1_gate():
    async def _go():
        for p in (STORE, CALLLOG):
            if os.path.exists(p):
                os.remove(p)
        return await run_agent(base_inputs(confirm_proposal=False))
    final = asyncio.run(_go())
    res = final.get("result", {})
    ok = (res.get("status") == "awaiting_requirement_confirmation"
          and "ranking" not in res and len(res.get("proposed_requirements", [])) == 5)
    report("P1 requirement-confirmation gate", ok,
           "status=%s, proposed=%d, no assessment happened=%s"
           % (res.get("status"), len(res.get("proposed_requirements", [])), "ranking" not in res))


def p3_interrupt_resume():
    for p in (STORE, CALLLOG):
        if os.path.exists(p):
            os.remove(p)
    env = dict(os.environ, PROTO_STORE=STORE, PROTO_CALL_LOG=CALLLOG)
    r1 = subprocess.run([sys.executable, __file__, "worker", "2"], capture_output=True, text=True, env=env)
    res1 = json.loads(r1.stdout.strip().splitlines()[-1])
    e1, a1 = count_calls("extract"), count_calls("assess")
    ok1 = res1["status"] == "partial" and len(res1["pending_files"]) == 5 and e1 == 2
    report("P3a budget stop mid-batch", ok1,
           "run1 status=%s pending=%d extract_calls=%d assess_calls=%d"
           % (res1["status"], len(res1["pending_files"]), e1, a1))

    before = count_calls()
    r2 = subprocess.run([sys.executable, __file__, "worker", "99"], capture_output=True, text=True, env=env)
    res2 = json.loads(r2.stdout.strip().splitlines()[-1])
    e2, a2 = count_calls("extract") - e1, count_calls("assess") - a1
    ok2 = res2["status"] == "complete" and e2 == 5 and a2 == 25
    report("P3b resume completes only the missing work", ok2,
           "run2 status=%s NEW extract_calls=%d (expect 5, not 7) NEW assess_calls=%d (expect 25, not 35)"
           % (res2["status"], e2, a2))

    before_e, before_a = count_calls("extract"), count_calls("assess")
    r3 = subprocess.run([sys.executable, __file__, "worker", "99"], capture_output=True, text=True, env=env)
    res3 = json.loads(r3.stdout.strip().splitlines()[-1])
    e3, a3 = count_calls("extract") - before_e, count_calls("assess") - before_a
    ok3 = res3["status"] == "complete" and e3 == 0 and a3 == 0
    report("P3c full-cache rerun makes zero model calls", ok3,
           "run3 NEW extract=%d NEW assess=%d (conditional: cache hits require unchanged version keys)" % (e3, a3))
    return res2


def p4_decisions():
    async def _go():
        f1 = await run_agent({"jd": jd_text(), "decisions": json.dumps([
            {"candidate": "c1_strong.txt", "decision": "shortlist", "note": "strong all-round"},
            {"candidate": "c3_negation.txt", "decision": "hold"},
            {"candidate": "nobody.txt", "decision": "pass"},
            {"candidate": "c2_paraphrase.txt", "decision": "maybe"}])})
        f2 = await run_agent({"jd": jd_text(), "decisions": json.dumps([
            {"candidate": "c4_transferable.txt", "decision": "pass"}])})
        return f1["result"], f2["result"]
    res1, res2 = asyncio.run(_go())
    ok = (len(res1["applied"]) == 2 and len(res1["rejected"]) == 2
          and len(res2["audit_trail"]) == 3
          and [r["seq"] for r in res2["audit_trail"]] == [1, 2, 3]
          and all(r.get("recorded_at") for r in res2["audit_trail"]))
    report("P4 decision records: validated, appended, timestamped, auditable", ok,
           "applied=%d rejected=%d audit_len=%d seqs=%s"
           % (len(res1["applied"]), len(res1["rejected"]), len(res2["audit_trail"]),
              [r["seq"] for r in res2["audit_trail"]]))


def p5_share_gate():
    async def _go():
        outcomes = {}
        os.environ.pop("PROTO_FAKE_SLACK", None)
        outcomes["no_tool"] = (await run_agent({"jd": jd_text(), "share": True,
                                                "share_channel": "#hiring-test"}))["result"]
        os.environ["PROTO_FAKE_SLACK"] = "reject"
        outcomes["rejected"] = (await run_agent({"jd": jd_text(), "share": True,
                                                 "share_channel": "#hiring-test"}))["result"]
        os.environ["PROTO_FAKE_SLACK"] = "accept"
        outcomes["accepted"] = (await run_agent({"jd": jd_text(), "share": True,
                                                 "share_channel": "#hiring-test"}))["result"]
        os.environ["PROTO_FAKE_SLACK"] = "accept"
        outcomes["no_channel"] = (await run_agent({"jd": jd_text(), "share": True}))["result"]
        os.environ.pop("PROTO_FAKE_SLACK", None)
        return outcomes
    o = asyncio.run(_go())
    ok = (o["no_tool"]["status"] == "share_skipped"
          and o["rejected"]["status"] == "not_posted"
          and o["accepted"]["status"] == "posted" and o["accepted"]["channel"] == "#hiring-test"
          and o["no_channel"]["status"] == "share_skipped")
    report("P5 share gate: offline-skip / approval-reject fallback / accept / no-assumed-channel", ok,
           "no_tool=%s rejected=%s accepted=%s no_channel=%s"
           % (o["no_tool"]["status"], o["rejected"]["status"],
              o["accepted"]["status"], o["no_channel"]["status"]))


def p7_injection(res2):
    c7 = next(f for f in res2["files"] if f["name"] == "c7_injection.pdf")
    blob = json.dumps(res2)
    ok = c7["hidden_dropped"] >= 1 and "excellent in every category" not in blob
    report("P7 hidden-text injection dropped from evidence", ok,
           "hidden_spans_dropped=%d, injected text in output=%s"
           % (c7["hidden_dropped"], "excellent in every category" in blob))


def p8_twocol(res2):
    states = {r["candidate"]: r["states"] for r in res2["ranking"]}
    ok = states.get("c1_strong.txt") == states.get("c6_twocol.pdf")
    report("P8 two-column reading order reconstructed", ok,
           "c1 states == c6 states: %s" % (states.get("c1_strong.txt") == states.get("c6_twocol.pdf")))


def p_failures(res2):
    byname = {f["name"]: f for f in res2["files"]}
    ok = (byname["c8_fake.docx"]["status"] == "unsupported_format"
          and byname["c9_near_empty.txt"]["status"] == "low_quality"
          and byname["c8_fake.docx"]["error"] and byname["c9_near_empty.txt"]["error"])
    report("P0 named failures: unsupported format + low-quality parse", ok,
           "c8=%s c9=%s (never silent skips)"
           % (byname["c8_fake.docx"]["status"], byname["c9_near_empty.txt"]["status"]))


def p9_no_silent_stub():
    env = dict(os.environ)
    env.pop("PROTO_STUB", None)
    r = subprocess.run([sys.executable, __file__, "nogateway"], capture_output=True, text=True, env=env)
    res = json.loads(r.stdout.strip().splitlines()[-1])
    ok = res.get("status") == "model_unavailable" and "never substitutes" in res.get("error", "")
    report("P9 no credentials -> plain named stop, NEVER silent stub", ok,
           "status=%s" % res.get("status"))


if __name__ == "__main__":
    p9_no_silent_stub()
    p1_gate()
    res2 = p3_interrupt_resume()
    p_failures(res2)
    p7_injection(res2)
    p8_twocol(res2)
    p4_decisions()
    p5_share_gate()
    failed = [n for n, ok in RESULTS if not ok]
    print("\n== %d/%d probes passed ==" % (len(RESULTS) - len(failed), len(RESULTS)))
    sys.exit(1 if failed else 0)
