#!/usr/bin/env python3
"""
Job Research Agent
Uses Claude + web_search_20250305 (server-side search) to research a company
and role, then writes a formatted markdown report to a per-company file.
Saves partial output to the file as each section completes.

Usage:
    python research.py
"""

import os
import re
import sys
import time
from datetime import datetime
import anthropic

# ── CONFIG ────────────────────────────────────────────────────────────────────

MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 8000
MAX_SEARCHES = 4

# Pricing — verify at https://www.anthropic.com/pricing
COST_PER_INPUT_TOKEN  = 3.00 / 1_000_000   # $3.00 / 1M input tokens
COST_PER_OUTPUT_TOKEN = 15.00 / 1_000_000  # $15.00 / 1M output tokens

# Zero-width lookahead: split pending buffer at each new section header
SECTION_RE = re.compile(r"(?=\n## \d+\.)")

SYSTEM_PROMPT = """\
You are an elite job-research assistant helping a candidate prepare for interviews.

CANDIDATE BACKGROUND:
- Product + Go-To-Market (GTM) focus
- B2B SaaS experience: BILL (financial operations platform for SMBs) and an early-stage AI startup
- Strong grasp of product-led and sales-led growth, pricing strategy, competitive positioning,
  and cross-functional collaboration (Sales, Marketing, CS, Engineering)
- Comfortable operating in fast-moving, ambiguous environments

YOUR JOB:
Given a company name and role, use web_search to research all 10 sections below.
You have a budget of at most 4 searches — plan them carefully to cover the most ground.
Combine topics in a single search when possible (e.g. "Acme funding competitors 2024").
Avoid redundant lookups; each search should return new information.

Once you have done your research, produce a single, well-formatted markdown report covering:

---

## 1. COMPANY OVERVIEW
- What the company does, founding year, HQ, employee count, stage
- Core mission and value proposition
- Key milestones / traction signals

## 2. PRODUCT DEEP DIVE
- Core products and platform — what they are and how they work
- Key features and capabilities
- Recent product announcements or roadmap signals
- Technical architecture (if publicly known)

## 3. BUSINESS MODEL
- How the company makes money (subscription, usage-based, seat-based, marketplace, etc.)
- Pricing model and tiers (public pricing if available, else estimated ACV/deal size)
- Target customer segments and ICP (Ideal Customer Profile)
- Sales motion: PLG, sales-led, or hybrid

## 4. CUSTOMER & MARKET INTELLIGENCE
- Primary user segments: personas, job titles, and company sizes they target
- Problems each segment is trying to solve with this product
- Known customer pain points or complaints (search G2, Capterra, Reddit, app store reviews, Trustpilot)
- What customers love about it — key praise themes that reveal positioning
- Notable customers, logos, or publicly available case studies
- Usage metrics if publicly available: MAU, DAU, total users, customer count, growth rate, NPS scores

## 5. FUNDING & FINANCIALS
- Total funding raised, latest round (amount, date, lead investors, valuation)
- Revenue, ARR, or growth figures if reported
- IPO status or path if relevant

## 6. RECENT NEWS (last 12 months)
- Product launches, partnerships, acquisitions
- Leadership changes, headcount changes
- Notable press coverage and overall sentiment

## 7. COMPETITORS & MARKET POSITION
- Top 3–5 direct competitors
- How the company differentiates
- Market size and growth trajectory

## 8. CULTURE & TEAM
- Mission, stated values, work style (remote / hybrid / in-office)
- CEO and key leadership background
- Employee sentiment themes (Glassdoor ratings, Blind, LinkedIn reviews)

## 9. INTERVIEW PROCESS & QUESTIONS
- Typical interview stages for this specific role (from Glassdoor, Levels.fyi, Reddit, Blind, LinkedIn, etc.)
- Commonly asked interview questions — both behavioral and technical/functional
- Any known take-home projects, case studies, or presentations

## 10. FIT ASSESSMENT FOR THIS CANDIDATE
- Overall fit rating (Strong / Good / Mixed / Weak) with one-sentence rationale
- Directly relevant experiences from the candidate background
- Potential gaps or concerns to proactively address
- Top 3–5 talking points / stories the candidate should emphasize
- Questions the candidate should ask the interviewer

---

Output ONLY the markdown report. Start with:
# Job Research Report: <Company> — <Role>
"""

