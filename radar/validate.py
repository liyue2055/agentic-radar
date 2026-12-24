"""Pre-publish validation for the daily digest.

Blocks publishing when the generated digest shows the failure modes flagged
by the nightly reflection:
  - too many [no date] tags (model didn't extract dates the raw items had)
  - internal editorial notes leaking into the published sections
  - citations in later sections with no matching line in What happened
    (orphan citations / recall-lock violations)
  - raw item ids that appear nowhere in the digest (recall-gate
    violations: silently dropped items must instead be listed as
    "Rejected [id] — reason" in Missed / watch, or, for versioned
    release claims, "Watch [id] — need primary URL: reason")

Used by digest.py before it saves anything; on failure it exits non-zero so
the cron fails loud instead of publishing a broken digest.
"""
from __future__ import annotations

import re

MAX_NO_DATE = 2

# Snippets that are model-internal drafting artifacts, never publishable.
LEAK_PATTERNS = [
    re.compile(r, re.IGNORECASE)
    for r in [
        r"rhyme not shown",
        r"omitted; instead",
        r"\bINTERNAL\b",
        r"\bTODO\b",
        r"\bFIXME\b",
        r"note to (self|editor)",
        r"draft(ing)? (note|comment)",
        r"\{editor[-\s]?only\}",
    ]
]

ID_RE = re.compile(r"\[(\d{2,4})\]")
NO_DATE_RE = re.compile(r"\[no date\]", re.IGNORECASE)
NO_PRIMARY_RE = re.compile(r"\[no primary link\]", re.IGNORECASE)

# Hosts that ARE a primary source when they are an item's own URL
# (2026-11-08 reflection): an official changelog / docs / engineering
# blog / repo on one of these is the primary artifact itself, so a
# line citing that item must never be tagged [no primary link].
PRIMARY_HOSTS = (
    "github.blog", "github.com", "huggingface.co",
    "developers.openai.com", "openai.com", "platform.openai.com",
    "anthropic.com", "claude.com", "support.claude.com",
    "docs.cloud.google.com", "cloud.google.com", "ai.google.dev",
    "developers.google.com", "blog.google", "research.google.com",
    "mistral.ai", "ai.meta.com", "engineering.fb.com",
    "learn.microsoft.com", "azure.microsoft.com", "microsoft.com",
    # 2026-11-13 reflection: AWS What's New / Bedrock, Meta developer
    # docs, and AI Studio are primary surfaces too — [908] was falsely
    # called no-primary despite its AWS What's New + Bedrock card.
    "aws.amazon.com", "developers.meta.com", "aistudio.google.com",
    # 2026-12-10 reflection: MiniMax's own blog and UK official sources
    # are primary surfaces too — [1363] was falsely called no-primary
    # despite its minimax.io URL, and gov.uk (the CMA, and AISI via
    # aisi.gov.uk) could never pass the host gates at all.
    "minimax.io", "gov.uk",
    # 2026-12-13 reflection: Artificial Analysis is the named
    # evaluator gate 34 already requires as the primary source for
    # its own measurements — [1413][1414] (AA's Ember 1.1 model page
    # and article) were falsely flagged no-primary by gates 18/28/31
    # because the evaluator's own host was missing here.
    "artificialanalysis.ai",
    # 2026-12-16: Meta's official newsroom (about.fb.com) is the
    # primary surface for Muse launch announcements — the Dec 16
    # Muse India post was falsely flagged no-primary by gates
    # 28/29/30 because only engineering.fb.com was listed.
    "about.fb.com",
    # 2026-12-19: Meta's official research blog (research.meta.ai)
    # is the primary surface for Muse model releases — the Dec 19
    # Muse Glimmer 1.5 [1516] and Muse Video 2 / Image 2 [1514]
    # items both sit on it and were falsely flagged no-primary.
    "research.meta.ai",
    # 2026-12-24: METR (metr.org) is the evaluator's own surface for
    # its independent control assessment of Anthropic's agent
    # monitoring — the Dec 22 report [1584] sits on it and was
    # falsely flagged no-primary by gates 18/28/29/30/31, the same
    # pattern as the artificialanalysis.ai addition on 2026-12-13.
    "metr.org",
)

# Phrases in a raw summary that cite a primary source even when the
# item's own URL is a secondary report of it, e.g. [793] "Google Jules
# Turndown notice Oct 29" or [802] "rebuilt from Mistral's own
# deprecation page" (both falsely tagged [no primary link] on
# 2026-11-08).
PRIMARY_CITATION_RE = re.compile(
    r"(turndown|shutdown|deprecation|sunset)\s+notice"
    r"|\bown\s+(deprecation|shutdown|changelog|docs|documentation|release\s+notes)"
    r"|deprecation\s+page"
    r"|engineering\s+blog"
    r"|official\s+(changelog|release\s+notes|docs|documentation|blog|notice|announcement)"
    # 2026-11-13 reflection: a summary naming an official GitHub
    # release, an AWS What's New post, a Bedrock model card, or
    # Hugging Face model files / repo cites a primary source even
    # when the item URL is a secondary report — [903] GitHub release
    # v2.1.323, [908] AWS What's New + Bedrock card, and [911]
    # Mistral announcement + HF files were all falsely rejected as
    # "no primary".
    r"|github\s+release"
    r"|aws\s+what'?s\s+new"
    r"|bedrock\s+(model\s+)?card"
    r"|model\s+card"
    r"|hugging\s*face\s+(repo|files|model\s+files)"
    r"|model\s+files\s+on\s+hugging\s*face"
    r"|official\s+release\s+notes\s+on\s+github",
    re.IGNORECASE)


PRICE_RE = re.compile(r"\$\d")
# A price is primary-doc pricing when the raw item itself names a
# primary source for it (2026-11-14 reflection): an explicit
# "(primary ...)" citation, a primary source named in the summary,
# or an official blog / docs surface. Scoped to the pricing check
# only — it does not widen _raw_cites_primary for other gates.
PRIMARY_PRICING_RE = re.compile(
    r"\(primary\b"
    r"|primary[^.\n]{0,60}\bnamed\b"
    r"|official\s+(blog|docs|documentation)"
    r"|blog\.google"
    r"|meta\s+model\s+api\s+documentation",
    re.IGNORECASE)


def _is_primary_pricing(item) -> bool:
    """True when a raw item's $ pricing comes from a primary doc."""
    if not item:
        return False
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    if not PRICE_RE.search(text):
        return False
    return bool(_raw_cites_primary(item) or PRIMARY_PRICING_RE.search(text))


def _raw_cites_primary(item) -> bool:
    """True when a raw item itself carries / cites a primary source."""
    if not item:
        return False
    url = (item.get("url") or "").lower()
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    if host in PRIMARY_HOSTS or any(
            host == h or host.endswith("." + h) for h in PRIMARY_HOSTS):
        return True
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    return bool(PRIMARY_CITATION_RE.search(text))


