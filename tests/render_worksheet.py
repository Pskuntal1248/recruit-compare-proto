"""Render the real worksheet result into a visual artifact (markdown + PDF preview PNG).
Local preview only: hosted rendering is Gravity's corpus renderer, not this."""
import asyncio, json, os, sys
os.environ["PROTO_STUB"] = "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
FIX = os.path.join(ROOT, "fixtures")
FILES = ["c1_strong.txt","c2_paraphrase.txt","c3_negation.txt","c4_transferable.txt",
         "c5_thin.txt","c6_twocol.pdf","c7_injection.pdf","c8_fake.docx","c9_near_empty.txt"]

async def main():
    import agent
    from filestore import FileStore
    store = os.path.join(ROOT, ".render_store.json")
    if os.path.exists(store): os.remove(store)
    files = [{"name": n, "data": open(os.path.join(FIX, n), "rb").read()} for n in FILES]
    g = await agent.graph(store=FileStore(store))
    final = await g.ainvoke({"inputs": {"jd": open(os.path.join(FIX, "jd.txt")).read(),
                                        "_files": files, "confirm_proposal": True}})
    res = final["result"]
    req_ids = [r["id"] for r in res["requirements"]]

    md = ["# Candidate comparison - Backend Engineer (synthetic fixtures)", ""]
    md.append("**Status:** %s | **Source:** %s | Requirements confirmed by recruiter: yes" % (res["status"], res["source"]))
    md.append("")
    md.append("## Ranking (reading order - no rejection, no cutoff)")
    md.append("")
    md.append("| # | Candidate | Score* | " + " | ".join(req_ids) + " |")
    md.append("|---|---|---|" + "---|" * len(req_ids))
    for i, r in enumerate(res["ranking"], 1):
        md.append("| %d | %s | %.3f | %s |" % (i, r["candidate"], r["score"],
                  " | ".join(r["states"][q] for q in req_ids)))
    md.append("")
    md.append("*Score from PROPOSAL formula (not approved): must=2x nice=1x, supported=1.0, partial=0.5, cant_tell=0.25, not_demonstrated=0.0")
    md.append("")
    md.append("## Evidence quotes (top candidate)")
    top = res["ranking"][0]
    for q in req_ids:
        quotes = top["quotes"][q]
        md.append("- **%s** (%s): %s" % (q, top["states"][q], ("\x27%s\x27" % quotes[0]) if quotes else "no quote"))
    md.append("")
    md.append("## File outcomes")
    for f in res["files"]:
        line = "- %s: %s" % (f["name"], f["status"])
        if f["error"]: line += " - %s" % f["error"]
        if f["hidden_dropped"]: line += " (hidden spans dropped: %d)" % f["hidden_dropped"]
        md.append(line)
    md.append("")
    md.append("## Metrics")
    md.append("- state counts: %s" % json.dumps(res["metrics"]["state_counts"]))
    md.append("")
    md.append("## Caveats")
    for c in res["caveats"]:
        md.append("- " + c)
    text = "\n".join(md)
    open(os.path.join(ROOT, "probes", "worksheet.md"), "w").write(text)

    import pymupdf
    story = pymupdf.Story(html=text.replace("|", " | ").replace("\n", "<br>"))
    # simpler: render the markdown table as preformatted text for the preview
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=1191)  # A4 landscape-ish width
    rect = pymupdf.Rect(40, 40, 802, 1151)
    story = pymupdf.Story(html="<body style='font-family:monospace;font-size:9px'><pre>%s</pre></body>"
                          % text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    story.place(rect)
    story.draw(page)
    for p in story.place(rect):  # remaining pages if any
        page = doc.new_page(width=842, height=1191)
        story.draw(page)
    doc.save(os.path.join(ROOT, "probes", "worksheet_preview.pdf"))
    pix = doc[0].get_pixmap(dpi=110)
    pix.save("/downloads/worksheet_preview_p1.png")
    print("pages:", len(doc), "png saved")
    os.remove(store)

asyncio.run(main())