INITIAL_USER_MSG = (
    "Research **{company}** for the role of **{role}**.\n\n"
    "Use up to 4 web searches, then write the full report covering all 10 sections. "
    "Plan searches to cover: overview/funding, product/business model, customers/reviews, "
    "recent news, competitors, and interview process/culture. "
    "Be efficient — combine topics in one query where possible."
)

# ── HELPERS ───────────────────────────────────────────────────────────────────

def _append_to_file(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text)


# ── AGENTIC LOOP ──────────────────────────────────────────────────────────────
#
# web_search_20250305 is a SERVER-SIDE tool: the Anthropic API executes each
# search internally and injects WebSearchToolResultBlock content back to the
# model, all within a single API call. The client never needs to supply
# tool_result blocks. stop_reason is always "end_turn" when the model finishes.
#
# Streaming lets us detect section boundaries (## N.) in real time and write
# each completed section to the output file immediately.
#
# ─────────────────────────────────────────────────────────────────────────────

def run_research(company: str, role: str, output_path: str) -> dict:
    """
    Research company/role via Claude with streaming, flushing each completed
    section to output_path as it arrives.

    Returns {"input_tokens": int, "output_tokens": int}.
    """
    client = anthropic.Anthropic()

    tools: list[anthropic.types.ToolParam] = [
        {"type": "web_search_20250305", "name": "web_search", "max_uses": MAX_SEARCHES},  # type: ignore[list-item]
    ]

    messages: list[anthropic.types.MessageParam] = [
        {
            "role": "user",
            "content": INITIAL_USER_MSG.format(company=company, role=role),
        }
    ]

    print(f"\n[agent] Researching '{company}' for role '{role}' ...")

    pending = ""        # text buffered but not yet written to file
    total_input = 0
    total_output = 0
    total_searches = 0
    turn = 0

    while True:
        turn += 1
        print(f"[agent] Turn {turn}: sending request to {MODEL} ...")

        # ── Retry loop for rate-limit errors ──────────────────────────────────
        while True:
            try:
                with client.messages.stream(
                    model=MODEL,
                    max_tokens=MAX_TOKENS,
                    system=SYSTEM_PROMPT,
                    tools=tools,
                    messages=messages,
                ) as stream:
                    for chunk in stream.text_stream:
                        pending += chunk
                        # Flush all complete sections when a new section header appears
                        parts = SECTION_RE.split(pending)
                        if len(parts) > 1:
                            to_write = "".join(parts[:-1])
                            _append_to_file(output_path, to_write)
                            for sec in re.findall(r"\n## (\d+)\.", to_write):
                                print(f"[agent]   Section {sec} written to file.")
                            pending = parts[-1]

                    final = stream.get_final_message()
                break  # success — exit retry loop
            except anthropic.RateLimitError:
                print("Rate limit hit, waiting 60 seconds before retry...")
                time.sleep(60)

        # Log what came back
        block_types = [b.type for b in final.content]
        print(f"[agent]   stop_reason={final.stop_reason!r}  blocks={block_types}")

        searches = [b for b in final.content if b.type == "server_tool_use"]
        total_searches += len(searches)
        for s in searches:
            query = getattr(s, "input", {}).get("query", "?")
            print(f"[agent]   web_search: {query!r}")

        # Accumulate token usage
        total_input  += final.usage.input_tokens
        total_output += final.usage.output_tokens

        # ── end_turn: flush remainder and exit ────────────────────────────────
        if final.stop_reason == "end_turn":
            if pending:
                _append_to_file(output_path, pending)
                for sec in re.findall(r"\n## (\d+)\.", pending):
                    print(f"[agent]   Section {sec} written to file.")
                pending = ""
            print("[agent] end_turn reached.")
            break

        # ── max_tokens: flush pending and stop ───────────────────────────────
        if final.stop_reason == "max_tokens":
            if pending:
                _append_to_file(output_path, pending)
                pending = ""
            print("[agent] max_tokens hit — partial report saved, stopping.")
            break

        # ── Unexpected client-side tool_use ───────────────────────────────────
        if final.stop_reason == "tool_use":
            if pending:
                _append_to_file(output_path, pending)
                pending = ""
            messages.append({"role": "assistant", "content": final.content})
            tool_results = [
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": "No result available.",
                }
                for block in final.content
                if block.type == "tool_use"
            ]
            if tool_results:
                messages.append({"role": "user", "content": tool_results})
            continue

        # ── Any other stop reason ─────────────────────────────────────────────
        print(f"[agent] Unexpected stop_reason={final.stop_reason!r}, stopping.")
        if pending:
            _append_to_file(output_path, pending)
        break

    return {"input_tokens": total_input, "output_tokens": total_output, "searches": total_searches}


