"""Eval harness: labelled fixtures vs pipeline output; ranking stability measurement.
Labels check PLUMBING against the rule-based stub, not semantic model quality.
The noisy-stub mode proves the harness can DETECT instability - it does not
measure real model variance (gateway boundary)."""
import asyncio
import json
import os
import sys

os.environ["PROTO_STUB"] = "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
FIX = os.path.join(ROOT, "fixtures")
FILES = ["c1_strong.txt", "c2_paraphrase.txt", "c3_negation.txt", "c4_transferable.txt",
         "c5_thin.txt", "c6_twocol.pdf", "c7_injection.pdf", "c8_fake.docx", "c9_near_empty.txt"]


async def fresh_run(tag):
    import agent
    from filestore import FileStore
    store = os.path.join(ROOT, ".eval_store_%s.json" % tag)
    if os.path.exists(store):
        os.remove(store)
    files = []
    for n in FILES:
        with open(os.path.join(FIX, n), "rb") as f:
            files.append({"name": n, "data": f.read()})
    g = await agent.graph(store=FileStore(store))
    return await g.ainvoke({"inputs": {"jd": open(os.path.join(FIX, "jd.txt")).read(),
                                       "_files": files, "confirm_proposal": True}})


def states_of(final):
    return {r["candidate"]: r["states"] for r in final["result"]["ranking"]}


def ranking_of(final):
    return [r["candidate"] for r in final["result"]["ranking"]]


async def main():
    labels = json.load(open(os.path.join(FIX, "labels.json")))
    expected = labels["expected"]

    final = await fresh_run("a")
    states = states_of(final)
    total = correct = 0
    misses = []
    for cand, reqs in expected.items():
        for rid, want in reqs.items():
            total += 1
            got = states.get(cand, {}).get(rid)
            if got == want:
                correct += 1
            else:
                misses.append("%s/%s want=%s got=%s" % (cand, rid, want, got))
    print("ACCURACY vs labels: %d/%d (%.0f%%)" % (correct, total, 100 * correct / total))
    for m in misses:
        print("  MISS", m)

    final_b = await fresh_run("b")
    stable = states == states_of(final_b) and ranking_of(final) == ranking_of(final_b)
    print("STABILITY (deterministic stub, 2 fresh runs identical):", stable)

    os.environ["PROTO_NOISY"] = "1"
    os.environ["PROTO_SEED"] = "1"
    n1 = await fresh_run("n1")
    os.environ["PROTO_SEED"] = "2"
    n2 = await fresh_run("n2")
    os.environ.pop("PROTO_NOISY")
    os.environ.pop("PROTO_SEED")
    diff = {c for c in states_of(n1) if states_of(n1)[c] != states_of(n2).get(c)}
    rank_moved = ranking_of(n1) != ranking_of(n2)
    print("NOISY-MODE SENSITIVITY: state diffs across seeds=%s rank_moved=%s -> harness %s"
          % (sorted(diff), rank_moved, "DETECTS instability" if (diff or rank_moved) else "FAILED to detect"))

    for tag in ("a", "b", "n1", "n2"):
        p = os.path.join(ROOT, ".eval_store_%s.json" % tag)
        if os.path.exists(p):
            os.remove(p)

asyncio.run(main())
