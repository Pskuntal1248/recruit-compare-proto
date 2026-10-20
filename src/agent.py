# src/agent.py - recruitment comparison prototype (OFFLINE feasibility probe).
# Flow: ingest -> confirm requirements -> extract (cached) -> assess (cached)
#       -> code scoring -> worksheet; separate modes for decisions and Slack share.
import json
import os
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.config import get_store
from langgraph.graph import END, StateGraph

import pipeline as P
from parse import parse_bytes


class State(TypedDict, total=False):
    inputs: dict      # consumer form answers
    mode: str         # assess | decide | share
    source: str       # "live" | "stub" - platform convention: did real tools/models run
    files: list
    requirements: list
    confirmed: bool
    extracted: dict
    pending: list
    assessments: dict
    model_failures: list
    scores: dict
    breakdowns: dict
    share: dict
    result: dict      # what the consumer gets


def _normalize_files(inputs: dict) -> list:
    """Harness passes _files=[{name,data}]. The manifest 'resumes' file input arrives
    from Gravity in a shape that is only PARTIALLY documented (local runs read a file
    input as text); normalize the plausible shapes, and turn anything unknown into a
    named-failure row instead of crashing."""
    if inputs.get("_files"):
        return list(inputs["_files"])
    res = inputs.get("resumes")
    if res is None:
        return []
    if isinstance(res, str):
        return [{"name": "resume-upload.txt", "data": res.encode()}]
    if isinstance(res, dict):
        name = res.get("name") or res.get("filename") or "resume-upload"
        data = res.get("data") or res.get("content") or res.get("text") or ""
        if isinstance(data, str):
            data = data.encode()
        return [{"name": name, "data": data}]
    if isinstance(res, list):
        out = []
        for i, item in enumerate(res):
            if isinstance(item, str):
                out.append({"name": "resume-%d.txt" % (i + 1), "data": item.encode()})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("filename") or "resume-%d" % (i + 1)
                data = item.get("data") or item.get("content") or item.get("text") or ""
                if isinstance(data, str):
                    data = data.encode()
                out.append({"name": name, "data": data})
            else:
                out.append({"name": "resume-%d.unknown" % (i + 1), "data": b""})
        return out
    return [{"name": "resumes.unknown", "data": b""}]