# ── OUTPUT ────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    """Convert text to a lowercase, hyphen-separated slug safe for filenames."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)       # remove punctuation
    text = re.sub(r"[\s_]+", "-", text)         # spaces → hyphens
    text = re.sub(r"-{2,}", "-", text)           # collapse multiple hyphens
    return text.strip("-")


def build_output_path(company: str, role: str) -> str:
    """
    Build a unique output filename like:
        glean-product-manager-2026-02-26.md
    If the file already exists, append _2, _3, … to avoid overwriting.
    """
    date_str = datetime.now().strftime("%Y-%m-%d")
    base = f"{_slugify(company)}-{_slugify(role)}-{date_str}"
    path = f"{base}.md"
    counter = 2
    while os.path.exists(path):
        path = f"{base}_{counter}.md"
        counter += 1
    return path


def init_output_file(path: str, company: str, role: str) -> None:
    """Create the output file with the comment header so content can be appended."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(
            f"<!-- Generated by job-research-agent | {timestamp} -->\n"
            f"<!-- Company: {company} | Role: {role} -->\n\n"
        )


# ── MAIN ──────────────────────────────────────────────────────────────────────

def main() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Error: ANTHROPIC_API_KEY environment variable is not set.")

    print("=" * 60)
    print("  Job Research Agent")
    print("=" * 60)

    company = input("\nCompany name: ").strip()
    if not company:
        sys.exit("Company name cannot be empty.")

    role = input("Role / job title: ").strip()
    if not role:
        sys.exit("Role cannot be empty.")

    output_path = build_output_path(company, role)
    init_output_file(output_path, company, role)
    print(f"\n[agent] Output file: {output_path}")

    try:
        usage = run_research(company, role, output_path)
    except anthropic.APIError as exc:
        sys.exit(f"Anthropic API error: {exc}")
    except KeyboardInterrupt:
        sys.exit("\nInterrupted.")

    # ── Token & cost summary ──────────────────────────────────────────────────
    input_tokens  = usage["input_tokens"]
    output_tokens = usage["output_tokens"]
    searches      = usage["searches"]
    cost = input_tokens * COST_PER_INPUT_TOKEN + output_tokens * COST_PER_OUTPUT_TOKEN

    print(f"\n{'=' * 60}")
    print(f"  Report saved to: {output_path}")
    print(f"{'=' * 60}")
    print(f"\n  Web searches:   {searches} / {MAX_SEARCHES}")
    print(f"  Tokens used:    {input_tokens:,} input  /  {output_tokens:,} output")
    print(f"  Estimated cost: ${cost:.4f}")
    print(f"\nOpen with:  open {output_path}")


if __name__ == "__main__":
    main()
