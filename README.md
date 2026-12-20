# Roadmap Underwriter

**Underwrite your roadmap bets, then monitor them like a loan book.**

**[Try the demo →](https://pontusproteus.github.io/roadmap-underwriter/)** No install or sign-up needed.

Every product tool now links roadmap items to evidence *at the moment they're created*. Then nobody checks again. Three months later the competitor has shipped it, the epic is 3× over estimate, and the demand signal has gone quiet — but the item is still sitting in "Next" with the same confidence it had in planning.

Roadmap Underwriter treats each roadmap item the way a lender treats a loan:

1. **Underwrite** — an agent builds the case for each bet: the evidence, the *assumptions it depends on*, a risk rating and a confidence score.
2. **Monitor** — agents keep watching your sources (Jira, GitHub, the web) and re-test those assumptions continuously.
3. **Flag** — when the case weakens, the item is flagged *with the reasons and the evidence*, before your next planning cycle rather than after it.

> Built by a product leader who shipped agentic AI credit underwriting into production — applying the same discipline to product bets.

---

## The problem

| What tools do today | What actually goes wrong |
|---|---|
| Attach feedback/evidence when an idea is created | Evidence goes stale; nobody re-checks it |
| Score items once (RICE, ICE, etc.) | Scores are frozen at planning time |
| Sync delivery status from Jira | Delivery *risk* to the original business case is invisible |
| Generate roadmaps with AI | Assumptions behind each item are implicit and never stated |

The hidden failure isn't a lack of evidence. It's **unstated assumptions that quietly stop being true.**

## Who it's for

- **Heads of Product / CPOs** who need to defend a roadmap to leadership and want to know which bets are weakening *before* the quarterly review.
- **PMs** inheriting a roadmap who need to see what it was actually betting on.
- **Small product teams** without a research ops function.

## How it works

```
 Existing artefacts            Connectors (MCP)
 (roadmap, PRDs, notes)        Jira · GitHub · Tavily (web) · ...
        │                              │
        ▼                              ▼
 ┌──────────────┐   assumptions   ┌──────────────┐
 │  Underwriter │ ──────────────► │   Monitor    │  re-tests assumptions
 │  agent       │                 │   agents     │  on a schedule
 └──────────────┘                 └──────────────┘
        │                                │
        ▼                                ▼
   The Book: every roadmap bet with its case, assumptions,
   risk rating, confidence, and a full evidence trail
        │
        ▼
   Flags: "case weakened / strengthened" + why + sources
```

### Core concepts

- **Bet** — a roadmap item, treated as an investment of team capacity.
- **Case** — the argument for the bet, built from cited evidence.
- **Assumption** — an explicit, testable statement the case depends on (e.g. *"No major competitor offers X"*, *"Effort ≈ 6 weeks"*, *"Demand from SMB segment is growing"*). Each has a type (demand, competitive, effort, strategic) and a monitor.
- **Signal** — a piece of evidence from a source, linked to the assumptions it supports or contradicts.
- **Confidence** — recalculated as signals arrive; changes are always explained.
- **The Book** — the whole roadmap viewed as a portfolio of bets, with exposure and risk.

## v1 scope

See [`docs/v1-scope.md`](docs/v1-scope.md). In short:

- ✅ Ingest an existing roadmap + PRDs (Markdown/PDF) and extract bets and their implicit assumptions
- ✅ Three connectors via MCP: **Jira**, **GitHub Issues**, **Tavily** (competitor/market signals)
- ✅ Underwriting report per bet, with citations
- ✅ Scheduled monitoring and "case weakened" flags
- ✅ Seeded demo product so anyone can try it without accounts
- ❌ Not in v1: feedback portals, voting, Gantt charts, database connectors, multi-tenant auth

## Quality: evals, not vibes

An underwriter that hallucinates evidence is worse than none. The repo includes an eval suite (`evals/`) that checks:

- **Citation faithfulness** — every claim in a case links to a real signal that supports it
- **Assumption extraction** — recall against hand-labelled PRDs
- **Flag precision** — on the seeded demo timeline, does it flag the bets that *should* weaken, and only those?

## Status

🚧 Early development — see the [decision log](docs/decision-log.md) and the project's own roadmap, which (eventually) is underwritten by the tool itself.

## See it

![A bet file: rating, case, assumptions and cited evidence](docs/img/bet-file.png)

In the demo, the *Now* bet rates **E**: the PRD's own risks section contradicts a demand assumption it depends on. The *Next* bet rates **B**. The evidence says they're in the wrong order.

Then a web check finds that a competitor has just shipped the same feature. The "no competitor will launch first" assumption stops holding, and the bet is flagged with the page that caused it. (The demo product, its competitor and their web pages are fictional.)

A competitor map then finds who else does what each bet plans. Every competitor is quoted from a page it was found on, and each bet shows where it might stand out and where it doesn't.

![The competitor map](docs/img/competitors.png)

Every citation opens in its source, a document section or a web page, with the quoted passage highlighted. Quotes that can't be found in the source are marked and don't count as evidence.

![A cited passage highlighted in its source](docs/img/source.png)

Every number comes from a rule in [`underwriter.py`](src/roadmap_underwriter/underwriter.py). See the [decision log](docs/decision-log.md).

## Run it yourself

It runs on your own computer. Your documents are sent only to the model provider (Anthropic) when you underwrite them, and the results are saved in a local `books/` folder.

### 1. What you need

- **Python 3.11 or later.** Check with `python3 --version` (on Windows, `python --version`). If it's missing, install it from [python.org](https://www.python.org/downloads/).
- **Git**, to download the code. Or use **Code → Download ZIP** on this page and unzip it.
- **An Anthropic API key**, but only to underwrite your own documents. The demo works without one. Create a key at [console.anthropic.com](https://console.anthropic.com/). Underwriting a typical roadmap and a few PRDs costs a few pence.

### 2. Install

macOS or Linux:

```bash
git clone https://github.com/pontusproteus/roadmap-underwriter
cd roadmap-underwriter
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[web,llm,pdf]"
```

Windows (PowerShell):

```powershell
git clone https://github.com/pontusproteus/roadmap-underwriter
cd roadmap-underwriter
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[web,llm,pdf]"
```

The `.venv` step keeps the app's packages separate from the rest of your computer. Next time, just activate it again before running the app.

**Updating:** run `git pull`, then the same `pip install -e ".[web,llm,pdf]"` line again, because new versions sometimes need new packages.

### 3. Open the app

```bash
roadmap-underwriter serve
```

Then go to **http://127.0.0.1:8000** in your browser. The Ledgerly demo book always opens first; your own books are in the **Book** menu. Stop the app with `Ctrl+C`.

### 4. Add your keys

Open the app, select **Settings**, paste your Anthropic key and select **Save**. **Test** checks the key with Anthropic without using any credit. Add a [Tavily](https://tavily.com) key the same way if you want to check the web and map competitors (the free plan is enough).

Keys take effect straight away, with no restart. They're saved in the `.env` file in the folder you started the app from, so you can also edit that file directly (`.env.example` shows the format). Settings shows a shortened version of each key; the full key never goes back to the browser. **Remove** deletes a key from `.env`.

![Settings](docs/img/settings.png)

### 5. Underwrite your own roadmap

1. Select **Underwrite a roadmap**. Then either:
   - **Write it here:** describe the product and add each roadmap item with Now, Next or Later and what you know about it: customer evidence, estimates, risks, competitors. The more you write, the more the underwriter has to cite.
   - **Upload documents:** Markdown (`.md`), plain text (`.txt`) or PDF. A roadmap plus the PRDs or briefs behind its main items works best. Headings help, because each section becomes a citable source.

Most runs take under a minute.

### 6. Check the web

With a Tavily key added in **Settings**, open a book and select **Check the web**.

The underwriter writes searches for each demand, competitive and strategic assumption, reads the results, and adds any it can quote as evidence. Bets are re-scored with the same rules. If a bet's rating changes or an assumption stops (or starts) holding, the bet is flagged with the reason and the page behind it. Checking the demo saves a copy, so the demo itself never changes.

A check makes a few Tavily searches per assumption and two model calls.

### 7. Map competitors

Open a book and select **Map competitors** (it uses the same two keys). The underwriter searches for products that do what your product and each bet do, then:

- lists each competitor with a quote from a page showing what it does (any it can't quote is dropped)
- marks which bets each one overlaps with, as **direct** or **partial**
- notes who wrote the page each competitor was found on: its own site, an independent page, or **another competitor** (vendors' "best tools" lists usually rank themselves first, so treat those as marketing)
- links to a competitor's own website only when it appeared in the search results

It always searches the product's category as well as its features, so the obvious incumbents aren't missed.
- adds **Who else does this** to each bet, with where it might stand out and where it doesn't

Select **Competitors** in the list to see the whole map. Mapping again replaces the previous map. It makes up to five Tavily searches and two model calls.

Each assumption is **holding**, **weakly supported** (real support, not enough to hold), **not holding** (the evidence goes against it) or **untested**. A bet is rated A–E only once at least half its assumptions have been tested; until then it shows **NR** (not rated), rather than a low rating. Mapping competitors and checking the web are the quickest ways to give them evidence.

Your books appear in the **Book** menu and are saved as JSON in `books/`. Delete a file there to remove it.

### 8. Executive summary

Select **Executive summary** at the top of the list, then **Write summary**. It needs only the Anthropic key. The model writes a one-page read of the whole book: the headline conclusion, where it stands out, where it's exposed, what's untested, next steps that would produce evidence, and the limits of the analysis.

It writes only from the book, adding nothing of its own, and any reference to a bet or source that isn't in the book is removed. The numbers at the top (bets by rating, untested assumptions, flags, competitors) are counted from the book, not written by the model. If you check the web or map competitors afterwards, the summary is marked out of date.

### Command line

The same features work without the browser:

```bash
roadmap-underwriter demo                                       # print the demo book
roadmap-underwriter underwrite ./my-docs --project "My product" # underwrite a folder
roadmap-underwriter check book.json                            # check a saved book against the web
roadmap-underwriter competitors book.json                      # map a saved book's competitors
roadmap-underwriter summary book.json                          # write an executive summary
roadmap-underwriter show book.json                             # print a saved book
```

### If something goes wrong

| What you see | What to do |
|---|---|
| `command not found: roadmap-underwriter`, or on Windows `'roadmap-underwriter' is not recognized` | The virtual environment isn't active. It only lasts for one terminal window, so run `source .venv/bin/activate` (Windows: `.venv\Scripts\Activate.ps1`) in each new window. You'll see `(.venv)` in the prompt. |
| Windows: `running scripts is disabled on this system` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again. |
| **Underwrite** is greyed out | The app has no Anthropic key. Add one in **Settings**. If you edited `.env` by hand, check it's named `.env` (Windows can hide a `.txt` ending) and in the folder you ran `serve` from, then restart. |
| Settings says a key is "from your system environment" | It's set outside the app, which takes priority over `.env`. Change or remove it in your system settings. |
| `Roadmap Underwriter only accepts requests to this computer` | The app only answers at `127.0.0.1` or `localhost`. To open it from another device, add that host name to `ROADMAP_UNDERWRITER_ALLOWED_HOSTS` in `.env` and start it with `--host 0.0.0.0`. Anyone who can reach it can then use your keys. |
| `pip` fails on an old Python | Install Python 3.11 or later and recreate `.venv`. |
| `ModuleNotFoundError: No module named ...` after updating | A new version needs a new package. Run `pip install -e ".[web,llm,pdf]"` again. |
| **Check the web** or **Map competitors** says it needs keys | Add both keys in **Settings**. |
| A PDF gives poor results | Scanned PDFs have no text to read. Export the original document as PDF or Markdown instead. |
| Port 8000 is already in use | Run `roadmap-underwriter serve --port 8001`. |

### For contributors

```bash
pip install -e ".[web,llm,pdf,dev]"
pytest
```

The tests use recorded model and search responses, so they run without API keys.

## Licence

MIT