async def graph(store=None):
    live = P.gateway_available()
    stub_mode = P.stub_enabled() and not live
    source = "live" if live else "stub"
    chat_model = None
    tools: dict[str, Any] = {}
    if live:
        # production shape: gateway model + gateway tools.
        # UNTESTED until a logged-in run; offline probes never reach this branch.
        from langchain_openai import ChatOpenAI
        chat_model = ChatOpenAI(model=P.GATEWAY_MODEL_ID,
                                base_url=os.environ["GRAVITY_LLM_URL"],
                                api_key=os.environ["GRAVITY_RUN_TOKEN"])
        try:
            import gravity  # platform-only package (hosted)
            tools = {t.name: t for t in await gravity.tools()}
        except ImportError:
            # gravity run / gravity dev: the package is absent; use the section-4 client
            from langchain_mcp_adapters.client import MultiServerMCPClient
            client = MultiServerMCPClient({"gravity": {
                "transport": "streamable_http",
                "url": os.environ["GRAVITY_GATEWAY_URL"],
                "headers": {"Authorization": "Bearer %s" % os.environ["GRAVITY_RUN_TOKEN"]},
            }})
            tools = {t.name: t for t in await client.get_tools()}  # exactly permissions.tools
    if os.environ.get("PROTO_FAKE_SLACK"):
        class _FakeSlack:
            name = "slack_send"
            async def ainvoke(self, args):
                if os.environ["PROTO_FAKE_SLACK"] == "reject":
                    return "APPROVAL_REJECTED: 'slack.send' was not approved, so it did not run"
                return json.dumps({"successful": True, "data": {"channel": args["channel"]}})
        tools = {"slack_send": _FakeSlack()}

    async def route(state: State):
        if not live and not stub_mode:
            # NEVER fake it: no gateway auth and no explicit test mode = named stop,
            # not silent stub output presented as a real assessment.
            return {"mode": "unavailable", "source": "none"}
        inp = state["inputs"]
        if inp.get("decisions"):
            m = "decide"
        elif inp.get("share"):
            m = "share"
        else:
            m = "assess"
        return {"mode": m, "source": source}

    async def unavailable(state: State):
        return {"result": {
            "status": "model_unavailable",
            "error": "No gateway credentials (GRAVITY_LLM_URL / GRAVITY_RUN_TOKEN) and no "
                     "explicit offline test mode (PROTO_STUB=1). Nothing was assessed; "
                     "this agent never substitutes the offline test double for real model "
                     "output. Run under `gravity login` + `gravity dev`, or set PROTO_STUB=1 "
                     "for fixture testing only."}}

    async def ingest(state: State):
        st = get_store()
        out = []
        for f in _normalize_files(state["inputs"]):
            pf = parse_bytes(f["name"], f["data"])
            if pf.status == "ok":
                # text goes to the store, NOT state: whole state is checkpointed per step
                await st.aput(("text",), pf.content_hash, {"text": pf.text})
            out.append({"name": pf.name, "status": pf.status, "hash": pf.content_hash,
                        "hidden_dropped": pf.hidden_spans_dropped, "error": pf.error})
        return {"files": out}

    async def requirements(state: State):
        inp = state["inputs"]
        if inp.get("confirmed_requirements"):
            reqs = P.parse_confirmed(inp["confirmed_requirements"])
            confirmed = True
        else:
            if chat_model is not None:
                try:
                    reqs = await P.llm_propose(chat_model, inp["jd"])
                except Exception as e:
                    return {"requirements": [], "confirmed": False, "result": {
                        "status": "error",
                        "error": "requirements proposal failed (model error: %s). "
                                 "Nothing was assessed." % str(e)[:200]}}
                if not reqs:
                    return {"requirements": [], "confirmed": False, "result": {
                        "status": "error",
                        "error": "model proposed zero requirements - check the JD input. "
                                 "Nothing was assessed."}}
            else:
                reqs = P.stub_propose(inp["jd"])
            confirmed = bool(inp.get("confirm_proposal"))
        if confirmed:
            st = get_store()
            await st.aput(("meta",), "requirements", {"requirements": reqs})
            return {"requirements": reqs, "confirmed": True}
        return {"requirements": reqs, "confirmed": False,
                "result": {"status": "awaiting_requirement_confirmation",
                           "proposed_requirements": reqs,
                           "note": "no candidate is assessed before requirements are confirmed"}}

    async def extract(state: State):
        st = get_store()
        budget = int(state["inputs"].get("extract_budget") or 10 ** 9)
        facts, pending, used, model_failed = {}, [], 0, []
        for f in state["files"]:
            if f["status"] != "ok":
                continue
            key = P.facts_key(f["hash"])
            hit = await st.aget(("facts",), key)
            if hit is not None:
                facts[f["hash"]] = hit.value
                continue
            if used >= budget:
                pending.append(f["name"])
                continue
            text = (await st.aget(("text",), f["hash"])).value["text"]
            try:
                if chat_model is not None:
                    fx = await P.llm_extract(chat_model, text)
                else:
                    fx = P.stub_extract(text)
            except Exception as e:
                # named failure, NEVER a stub substitute for a failed real call
                model_failed.append({"name": f["name"],
                                     "reason": "extraction model error: %s" % str(e)[:200]})
                continue
            fx["candidate"] = f["name"]
            await st.aput(("facts",), key, fx)
            P.log_call("extract", f["name"])
            facts[f["hash"]] = fx
            used += 1
        return {"extracted": facts, "pending": pending, "model_failures": model_failed}

    async def assess(state: State):
        st = get_store()
        reqs = state["requirements"]
        rhash = P.req_set_hash(reqs)
        out = {}
        failed_names = {f["name"] for f in state.get("model_failures", [])}
        for f in state["files"]:
            if f["status"] != "ok" or f["name"] in state["pending"] or f["name"] in failed_names:
                continue
            amap = {}
            try:
                for r in reqs:
                    key = P.assess_key(f["hash"], rhash, r["id"])
                    hit = await st.aget(("assessments",), key)
                    if hit is not None:
                        amap[r["id"]] = hit.value
                        continue
                    if chat_model is not None:
                        a = await P.llm_assess(chat_model, r, state["extracted"][f["hash"]])
                    else:
                        a = P.stub_assess(r, state["extracted"][f["hash"]], seed_salt=f["hash"])
                    a["req_id"] = r["id"]
                    await st.aput(("assessments",), key, a)
                    P.log_call("assess", f["name"] + "/" + r["id"])
                    amap[r["id"]] = a
            except Exception as e:
                # a failed real assessment excludes the candidate with a NAMED reason;
                # it never becomes a fabricated state or a stub substitute
                state["model_failures"].append(
                    {"name": f["name"], "reason": "assessment model error: %s" % str(e)[:200]})
                continue
            out[f["hash"]] = {"candidate": f["name"], "map": amap}
        return {"assessments": out, "model_failures": state.get("model_failures", [])}

    async def score_rank(state: State):
        reqs = state["requirements"]
        scores, breakdowns = {}, {}
        for h, entry in state["assessments"].items():
            scores[h] = P.score_candidate(reqs, entry["map"])
            breakdowns[h] = {r["id"]: entry["map"][r["id"]]["state"] for r in reqs}
        return {"scores": scores, "breakdowns": breakdowns}

    async def worksheet(state: State):
        reqs = state["requirements"]
        ranking = []
        for h in P.rank(state["scores"]):
            entry = state["assessments"][h]
            ranking.append({
                "candidate": entry["candidate"],
                "score": state["scores"][h],  # PROPOSAL formula - decision support, no cutoff
                "states": state["breakdowns"][h],
                "quotes": {r["id"]: entry["map"][r["id"]]["quotes"] for r in reqs},
            })
        metrics = {"state_counts": {}}
        for entry in state["assessments"].values():
            for a in entry["map"].values():
                metrics["state_counts"][a["state"]] = metrics["state_counts"].get(a["state"], 0) + 1
        caveats = []
        if state["source"] == "stub":
            caveats.append("SOURCE: STUB - offline test double, NO real AI was used; "
                           "output validates plumbing only, never matching quality")
        caveats += [
            "scores come from a PROPOSAL formula - not user-approved, no cutoff attached",
            "match states are model/stub proposals with quoted evidence; recruiter decides",
            "semantic quality of stub extraction is NOT measured - gateway runs are the boundary",
        ]
        return {"result": {
            "status": "complete" if not (state["pending"] or state.get("model_failures")) else "partial",
            "source": state["source"],
            "model_failures": state.get("model_failures", []),
            "requirements": reqs,
            "files": [{k: f[k] for k in ("name", "status", "error", "hidden_dropped")}
                      for f in state["files"]],
            "pending_files": state["pending"],
            "ranking": ranking,
            "metrics": metrics,
            "caveats": caveats,
        }}

    async def apply_decisions(state: State):
        st = get_store()
        known = {it.value.get("candidate") for it in await st.asearch(("facts",), limit=1000)}
        existing = await st.asearch(("decisions",), limit=1000)
        seq = len(existing)
        applied, rejected = [], []
        for d in json.loads(state["inputs"]["decisions"]):
            cand, dec = d.get("candidate"), d.get("decision")
            if dec not in ("shortlist", "hold", "pass"):
                rejected.append({"candidate": cand, "reason": "unknown decision '%s'" % dec})
                continue
            if cand not in known:
                rejected.append({"candidate": cand, "reason": "unknown candidate - not in extracted records"})
                continue
            seq += 1
            rec = {"candidate": cand, "decision": dec, "note": d.get("note", ""),
                   "recorded_at": datetime.now(timezone.utc).isoformat(), "seq": seq}
            # append-only audit: a new record every time, never an overwrite
            await st.aput(("decisions",), "%s|%04d" % (cand, seq), rec)
            applied.append(rec)
        audit = [it.value for it in await st.asearch(("decisions",), limit=1000)]
        audit.sort(key=lambda r: r["seq"])
        return {"result": {"status": "decisions_recorded", "applied": applied,
                           "rejected": rejected, "audit_trail": audit}}

    async def share_prep(state: State):
        st = get_store()
        meta = await st.aget(("meta",), "requirements")
        facts_items = await st.asearch(("facts",), limit=1000)
        if meta is None or not facts_items:
            return {"share": {}, "result": {"status": "nothing_to_share",
                                            "reason": "no completed comparison in the store"}}
        reqs = meta.value["requirements"]
        rhash = P.req_set_hash(reqs)
        names, scores, maps = {}, {}, {}
        for it in facts_items:
            chash = it.key.split("|")[0]
            names[chash] = it.value.get("candidate", chash)
            amap = {}
            for r in reqs:
                hit = await st.aget(("assessments",), P.assess_key(chash, rhash, r["id"]))
                if hit is not None:
                    amap[r["id"]] = hit.value
            if len(amap) == len(reqs):
                maps[chash] = amap
                scores[chash] = P.score_candidate(reqs, amap)
        if not scores:
            return {"share": {}, "result": {"status": "nothing_to_share",
                                            "reason": "no fully assessed candidates in the store"}}
        order = P.rank(scores)
        # code over cached assessments: recomposing the ranking makes ZERO model calls
        lines = ["Candidate comparison (top of ranking - full report in Gravity):"]
        for h in order[:3]:
            first_two = ", ".join("%s=%s" % (r["id"], maps[h][r["id"]]["state"]) for r in reqs[:2])
            lines.append("- %s: score %s (%s...)" % (names.get(h, h), scores[h], first_two))
        lines.append("%d candidates compared; no automatic rejection applied." % len(order))
        return {"share": {"channel": state["inputs"].get("share_channel", ""),
                          "text": "\n".join(lines)}}

    async def share_send(state: State):
        if "result" in state:  # nothing_to_share short-circuit
            return {}
        channel = state["share"].get("channel")
        if not channel:
            return {"result": {"status": "share_skipped",
                               "reason": "no channel chosen - a destination is never assumed"}}
        if "slack_send" not in tools:
            return {"result": {"status": "share_skipped",
                               "reason": "slack tool unavailable offline - hosted approval flow untested (boundary)"}}
        # GATED CALL LAST in its own node: nothing expensive or side-effecting before it,
        # because a resumed approval re-runs this node from its start.
        raw = await tools["slack_send"].ainvoke({"channel": channel,
                                                 "markdown_text": state["share"]["text"]})
        text = raw if isinstance(raw, str) else json.dumps(raw)
        if "APPROVAL_REJECTED" in text or "APPROVAL_TIMEOUT" in text:
            return {"result": {"status": "not_posted",
                               "detail": "approval declined or timed out - report stays in Gravity only"}}
        return {"result": {"status": "posted", "channel": channel}}

    wf = StateGraph(State)
    wf.add_node("route", route)
    wf.set_entry_point("route")
    wf.add_node("unavailable", unavailable)
    wf.add_edge("unavailable", END)
    wf.add_conditional_edges("route", lambda s: s["mode"],
                             {"assess": "ingest", "decide": "apply_decisions",
                              "share": "share_prep", "unavailable": "unavailable"})
    wf.add_node("ingest", ingest)
    wf.add_node("requirements", requirements)
    wf.add_conditional_edges("requirements", lambda s: "go" if s.get("confirmed") else "stop",
                             {"go": "extract", "stop": END})
    wf.add_node("extract", extract)
    wf.add_node("assess", assess)
    wf.add_node("score_rank", score_rank)
    wf.add_node("worksheet", worksheet)
    wf.add_edge("ingest", "requirements")
    wf.add_edge("extract", "assess")
    wf.add_edge("assess", "score_rank")
    wf.add_edge("score_rank", "worksheet")
    wf.add_edge("worksheet", END)
    wf.add_node("apply_decisions", apply_decisions)
    wf.add_edge("apply_decisions", END)
    wf.add_node("share_prep", share_prep)
    wf.add_node("share_send", share_send)
    wf.add_edge("share_prep", "share_send")
    wf.add_edge("share_send", END)
    # platform: compile() bare - platform injects checkpointer+store and would replace ours.
    # local harness: compile(store=FileStore) to mimic that injection.
    return wf.compile() if store is None else wf.compile(store=store)