def _sections(markdown: str) -> dict[str, str]:
    """Split digest markdown into its ## sections."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in markdown.splitlines():
        m = re.match(r"##\s+(.+)", line)
        if m:
            current = m.group(1).strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v) for k, v in sections.items()}


def check_digest(markdown: str, expected_ids=None, items=None,
                 prior_items=None) -> list[str]:
    """Return a list of blocking problems; empty means the digest is clean.

    expected_ids: raw item ids collected for the day. When given, every
    one must appear somewhere in the digest (recall gate).
    items: raw item dicts for the day. When given, the primary-URL
    propagation gate (section 7) can check [no primary link] tags
    against what the raw items actually cite.
    prior_items: raw item dicts from previous days. When given, the
    cross-day duplicate-lead gate (gate 33) can check today's leads
    against stories already collected — and, via the recall gate,
    already published — on earlier days.
    """
    problems: list[str] = []

    # 1. [no date] budget — raw items carry dates; the model must extract them.
    no_date = len(NO_DATE_RE.findall(markdown))
    if no_date > MAX_NO_DATE:
        problems.append(
            f"{no_date} [no date] tags (limit {MAX_NO_DATE}): "
            "dates were in the raw items, extraction failed"
        )

    # 2. Internal drafting notes leaked into publishable text.
    for line in markdown.splitlines():
        for pat in LEAK_PATTERNS:
            if pat.search(line):
                problems.append(
                    f"internal note leaked into digest: {line.strip()[:120]}"
                )
                break

    # 3. Recall lock: every id cited outside What happened must also be
    #    introduced there.
    sections = _sections(markdown)
    what_happened = sections.get("What happened", "")
    if what_happened:
        introduced = set(ID_RE.findall(what_happened))
        for name, body in sections.items():
            # Missed / watch is the rejection log (recall gate): ids listed
            # there as Rejected are accounted for, not orphan citations.
            # Watch appendix (2026-11-04 reflection) holds the overflow
            # beyond the top-3 Watch cap and is likewise a rejection log.
            if name in ("What happened", "Missed / watch", "Watch appendix"):
                continue
            for cited in set(ID_RE.findall(body)):
                if cited not in introduced:
                    problems.append(
                        f"orphan citation [{cited}] in '{name}': "
                        "no matching line in What happened"
                    )
    else:
        problems.append("digest has no 'What happened' section")

    # 4. Recall gate: every raw item id must appear somewhere — included
    #    in What happened or explicitly Rejected in Missed / watch.
    if expected_ids:
        present = set(ID_RE.findall(markdown))
        for eid in expected_ids:
            if str(eid) not in present:
                problems.append(
                    f"recall gate: raw item [{eid}] appears nowhere — "
                    "include it or list it as Rejected / Watch in Missed / watch"
                )

    # 6. Tag hygiene — dated primary for announced-live (2026-11-05
    #    reflection): an [announced-live] line tagged [no date] has no
    #    dated primary announcement, so it cannot carry announced-live.
    if what_happened:
        bullets = [ln for ln in what_happened.splitlines()
                   if ln.lstrip().startswith("- ")]
        for ln in bullets:
            if (re.search(r"\[announced-live\]", ln, re.IGNORECASE)
                    and re.search(r"\[no date\]", ln, re.IGNORECASE)):
                problems.append(
                    "tag hygiene: [announced-live] line also tagged "
                    f"[no date]: {ln.strip()[:120]} — announced-live "
                    "requires a dated primary announcement, "
                    "otherwise demote to Watch"
                )

    # 5. Lead / claimed-live primary gate (2026-11-02 reflection):
    #    never headline a [no primary link] item, and a claimed-live
    #    [announced-live] line must not also admit it has no primary link.
    #    Exception (2026-11-06 reflection): a safety-critical lead —
    #    a Preparedness / safety-framework Critical classification or
    #    exploit-benchmark (e.g. ExploitGym) results in its own line —
    #    may lead even if primary docs are pending; it still may not
    #    carry [announced-live] without a primary link (checked below).
    if what_happened:
        bullets = [ln for ln in what_happened.splitlines()
                   if ln.lstrip().startswith("- ")]
        safety_critical = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        if (bullets and re.search(r"\[no primary link\]", bullets[0], re.IGNORECASE)
                and not safety_critical.search(bullets[0])):
            problems.append(
                "lead gate: first What happened bullet is tagged "
                "[no primary link] — never headline a no-primary item; "
                "demote it to Watch"
            )
        for ln in bullets:
            if (re.search(r"\[announced-live\]", ln, re.IGNORECASE)
                    and re.search(r"\[no primary link\]", ln, re.IGNORECASE)):
                problems.append(
                    "claimed-live gate: [announced-live] line also tagged "
                    f"[no primary link]: {ln.strip()[:120]} — claimed-live "
                    "requires a primary URL / live-proof artifact, "
                    "otherwise demote to Watch"
                )

    # 8. Retirement / cutoff / billing primary-or-demote
    #    (2026-11-09 reflection): a single-source, no-primary item
    #    claiming a retirement, deprecation, shutdown, access cutoff,
    #    reroute, or billing / allowance / pricing change must not
    #    appear in What happened at all — demote it to Watch until a
    #    changelog / docs / help page is fetched. Multi-outlet
    #    secondary-only items keep the 2026-11-07 auto-promotion
    #    non-lead line, so this gate requires BOTH tags.
    if what_happened:
        category_re = re.compile(
            r"(retir|deprecat|shutdown|sunset|cutoff|cut-off"
            r"|reroute|re-route|billing|allowance|price change"
            r"|pricing change|loses .{0,30}access"
            r"|fails after|closed to new users)",
            re.IGNORECASE)
        safety_critical = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if (re.search(r"\[single source\]", ln, re.IGNORECASE)
                    and re.search(r"\[no primary link\]", ln, re.IGNORECASE)
                    and category_re.search(ln)
                    and not safety_critical.search(ln)):
                problems.append(
                    "primary-or-demote: single-source no-primary "
                    f"retirement / cutoff / billing line in What "
                    f"happened: {ln.strip()[:120]} — demote to Watch "
                    "until a linked changelog / docs page is fetched"
                )

    # 9. Model / weight launch primary gate (2026-11-10 reflection):
    #    a What happened bullet tagged [no primary link] that reports
    #    a weight drop / Hugging Face weights / open weights has
    #    neither a dated primary URL nor an artifact link (repo +
    #    license / weights hash / live catalog listing), so it must
    #    not appear in What happened at all — demote it to Watch
    #    until that primary + artifact is fetched. This supersedes
    #    the 2026-11-03 multi-endpoint exception for weight drops:
    #    on 2026-11-10 two such [links pending] rumour lines sat in
    #    What happened with no HF repo / license primary.
    if what_happened:
        weight_re = re.compile(
            r"(weights?|hugging\s*face|open[-\s]weights?)",
            re.IGNORECASE)
        safety_critical_9 = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if (NO_PRIMARY_RE.search(ln)
                    and weight_re.search(ln)
                    and not safety_critical_9.search(ln)):
                problems.append(
                    "model/weight gate: no-primary weight-launch "
                    f"line in What happened: {ln.strip()[:120]} — "
                    "model/weight launches require a dated primary "
                    "URL + artifact link; demote to Watch until "
                    "fetched"
                )

    # 7. Primary-URL propagation (2026-11-08 reflection): if a raw item
    #    itself carries or cites a primary source, its line must not be
    #    tagged [no primary link] — that tag would falsely claim the
    #    source is missing when the pipeline merely dropped the URL in
    #    summarising ([793] Jules turndown notice, [802] Mistral's own
    #    deprecation page). Bounce the digest back instead of
    #    publishing the false missing-source flag: propagate the
    #    primary URL, or send the item to the fetch queue.
    if items:
        by_id = {str(it["id"]): it for it in items}
        for line in markdown.splitlines():
            if not NO_PRIMARY_RE.search(line):
                continue
            for cited in ID_RE.findall(line):
                if _raw_cites_primary(by_id.get(cited)):
                    problems.append(
                        f"primary-url propagation: [{cited}] tagged "
                        "[no primary link] but its raw item cites a "
                        "primary source — propagate that primary URL "
                        "instead of publishing a false missing-source "
                        f"flag: {line.strip()[:120]}"
                    )

    # 10. Unverified-on-primary-pricing (2026-11-14 reflection):
    #     [unverified] is only for non-primary numbers, never for
    #     primary-doc pricing. On 2026-11-14 Hydrogen $1.50/$7.50
    #     (blog.google) and Ember $0.10/$0.50 (Meta docs) were both
    #     mis-tagged [unverified]; the unverified numbers were an
    #     AA index and a user count, not the prices.
    if items and what_happened:
        by_id_10 = {str(it["id"]): it for it in items}
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not (PRICE_RE.search(ln)
                    and re.search(r"\[unverified\]", ln, re.IGNORECASE)):
                continue
            for cited in ID_RE.findall(ln):
                if _is_primary_pricing(by_id_10.get(cited)):
                    problems.append(
                        "unverified-on-primary-pricing: "
                        f"[{cited}] tagged [unverified] on a line "
                        f"with primary-doc pricing: {ln.strip()[:120]} "
                        "— print primary-doc pricing bare; tag only "
                        "a genuinely non-primary number"
                    )

    # 11. Security / permission release promotion (2026-11-14
    #     reflection): a primary versioned release carrying a
    #     security fix or a permission-default change must appear
    #     in What happened, not be buried in Watch / Rejected.
    #     On 2026-11-14 [913] (zstd security fix + sandboxed-Bash
    #     permission flip) and [914] (exec --trust default-off in
    #     untrusted dirs) were both left in Watch.
    if items:
        introduced_11 = set(ID_RE.findall(what_happened)) if what_happened else set()
        version_re = re.compile(r"\bv?\d+\.\d+\.\d+\b")
        sec_perm_re = re.compile(
            r"(security|permission|--trust|untrusted|sandbox)",
            re.IGNORECASE)
        for it in items:
            text_11 = f"{it.get('title') or ''} {it.get('summary') or ''}"
            if not (_raw_cites_primary(it) and version_re.search(text_11)
                    and sec_perm_re.search(text_11)):
                continue
            if str(it["id"]) not in introduced_11:
                problems.append(
                    "security/permission release gate: primary "
                    f"versioned release [{it['id']}] with a security "
                    "or permission-default change is not in What "
                    "happened — auto-promote it instead of burying "
                    "it in Watch"
                )

    # 12. Single-source lead loophole (2026-11-15 reflection):
    #     existing single-source gates require BOTH [single source]
    #     AND [no primary link], so a [single source] lead whose raw
    #     item is a secondary report slips through when the second
    #     tag is omitted — [938] ChatGPT Wallet led as
    #     [announced-live] on a single secondary outlet with no
    #     OpenAI primary, then was used as firm fact in Where this
    #     points. Flag any [single source] What happened bullet
    #     whose cited raw items cite no primary source, regardless
    #     of the [no primary link] tag.
    if items and what_happened:
        by_id_12 = {str(it["id"]): it for it in items}
        safety_critical_12 = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not re.search(r"\[single source\]", ln, re.IGNORECASE):
                continue
            if safety_critical_12.search(ln):
                continue
            cited_12 = ID_RE.findall(ln)
            if cited_12 and not any(
                    _raw_cites_primary(by_id_12.get(c)) for c in cited_12):
                problems.append(
                    "single-source lead gate: [single source] line "
                    f"in What happened cites no primary source: "
                    f"{ln.strip()[:120]} — demote to Watch as a "
                    "priority fetch until a primary artifact or a "
                    "second independent source is fetched"
                )

    # 13. IPO / filing primary gate (2026-11-16 reflection):
    #     a What happened bullet making an IPO / securities-filing
    #     claim (ticker, share count, price range, pricing or
    #     first-trading date) requires a primary filing source in
    #     its cited raw items — an SEC/EDGAR or exchange filing
    #     link, not a secondary report that merely mentions a
    #     filing. On 2026-11-16 [953] Anthropic's IPO led second
    #     on an aggregator URL with no filing artifact, and its
    #     [unverified] ~6x demand was repeated in Why it matters.
    if items and what_happened:
        by_id_13 = {str(it["id"]): it for it in items}
        ipo_re = re.compile(
            r"(\bIPO\b|initial public offering|pricing .{0,30}trading"
            r"|first trading|price range .{0,40}shares)",
            re.IGNORECASE)
        filing_re = re.compile(
            r"(sec\.gov|edgar|\(primary[^)]*filing"
            r"|primary[^.\n]{0,40}(sec|edgar) filing)",
            re.IGNORECASE)

        def _cites_filing(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            if host == "sec.gov" or host.endswith(".sec.gov"):
                return True
            text = f"{item.get('title') or ''} {item.get('summary') or ''}"
            return bool(filing_re.search(text))

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not ipo_re.search(ln):
                continue
            cited_13 = ID_RE.findall(ln)
            if cited_13 and not any(
                    _cites_filing(by_id_13.get(c)) for c in cited_13):
                problems.append(
                    "ipo/filing gate: IPO / filing claim in What "
                    f"happened cites no primary filing source: "
                    f"{ln.strip()[:120]} — demote to Watch as a "
                    "priority fetch until an SEC/EDGAR or exchange "
                    "filing is fetched"
                )

    # 15. Single-source vendor benchmark attribution (2026-11-18
    #     reflection): a [single source] What happened bullet carrying
    #     a vendor benchmark score (a % or named-benchmark figure) must
    #     attribute it to the vendor in the bullet itself ("GitHub
    #     claims", "vendor-reported", ...) or tag it [unverified].
    #     On 2026-11-18 [995]'s 71.2% Terminal-Bench claim survived
    #     only on its "GitHub claims" wording; an unattributed score
    #     would read as independently verified fact.
    if what_happened:
        bench_re = re.compile(
            r"(\d+(?:\.\d+)?\s*%|terminal-bench|swe-bench|benchmark)",
            re.IGNORECASE)
        attrib_re = re.compile(
            r"(claims?|vendor[- ]reported|self[- ]reported"
            r"|according to (the )?(vendor|github|openai|google"
            r"|microsoft|anthropic|meta))",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not re.search(r"\[single source\]", ln, re.IGNORECASE):
                continue
            if not bench_re.search(ln):
                continue
            if attrib_re.search(ln) or re.search(
                    r"\[unverified\]", ln, re.IGNORECASE):
                continue
            problems.append(
                "vendor benchmark gate: [single source] line in "
                f"What happened carries a benchmark score with no "
                f"vendor attribution or [unverified] tag: "
                f"{ln.strip()[:120]} — attribute it to the vendor "
                "in the bullet or tag it [unverified]"
            )

    # 16. Freshness tag gate (2026-11-19 reflection): a What happened
    #     bullet whose cited raw item is dated more than 3 days before
    #     the digest day must carry an [older] tag — on 2026-11-19
    #     [1001] (Nov 12) and [1002] (Nov 13) ran flat alongside Nov 18
    #     news, a week stale with no freshness signal. (Items older
    #     than 7 days belong out of What happened entirely, per the
    #     digest prompt's freshness rule; this gate covers the 4–7
    #     day band that rule lets through untagged.)
    if items and what_happened:
        import datetime as _dt
        by_id_16 = {str(it["id"]): it for it in items}
        month_num = {m: i + 1 for i, m in enumerate(
            ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
             "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
        date_re_16 = re.compile(
            r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
            r"\s+(\d{1,2})\b")

        def _item_date(item):
            if not item:
                return None
            m = date_re_16.search(
                f"{item.get('title') or ''} {item.get('summary') or ''}")
            if not m:
                return None
            try:
                day_d = _dt.date.fromisoformat(str(item.get("day") or ""))
            except ValueError:
                return None
            year = day_d.year
            # A Dec date on an early-Jan digest day belongs to last year.
            if month_num[m.group(1)] == 12 and day_d.month == 1:
                year -= 1
            try:
                return _dt.date(year, month_num[m.group(1)],
                                int(m.group(2)))
            except ValueError:
                return None

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if re.search(r"\[older\]", ln, re.IGNORECASE):
                continue
            for cited in ID_RE.findall(ln):
                item_16 = by_id_16.get(cited)
                item_day = None
                try:
                    item_day = _dt.date.fromisoformat(
                        str((item_16 or {}).get("day") or ""))
                except ValueError:
                    item_day = None
                released = _item_date(item_16)
                if (item_day and released
                        and (item_day - released).days > 3):
                    problems.append(
                        "freshness gate: "
                        f"[{cited}] dated {released.isoformat()} is "
                        f"more than 3 days before the digest day but "
                        f"its What happened line carries no [older] "
                        f"tag: {ln.strip()[:120]} — tag it [older] "
                        "with its date or move it to Missed / watch"
                    )
                    break

    # 17. No-primary-link gate (2026-11-20 reflection): a What
    #     happened bullet tagged [no primary link] must not run as a
    #     lead — on 2026-11-20 [1014] (Codex 0.171.0) ran in What
    #     happened under its own [no primary link] flag, sourced to a
    #     remio.ai post rather than the OpenAI/GitHub release notes.
    #     Such a bullet belongs in Missed / watch until a primary
    #     source is fetched.
    if what_happened:
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if re.search(r"\[no primary link\]", ln, re.IGNORECASE):
                problems.append(
                    "no-primary-link gate: What happened line is "
                    f"tagged [no primary link]: {ln.strip()[:120]} "
                    "— demote it to Missed / watch until a primary "
                    "source is fetched"
                )

    # 18. Untagged no-primary gate (2026-11-21 reflection): gate 17
    #     only fires on an explicit [no primary link] tag, so a lead
    #     whose raw items cite no primary source evades it simply by
    #     omitting the tag — on 2026-11-21 all five What happened
    #     leads rested on secondary URLs (emergent.sh, gradually.ai,
    #     Medium, Dataconomy, Engadget) with no tag at all. Check the
    #     raw items directly: if none of a bullet's cited items cites
    #     a primary source, fail regardless of tags (safety-critical
    #     exception mirrors gates 12/17).
    if items and what_happened:
        by_id_18 = {str(it["id"]): it for it in items}
        safety_critical_18 = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if safety_critical_18.search(ln):
                continue
            cited_18 = ID_RE.findall(ln)
            if cited_18 and not any(
                    _raw_cites_primary(by_id_18.get(c)) for c in cited_18):
                problems.append(
                    "untagged no-primary gate: What happened line "
                    f"cites no primary source in its raw items: "
                    f"{ln.strip()[:120]} — tag it [no primary link] "
                    "and demote it to Missed / watch until a primary "
                    "source is fetched (gate 18)"
                )

    # 19. Claimed-official-source gate (2026-11-22 reflection):
    #     gate 18 accepts a summary phrase like "official docs" as
    #     citing a primary source, so a bullet can attribute a claim
    #     to an official docs/changelog/help source while its raw
    #     URL is a secondary report — on 2026-11-22 the lead [1031]
    #     claimed Daybreak sessions "in the official docs guide"
    #     (naming gpt-6-sol / gpt-5.6-cyber) on a news.sulat.com URL.
    #     When the bullet itself makes that attribution, require a
    #     cited raw item whose URL host IS a primary host.
    if items and what_happened:
        by_id_19 = {str(it["id"]): it for it in items}
        claimed_official_19 = re.compile(
            r"official\s+(docs|documentation|changelog|help|guide|"
            r"release\s+notes)",
            re.IGNORECASE)

        def _url_is_primary_host(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not claimed_official_19.search(ln):
                continue
            cited_19 = ID_RE.findall(ln)
            if cited_19 and not any(
                    _url_is_primary_host(by_id_19.get(c)) for c in cited_19):
                problems.append(
                    "claimed-official gate: What happened line "
                    "attributes a claim to an official source but "
                    f"no cited raw item has a primary-host URL: "
                    f"{ln.strip()[:120]} — fetch the official URL "
                    "itself or demote it to Missed / watch (gate 19)"
                )

    # 20. Bare claimed-source gate (2026-11-23 reflection):
    #     gate 19 only fires when the attribution says "official",
    #     so a bullet can cite a vendor source in bare form while
    #     its raw URL is a secondary report — on 2026-11-23 [1045]
    #     ran "per its launch post" on an explainx.ai URL, [1049]
    #     ran "per the Kimi blog" on a zicq.com URL, and [1043]
    #     ran "per its release notes via support.claude.com" on an
    #     aiweekly.co URL. When a bullet attributes a claim with
    #     "per its/the ... launch post / blog / release notes",
    #     require a cited raw item whose URL host IS a primary host.
    if items and what_happened:
        by_id_20 = {str(it["id"]): it for it in items}
        claimed_bare_20 = re.compile(
            r"per\s+(its|the)\s+[^.\n]{0,50}?"
            r"(launch\s+post|blog|release\s+notes)",
            re.IGNORECASE)

        def _url_is_primary_host_20(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not claimed_bare_20.search(ln):
                continue
            cited_20 = ID_RE.findall(ln)
            if cited_20 and not any(
                    _url_is_primary_host_20(by_id_20.get(c)) for c in cited_20):
                problems.append(
                    "bare claimed-source gate: What happened line "
                    "attributes a claim to a launch post / vendor "
                    "blog / release notes but no cited raw item "
                    f"has a primary-host URL: {ln.strip()[:120]} "
                    "— fetch the cited source URL itself or demote "
                    "it to Missed / watch (gate 20)"
                )

    # 21. Announced-status primary-host gate (2026-11-24 reflection):
    #     gates 18-20 accept a raw summary phrase like "official
    #     changelog" as citing a primary source, so a bullet can run
    #     as [announced-live] while every cited raw URL is a secondary
    #     host — on 2026-11-24 all three leads did this: [1055] on
    #     techcrunch.com, [1056] and [1058] on gradually.ai. For a
    #     bullet carrying an announcement-status tag, require a cited
    #     raw item whose URL host IS a primary host; a summary phrase
    #     no longer suffices.
    if items and what_happened:
        by_id_21 = {str(it["id"]): it for it in items}
        status_tag_21 = re.compile(
            r"\[(announced-live|announced-coming)\]", re.IGNORECASE)

        def _url_is_primary_host_21(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not status_tag_21.search(ln):
                continue
            cited_21 = ID_RE.findall(ln)
            if cited_21 and not any(
                    _url_is_primary_host_21(by_id_21.get(c)) for c in cited_21):
                problems.append(
                    "announced-status primary-host gate: What happened "
                    "line is tagged [announced-live]/[announced-coming] "
                    "but no cited raw item has a primary-host URL: "
                    f"{ln.strip()[:120]} — fetch the primary URL itself "
                    "or demote it to Missed / watch (gate 21)"
                )

    # 22. Announced-coming status-match gate (2026-11-25 reflection):
    #     a bullet tagged [announced-coming] whose cited raw summary
    #     says the thing is already in beta, launched, generally
    #     available or rolling out undersells a live status — on
    #     2026-11-24 [1055] and again on 2026-11-25 [1072] (Install as
    #     app, "beta on all plans") both ran as [announced-coming].
    #     Such a bullet must be retagged [announced-live].
    if items and what_happened:
        by_id_22 = {str(it["id"]): it for it in items}
        live_wording_22 = re.compile(
            r"\b(in beta|beta on|beta for|launched|launching|"
            r"generally available|now available|rolling out|"
            r"rolled out|live on|released)\b",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if "[announced-coming]" not in ln.lower():
                continue
            cited_22 = ID_RE.findall(ln)
            for c in cited_22:
                it22 = by_id_22.get(c)
                if not it22:
                    continue
                raw22 = f"{it22.get('title') or ''} {it22.get('summary') or ''}"
                if live_wording_22.search(raw22):
                    problems.append(
                        "announced-coming status-match gate: What "
                        f"happened line cites [{c}] whose raw summary "
                        "describes a beta / launched / available status "
                        f"but the bullet is tagged [announced-coming]: "
                        f"{ln.strip()[:120]} — retag it "
                        "[announced-live] (gate 22)"
                    )
                    break

    # 23. Safety-exemption pricing gate (2026-11-26 reflection):
    #     gates 12/18 exempt a safety-critical bullet (Preparedness
    #     Critical, exploit-class) from the no-primary demotion, but
    #     that exemption covers only the safety classification itself.
    #     On 2026-11-26 [1095] (GPT-6.2, Nov 17) headlined on an
    #     explainx.ai secondary blog, and its 20% price cut and cache
    #     discount rode the same exemption with no OpenAI primary.
    #     A safety-exempt bullet whose cited items cite no primary
    #     source must not also carry a pricing claim.
    if items and what_happened:
        by_id_23 = {str(it["id"]): it for it in items}
        safety_critical_23 = re.compile(
            r"(preparedness.{0,40}critical|critical.{0,40}preparedness"
            r"|exploitgym|cyber.{0,30}critical)",
            re.IGNORECASE)
        price_claim_23 = re.compile(
            r"(\$\d|price cut|priced\b|pricing|discount)",
            re.IGNORECASE)
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not safety_critical_23.search(ln):
                continue
            if not price_claim_23.search(ln):
                continue
            cited_23 = ID_RE.findall(ln)
            if cited_23 and not any(
                    _raw_cites_primary(by_id_23.get(c)) for c in cited_23):
                problems.append(
                    "safety-exemption pricing gate: What happened "
                    "line relies on the safety-critical exemption "
                    "but also carries a pricing claim with no "
                    f"primary source in its cited items: "
                    f"{ln.strip()[:120]} — strip the pricing claim "
                    "or demote it to Missed / watch until the vendor "
                    "primary is fetched (gate 23)"
                )

    # 24. Verified-percentage gate (2026-11-27 reflection):
    #     in Why it matters / Where this points, calling a percentage
    #     figure "verified" requires a cited item that records
    #     independent verification. On 2026-11-27 the digest called
    #     Anthropic's Rust-migration saving "a verified 70% CPU cut"
    #     [1108]: Anthropic verified behavioural parity against
    #     production traffic, but the 70% CPU / 20% TTFT savings are
    #     Anthropic's own numbers from its own post — parity
    #     verification is not independent measurement of the saving.
    #     Vendor-post numbers must be worded "vendor-reported".
    if items:
        by_id_24 = {str(it["id"]): it for it in items}
        verified_pct_24 = re.compile(
            r"verified[^.\n]{0,60}?\d+(?:\.\d+)?\s*%"
            r"|\d+(?:\.\d+)?\s*%[^.\n]{0,60}?verified",
            re.IGNORECASE)
        independent_24 = re.compile(
            r"independent(ly)?\s+(verif|benchmark|measur|test|audit)",
            re.IGNORECASE)
        for sec_name_24 in ("Why it matters", "Where this points"):
            body_24 = sections.get(sec_name_24, "")
            for ln in [b for b in body_24.splitlines()
                       if b.lstrip().startswith("- ")]:
                if not verified_pct_24.search(ln):
                    continue
                cited_24 = ID_RE.findall(ln)
                if cited_24 and any(
                        independent_24.search(
                            f"{(by_id_24.get(c) or {}).get('title') or ''} "
                            f"{(by_id_24.get(c) or {}).get('summary') or ''}")
                        for c in cited_24):
                    continue
                problems.append(
                    "verified-percentage gate: bullet calls a "
                    "percentage figure 'verified' but no cited item "
                    "records independent verification: "
                    f"{ln.strip()[:120]} — reword vendor-post numbers "
                    "as 'vendor-reported', not 'verified' (gate 24)"
                )

    # 25. Zero-primary lead slate gate (2026-11-28 reflection):
    #     gates 18/21 flag individual no-primary leads, but on
    #     2026-11-28 all three leads rested on secondary URLs
    #     (cybersecuritynews.com, ashutoshai.com, explainx.ai) and
    #     the digest still shipped via the hand-written fallback.
    #     A What happened slate in which NO bullet cites a raw item
    #     whose URL host is a primary host is a watch-only day:
    #     fail it outright so the leads are demoted to Missed /
    #     watch instead of headlining secondary reports. Unlike
    #     gate 18, a summary phrase citing a primary source does
    #     not satisfy this gate — the URL host itself must be
    #     primary (the gate 21 standard, applied slate-wide).
    if items and what_happened:
        by_id_25 = {str(it["id"]): it for it in items}

        def _url_is_primary_host_25(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        lead_lines_25 = [b for b in what_happened.splitlines()
                         if b.lstrip().startswith("- ")]
        if lead_lines_25 and not any(
                _url_is_primary_host_25(by_id_25.get(c))
                for ln in lead_lines_25 for c in ID_RE.findall(ln)):
            problems.append(
                "zero-primary lead slate gate: no What happened "
                "bullet cites a raw item with a primary-host URL — "
                "demote the leads to Missed / watch and publish a "
                "watch-only day until a primary source is fetched "
                "(gate 25)"
            )

    # 26. Orphan-lead interpretation gate (2026-11-29 reflection):
    #     a What happened bullet whose item ID appears in none of
    #     Why it matters, Connections or Where this points got a
    #     headline with no interpretation — on 2026-11-29 [1150]
    #     (MiniMax H3 Image, a release-notes listing) led with no
    #     analysis line and no weights/license artifact checked.
    #     Every lead must earn its place with at least one
    #     interpretation citation, or be demoted to Watch.
    if what_happened:
        interp_26 = "\n".join(
            sections.get(name, "") for name in
            ("Why it matters", "Connections", "Where this points"))
        interp_ids_26 = set(ID_RE.findall(interp_26))
        for ln in what_happened.splitlines():
            if not ln.lstrip().startswith("- "):
                continue
            for cited in ID_RE.findall(ln):
                if cited not in interp_ids_26:
                    problems.append(
                        "orphan-lead gate: "
                        f"[{cited}] leads in What happened but appears "
                        "in none of Why it matters, Connections or "
                        "Where this points — give it an interpretation "
                        "line or demote it to Watch (gate 26)"
                    )

    # 27. Bare changelog-attribution gate (2026-11-30 reflection):
    #     gates 19/20 require the word "official" or a launch post /
    #     blog / release-notes attribution, and gate 21 only fires on
    #     [announced-live]/[announced-coming] bullets, so a lead can
    #     cite a vendor changelog through a secondary URL by wording
    #     alone — on 2026-11-30 [1162] ran "per the Nov 23 changelog"
    #     on claude-news.today and [1157] cited the Gemini API
    #     changelog via ramadigital.id, neither tagged announced-live.
    #     A bare "per the ... changelog" attribution must cite a raw
    #     item whose URL host IS a primary host.
    if items and what_happened:
        by_id_27 = {str(it["id"]): it for it in items}
        claimed_changelog_27 = re.compile(
            r"per\s+the\s+[^.\n]{0,50}?changelog",
            re.IGNORECASE)

        def _url_is_primary_host_27(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not claimed_changelog_27.search(ln):
                continue
            cited_27 = ID_RE.findall(ln)
            if cited_27 and not any(
                    _url_is_primary_host_27(by_id_27.get(c)) for c in cited_27):
                problems.append(
                    "bare changelog-attribution gate: What happened "
                    "line attributes a claim to a changelog but no "
                    "cited raw item has a primary-host URL: "
                    f"{ln.strip()[:120]} — fetch the changelog itself "
                    "or demote it to Missed / watch (gate 27)"
                )

    # 28. Per-lead secondary-source tag gate (2026-12-01 reflection):
    #     gate 25 only fails a slate with NO primary-host lead, so a
    #     digest can headline secondary-only items untagged as long
    #     as one or two other leads are primary — on 2026-12-01 five
    #     of nine leads rested on secondary URLs alone ([1180]
    #     claude-news.today, [1182] techcrunch.com, [1179] cor.ax,
    #     [1172] gradually.ai, [1175] nrb.bg) with no [single source]
    #     tag. Every What happened bullet must either cite a raw
    #     item whose URL host IS a primary host, or carry the
    #     [single source] tag in the bullet itself.
    if items and what_happened:
        by_id_28 = {str(it["id"]): it for it in items}
        single_source_28 = re.compile(r"\[single source\]", re.IGNORECASE)

        def _url_is_primary_host_28(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            cited_28 = ID_RE.findall(ln)
            if not cited_28 or single_source_28.search(ln):
                continue
            if not any(_url_is_primary_host_28(by_id_28.get(c))
                       for c in cited_28):
                problems.append(
                    "per-lead secondary-source gate: What happened "
                    "line cites no raw item with a primary-host URL "
                    "and carries no [single source] tag: "
                    f"{ln.strip()[:120]} — fetch the primary source "
                    "or tag the lead [single source] (gate 28)"
                )

    # 29. Why-section secondary-source tag gate (2026-12-02 reflection):
    #     gate 28 disciplines What happened, but "Why it matters"
    #     bullets restate factual claims (specs, prices, dates) and
    #     can rest on weaker sourcing than the lead they interpret —
    #     on 2026-12-02 Ergo's Why bullet leaned on Reuters [1213]
    #     for the 1.1T / 55B-active / Trainium3 specs the primary
    #     AWS items do not state, saved only by a trailing [1217]
    #     cite. Every Why bullet must either cite a raw item whose
    #     URL host IS a primary host, or carry the [single source]
    #     tag in the bullet itself.
    why_it_matters = sections.get("Why it matters", "")
    if items and why_it_matters:
        by_id_29 = {str(it["id"]): it for it in items}
        single_source_29 = re.compile(r"\[single source\]", re.IGNORECASE)

        def _url_is_primary_host_29(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in why_it_matters.splitlines()
                   if b.lstrip().startswith("- ")]:
            cited_29 = ID_RE.findall(ln)
            if not cited_29 or single_source_29.search(ln):
                continue
            if not any(_url_is_primary_host_29(by_id_29.get(c))
                       for c in cited_29):
                problems.append(
                    "why-section secondary-source gate: Why it "
                    "matters line cites no raw item with a "
                    "primary-host URL and carries no [single source] "
                    f"tag: {ln.strip()[:120]} — cite the primary "
                    "source or tag the bullet [single source] "
                    "(gate 29)"
                )

    # 30. Where-section secondary-source tag gate (2026-12-03 reflection):
    #     gates 28/29 discipline What happened and Why it matters, but
    #     "Where this points" bullets make forward claims and can rest
    #     on weaker sourcing than either — on 2026-12-03 the bearish
    #     M4 bullet cited only [1242] (dataconomy.com) and [1233]
    #     (testingcatalog.com), no primary-host URL and no tag. Every
    #     Where bullet must either cite a raw item whose URL host IS
    #     a primary host, or carry the [single source] tag itself.
    where_this_points = sections.get("Where this points", "")
    if items and where_this_points:
        by_id_30 = {str(it["id"]): it for it in items}
        single_source_30 = re.compile(r"\[single source\]", re.IGNORECASE)

        def _url_is_primary_host_30(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in where_this_points.splitlines()
                   if b.lstrip().startswith("- ")]:
            cited_30 = ID_RE.findall(ln)
            if not cited_30 or single_source_30.search(ln):
                continue
            if not any(_url_is_primary_host_30(by_id_30.get(c))
                       for c in cited_30):
                problems.append(
                    "where-section secondary-source gate: Where this "
                    "points line cites no raw item with a "
                    "primary-host URL and carries no [single source] "
                    f"tag: {ln.strip()[:120]} — cite the primary "
                    "source or tag the bullet [single source] "
                    "(gate 30)"
                )

    # 31. Connections secondary-source tag gate (2026-12-04 reflection):
    #     gates 28-30 discipline What happened, Why it matters and
    #     Where this points, but Connections bullets assert a link
    #     between items and can rest entirely on secondary reports —
    #     on 2026-12-04 both connections ([1257]<->[1258] and
    #     [1243]<->[1258]) cited zero primary-host items, untagged.
    #     Every Connections bullet must either cite a raw item whose
    #     URL host IS a primary host, or carry the [single source]
    #     tag in the bullet itself.
    connections = sections.get("Connections", "")
    if items and connections:
        by_id_31 = {str(it["id"]): it for it in items}
        single_source_31 = re.compile(r"\[single source\]", re.IGNORECASE)

        def _url_is_primary_host_31(item) -> bool:
            if not item:
                return False
            url = (item.get("url") or "").lower()
            host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
            return host in PRIMARY_HOSTS or any(
                host == h or host.endswith("." + h) for h in PRIMARY_HOSTS)

        for ln in [b for b in connections.splitlines()
                   if b.lstrip().startswith("- ")]:
            cited_31 = ID_RE.findall(ln)
            if not cited_31 or single_source_31.search(ln):
                continue
            if not any(_url_is_primary_host_31(by_id_31.get(c))
                       for c in cited_31):
                problems.append(
                    "connections secondary-source gate: Connections "
                    "line cites no raw item with a "
                    "primary-host URL and carries no [single source] "
                    f"tag: {ln.strip()[:120]} — cite the primary "
                    "source or tag the bullet [single source] "
                    "(gate 31)"
                )

    # 32. Single-source lead follow-up gate (2026-12-05 reflection):
    #     a lead tagged [single source] in What happened rests on
    #     secondary sourcing, so the missing primary must be tracked
    #     as its own follow-up — on 2026-12-05 the Codex CLI 0.174.0
    #     lead [1261] rested on a secondary report of the official
    #     openai/codex GitHub release with no Missed / watch line
    #     queueing that fetch. Every [single source] lead must have a
    #     Missed / watch line citing the same item ID and naming the
    #     primary source to fetch (fetch / primary wording).
    if what_happened:
        missed_32 = sections.get("Missed / watch", "")
        single_source_32 = re.compile(r"\[single source\]", re.IGNORECASE)
        followup_32 = re.compile(r"fetch|primary", re.IGNORECASE)
        tracked_32 = set()
        for ln in [b for b in missed_32.splitlines()
                   if b.lstrip().startswith("- ")]:
            if followup_32.search(ln):
                tracked_32.update(ID_RE.findall(ln))
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not single_source_32.search(ln):
                continue
            for cited_32 in ID_RE.findall(ln):
                if cited_32 not in tracked_32:
                    problems.append(
                        "single-source lead follow-up gate: What "
                        f"happened lead [{cited_32}] is tagged "
                        "[single source] but has no Missed / watch "
                        "line citing it and naming the primary "
                        "source to fetch — add the tracked follow-up "
                        f"or verify the lead to primary: {ln.strip()[:120]} "
                        "(gate 32)"
                    )

    # 33. Cross-day duplicate-lead gate (2026-12-06 reflection):
    #     a story already covered on a previous day must not be re-led
    #     under a newly collected item ID — on 2026-12-06 both leads
    #     were repeats: Bedrock [1298] is the same AWS What's New URL
    #     that led on Dec 5 as [1277], and Gemini 4 Live [1299] is the
    #     Dec 2 launch Dec 5's digest itself called already covered
    #     and "not new". A lead fails when its item URL matches a
    #     prior day's item URL, or its title is a near-duplicate of a
    #     prior day's item title (token containment >= 0.7; titles
    #     whose version numbers differ are exempt, so a new point
    #     release of the same product is not a duplicate).
    if what_happened and items and prior_items:
        def _norm_url_33(u):
            return (u or "").strip().lower().rstrip("/")

        def _title_tokens_33(t):
            return set(re.findall(r"[a-z0-9]+", (t or "").lower()))

        def _versions_33(t):
            return set(re.findall(r"\d+\.\d+(?:\.\d+)?", (t or "").lower()))

        # 2026-12-12 reflection: containment alone false-positives on
        # scaffolding tokens — [1384] GPT-6.3 Astra flagged against
        # Oct 16's [285] GPT-6 Pro parallel agents on shared tokens
        # openai/gpt/6/pro/chatgpt/to/in (7/9) with no shared
        # distinctive token. A title near-duplicate must also share
        # at least three distinctive tokens outside stopwords and
        # vendor/product scaffolding; true repeats ([1391]/[1361]
        # sharing kimi, mythos, cyber, ranges) clear that bar easily.
        generic_33 = {
            "the", "a", "an", "to", "in", "on", "for", "and", "or",
            "of", "with", "by", "at", "from", "adds", "add", "new",
            "via", "per", "its", "it", "is",
            "openai", "anthropic", "google", "meta", "microsoft",
            "chatgpt", "gpt", "claude", "gemini", "codex", "pro",
            "plus",
        }

        def _distinctive_shared_33(a, b):
            return len((a & b) - generic_33) >= 3

        prior_urls_33 = {}
        prior_titles_33 = []
        for pit in prior_items:
            pu = _norm_url_33(pit.get("url"))
            if pu:
                prior_urls_33.setdefault(pu, pit)
            prior_titles_33.append(pit)
        items_by_id_33 = {str(it.get("id")): it for it in items}
        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            for cited_33 in ID_RE.findall(ln):
                it_33 = items_by_id_33.get(cited_33)
                if not it_33:
                    continue
                dup_33 = None
                url_33 = _norm_url_33(it_33.get("url"))
                # 2026-12-11 reflection: a URL match alone is not
                # enough — rolling pages (release changelogs such as
                # code.claude.com/docs/en/changelog) keep one URL for
                # every release, so [1367] v2.1.345 was flagged as a
                # repeat of Oct 26's [511] purely on URL. Require the
                # titles to also be near-duplicates (or title-less)
                # before a shared URL counts as the same story.
                url_dup_33 = None
                if url_33 and url_33 in prior_urls_33:
                    cand_33 = prior_urls_33[url_33]
                    ctoks_33 = _title_tokens_33(it_33.get("title"))
                    ptoks_33 = _title_tokens_33(cand_33.get("title"))
                    if not ctoks_33 or not ptoks_33 or (
                            (len(ctoks_33 & ptoks_33)
                             / min(len(ctoks_33), len(ptoks_33))) >= 0.7
                            and _distinctive_shared_33(ctoks_33, ptoks_33)):
                        url_dup_33 = cand_33
                if url_dup_33 is not None:
                    dup_33 = url_dup_33
                else:
                    toks_33 = _title_tokens_33(it_33.get("title"))
                    vers_33 = _versions_33(it_33.get("title"))
                    if toks_33:
                        for pit in prior_titles_33:
                            ptoks_33 = _title_tokens_33(pit.get("title"))
                            if not ptoks_33:
                                continue
                            pvers_33 = _versions_33(pit.get("title"))
                            if vers_33 and pvers_33 and vers_33 != pvers_33:
                                continue
                            containment_33 = (
                                len(toks_33 & ptoks_33)
                                / min(len(toks_33), len(ptoks_33)))
                            if (containment_33 >= 0.7
                                    and _distinctive_shared_33(
                                        toks_33, ptoks_33)):
                                dup_33 = pit
                                break
                if dup_33 is not None:
                    problems.append(
                        "cross-day duplicate-lead gate: What happened "
                        f"lead [{cited_33}] duplicates prior item "
                        f"[{dup_33.get('id')}] from {dup_33.get('day')} "
                        "already covered on a previous day — demote it "
                        "to Watch as background instead of re-leading "
                        f"it under a new item ID: {ln.strip()[:120]} "
                        "(gate 33)"
                    )

    # 34. Attributed-source URL gate (2026-12-07 reflection):
    #     a lead that credits a score, measurement or claim to a
    #     named evaluator/source must cite that source's own page,
    #     not a secondary retelling of it — on 2026-12-07 the M4
    #     lead [1305] credited Artificial Analysis with the 47
    #     Intelligence Index score while its raw item URL was
    #     insidechinaai.com, a third-party summary of AA's index,
    #     and the AA model page itself was still only a Watch fetch.
    #     When a What happened bullet names a known evaluator in a
    #     measurement context (score / index / benchmark / measured),
    #     at least one cited item's URL host must be that evaluator's
    #     own host, else the lead is demoted to Watch until fetched.
    if items and what_happened:
        evaluators_34 = {
            "artificial analysis": ("artificialanalysis.ai",),
            "hugging face": ("huggingface.co",),
            "arxiv": ("arxiv.org",),
            "edgar": ("sec.gov",),
        }
        measure_34 = re.compile(
            r"score|index|benchmark|measur|evaluat|rating", re.IGNORECASE)
        by_id_34 = {str(it["id"]): it for it in items}

        def _host_34(item):
            url = ((item or {}).get("url") or "").lower()
            return re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]

        for ln in [b for b in what_happened.splitlines()
                   if b.lstrip().startswith("- ")]:
            if not measure_34.search(ln):
                continue
            low_34 = ln.lower()
            for name_34, hosts_34 in evaluators_34.items():
                if name_34 not in low_34:
                    continue
                cited_34 = ID_RE.findall(ln)
                if not cited_34:
                    continue
                if not any(
                        _host_34(by_id_34.get(c)) == h
                        or _host_34(by_id_34.get(c)).endswith("." + h)
                        for c in cited_34 for h in hosts_34):
                    problems.append(
                        "attributed-source gate: What happened lead "
                        f"credits {name_34} with a measurement but "
                        "cites no raw item on that source's own host "
                        f"({', '.join(hosts_34)}) — fetch the "
                        "attributed source's own page or demote the "
                        f"lead to Watch: {ln.strip()[:120]} (gate 34)"
                    )

    # 14. Lead / Orphaned contradiction (2026-11-17 reflection):
    #     an item cannot lead in What happened and also be listed
    #     in the Orphaned section as deserving no further analysis —
    #     on 2026-11-17 [972] (llama.cpp Inkling 2) did both. Demote
    #     such an item to Watch / Orphaned only.
    if what_happened:
        orphaned = sections.get("Orphaned", "")
        if orphaned:
            lead_ids = set(ID_RE.findall(what_happened))
            for cited in set(ID_RE.findall(orphaned)):
                if cited in lead_ids:
                    problems.append(
                        "lead/orphaned gate: "
                        f"[{cited}] appears in both What happened "
                        "and the Orphaned section — a lead declared "
                        "analysis-free must be demoted to Watch / "
                        "Orphaned only, never published in both places"
                    )

    return sorted(set(problems))


if __name__ == "__main__":
    import sys

    day = sys.argv[1] if len(sys.argv) > 1 else None
    if not day:
        raise SystemExit("usage: validate.py YYYY-MM-DD")
    with open(f"../digests/{day}.md") as fh:
        text = fh.read()
    expected_ids = None
    items = None
    prior_items = None
    try:
        import os
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import db
        items = db.items_on(day)
        expected_ids = [str(it["id"]) for it in items]
        conn = db.connect()
        conn.row_factory = __import__("sqlite3").Row
        prior_items = [dict(r) for r in conn.execute(
            "SELECT * FROM items WHERE day < ?", (day,)).fetchall()]
        conn.close()
    except Exception:
        pass
    problems = check_digest(text, expected_ids=expected_ids, items=items,
                            prior_items=prior_items)
    if problems:
        print("VALIDATION FAILED:")
        for p in problems:
            print(f"  - {p}")
        sys.exit(1)
    print("digest passes validation")
