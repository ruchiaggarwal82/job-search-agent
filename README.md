Job Search Agent
An AI-powered job research tool that uses Claude + web search to generate comprehensive company and role research reports in minutes.
What It Does
Given a company name and job title, the agent:

Runs up to 4 targeted web searches
Generates a full 10-section markdown research report
Streams output in real time, saving each section as it completes
Reports token usage and estimated cost at the end

Report Sections

Company Overview
Product Deep Dive
Business Model
Customer & Market Intelligence
Funding & Financials
Recent News (last 12 months)
Competitors & Market Position
Culture & Team
Interview Process & Common Questions
Fit Assessment for the Candidate

Setup
Prerequisites

Python 3.8+
An Anthropic API key

Install Dependencies
bashpip install anthropic
Set Your API Key
bashexport ANTHROPIC_API_KEY=your_api_key_here
Usage
bashpython research.py
You will be prompted to enter:

Company name (e.g. Brex)
Role / job title (e.g. Senior Product Manager)

The report is saved as a markdown file in the current directory:
brex-senior-product-manager-2026-03-13.md
If a file with that name already exists, it appends _2, _3, etc. to avoid overwriting.
Configuration
You can adjust the following constants at the top of research.py:
VariableDefaultDescriptionMODELclaude-sonnet-4-6Claude model to useMAX_TOKENS8000Max output tokens per responseMAX_SEARCHES4Max web searches per run
Cost
Each run uses approximately 5,000–10,000 tokens depending on the company and role. At current Sonnet pricing (~$3/1M input, $15/1M output), a typical run costs under $0.05.
The agent prints a cost summary after each run.
Output Example
==============================================================
  Job Research Agent
==============================================================

Company name: Brex
Role / job title: Senior Product Manager

[agent] Output file: brex-senior-product-manager-2026-03-13.md
[agent] Turn 1: sending request to claude-sonnet-4-6 ...
[agent]   web_search: 'Brex funding product 2025'
[agent]   Section 1 written to file.
...
[agent] end_turn reached.

==============================================================
  Report saved to: brex-senior-product-manager-2026-03-13.md
==============================================================

  Web searches:   4 / 4
  Tokens used:    6,842 input  /  3,201 output
  Estimated cost: $0.0685
Notes

Research output files (.md) are excluded from this repo via .gitignore
The candidate background in the system prompt is tailored for a B2B SaaS product + GTM profile — edit SYSTEM_PROMPT in research.py to customize for your background
