# Decision log

Lightweight records of significant product and technical decisions. Newest first.

---

## 042 — Claude Code on your computer can do the reading

**Date:** 2026-12-30
**Decision:** Besides an Anthropic API key, the app can use the user's own Claude Code, installed and signed in by them, to do every model step. It runs the unmodified `claude -p` with structured output, no tools, no MCP servers and an empty working folder, and without the app's API key in its environment. The app never handles the Claude sign-in. "Automatic" prefers an API key, then Claude Code.
**Why:** Most people who'd use this already pay for a Claude plan. Asking them for a separate, pay-per-use API key was the biggest cost and setup hurdle. It stays in the app, so the record and the GUI are unchanged.
**Trade-off:** Slower (Claude Code starts up for each step), and usage counts toward the user's plan limits. Web search still needs a search key, or Hacker News, which needs none.

## 041 — Use it from Claude, with the app as the record

**Date:** 2026-12-30
**Decision:** A local MCP server (`roadmap-underwriter mcp`) and a skill let a chat in the Claude desktop app read your roadmaps and add context, notes and test results. It can't change ratings or statuses, edit bets, run an assessment or search; it makes no model calls. Answers are short and link to the bet in the app, and the app shows when a roadmap was changed from outside. A lock file shared with the app stops the two from saving over each other.
**Why:** The tool exists because chat is a poor place to keep product decisions: answers scroll away and nothing stays structured. But chat is a quick place to ask a question or note what a customer just said. So the chat writes into the record rather than becoming it, and the same rules score whatever it adds.
**Trade-off:** Desktop app only, since the server runs on your computer. Adding the connector's package and pasting a config entry is one more setup step, so it's optional.

## 040 — What's at stake, how it's built, and less up front

**Date:** 2026-12-29
**Decision:** A roadmap records what's at stake (side project, team bet, company bet) and how it's built (one person with AI coding help, small team, larger team). Both go into the review, the summary and the value estimates: a side project isn't judged as a funded venture, its suggestions read "Go for it" or "Park it for now" rather than "Back it", and it gets a break-even on the maker's own time; a solo build with AI help is costed in one person's days and weeks, not team-weeks. Tests are opt-in: nothing pushes them until you plan one or ask for suggestions. A bet page shows the call and what would change it, with what it depends on, the case, value and competitors folded away; Home shows the step list only when you pick a phase. **Add context** is on Home and every bet, not only under Questions and answers. The competitor list can be downloaded as a page or CSV, or copied as Markdown.
**Why:** A developer demoing it on his own game said it judged a project built for fun like a studio's multi-million bet, assumed a large pre-AI team, buried him in busywork and detail, hid the add-context button, and put tests at the centre. The competitor list was the most useful thing, and he wanted to share it.
**Trade-off:** Folding hides detail some users read every time; it's one click away. Stakes and build are optional, so an unset roadmap is reviewed as before.

## 039 — Faster evidence checks; crash-safe saving

**Date:** 2026-12-29
**Decision:** An evidence check runs its searches at the same time (eight queries at once, each asking every search service at once) and judges the results four batches at a time. Sources take turns and are capped together at twice a single source's results, and each assumption keeps at most eight new results, so adding a search service adds variety, not work. Roadmaps are saved to a temporary file and swapped in, so stopping the app at any moment leaves the old file or the new one, never half of one.
**Why:** On a 13-bet roadmap with four search services, a check ran about 250 web requests and around 40 model calls one after another, and took long enough that the app was force-closed mid-job. Saving overwrote the file in place, so a stop at the wrong moment (more likely with OneDrive syncing the folder) could have left it unreadable.
**Trade-off:** A check now sends a few requests to each service at once; a service that limits bursts may refuse some, and those are skipped as before.

## 038 — You can keep working while a job runs

**Date:** 2026-12-29
**Decision:** While a job runs (re-assess, search, summary and the rest), the header shows what's running, every job button on any page you open is disabled (the one that started it shows its progress), and an action that can't run yet says why instead of doing nothing. If you move to another page or roadmap meanwhile, the job no longer pulls you back when it finishes: your page refreshes with the results, and the header says it finished, with a link to the result.
**Why:** Buttons drawn after a job started looked clickable but silently did nothing, and a finishing job yanked you off whatever you'd moved on to.

## 037 — Weak evidence can't overturn an assumption alone; fewer, shared tests; Brave and Exa

**Date:** 2026-12-29
**Decision:** An assumption is marked not holding only when evidence that counts goes against it (direct, or a note or answer of medium trust or more). Low-trust evidence against it (indirect: general advice, opinion, another market) still lowers its confidence a little, as before. Test suggestions see the tests already there and reuse one where it fits; one test can settle several assumptions, and its result becomes evidence on all of them; the suggester stops while eight suggestions are waiting. Brave Search and Exa join Tavily and Hacker News as search sources, each switched on by its key, with a page found by two of them counted once.
**Why:** Low-trust evidence couldn't make an assumption hold, but one piece could make it fail: scepticism that only cut one way. On the author's own 13-bet roadmap it marked 7 assumptions not holding on evidence like a general survey about trust in AI. No rating changed: the low scores there come from the model's own starting confidence (a median of 0.30), which is fair for a product nobody else has used yet. Separately, 22 test suggestions had piled up, several the same test reworded. Brave adds an independent index; Exa is good at "products like this one", which suits competitor mapping.
**Trade-off:** A few assumptions read "untested" where they read "not holding"; the evidence against them is still listed on the bet.

## 036 — What would change this decision; stale evidence flagged, not discounted

**Date:** 2026-12-29
**Decision:** Each bet opens with the call as it stands and the (at most three) riskiest assumptions that aren't holding, each with how you'd find out and what result would count. It's assembled by rules from what the app already has (the risk ranking, value-and-cost suggestions and tests); the model's only part is suggesting a check for those assumptions on request. Web, Hacker News, customer and note evidence older than a year is flagged **Stale**, but still counted.
**Why:** The aim is AI legwork that moves the thinking on, readable at a glance. A full bet page answers "what does this rest on?"; this answers "what would make me decide differently?", which is the question a review actually turns on. Outcome check-ins were considered and left out: they add work for the PM rather than taking it away. Discounting old evidence automatically would make ratings harder to explain, so age is shown rather than weighed.
**Trade-off:** The rating letter is now secondary on the page; the call and the assumptions that could change it lead.

## 035 — One rule for which assumptions need a test

**Date:** 2026-12-29
**Decision:** The server decides, once, whether an assumption needs a test: not holding, risk of 0.5 or more, and no test of any kind yet (a suggestion waiting for review, a finished test or one set aside with Not now all count as dealt with). The suggester, the Home step and Next up all use it. While suggestions wait, the step becomes **Review N suggested tests** (your turn) instead of staying "Due", and a run's summary says "suggested 6 tests for you to review".
**Why:** After a run, the summary said tests were done while the step below still said "Due: 8 risky assumptions have no test" and Next up said "Nothing urgent". The suggester and the step counted differently, and the step ignored the half of the job that's yours.

## 034 — Evidence search judges results in small batches

**Date:** 2026-12-29
**Decision:** The web search's judging step runs in batches of at most 24 assumption-result pairs per model call, and keeps at most 4 pieces of evidence per assumption from one search. A failed step in "Run all" now says what finished and was saved, and where to carry on.
**Why:** With a 13-bet roadmap, every result for every assumption went into one answer, which ran past what the model can write and was cut off. Batching keeps each answer small however big the roadmap gets; the cap keeps each assumption readable.
**Trade-off:** More model calls on big roadmaps (each small), so a search takes a little longer.

## 033 — Warmer, quieter, easier to scan

**Date:** 2026-12-29
**Decision:** One typeface (Figtree) throughout, with the serif kept only for rating letters and the wordmark; a five-step type scale; warm neutrals with one slate-teal accent for actions and selection; soft cards with one radius; a wider main column. On Home you answer questions in place, open questions come before re-assessing, the second button names what it adds, and a re-assessment returns to Home with a one-line result and a compact **What changed** list (moved off Questions and answers). On a bet, assumptions come first; each shows its type, tags and an evidence count ("3 for · 1 against") before you open it; evidence leads with For/Against and a short source name, quotes are clamped to three lines and explanations to two, and "found in source" is no longer spelled out (only a missing quote is flagged). With ratings hidden, the sidebar shows a coloured dot for each bet's weakest assumption instead of a dash.
**Why:** The detail was right but the pages read as walls of text, and the flow made you guess: Answer sent you mid-page, it wasn't clear when to re-assess or how it differed from "Run 2 steps", and the results of a re-assessment landed on the Q&A page.
**Trade-off:** Clamped quotes hide text until clicked, and "found in source" is implicit; the full quote, explanation and source are one click away.

## 032 — A Home page with one next action; epics, not tickets, are bets

**Date:** 2026-12-29
**Decision:** Next steps becomes **Home**: a compact header (product, stage you can click, goal), one **Next up** action picked by fixed rules, and the steps grouped into four phases (Set up, Fill gaps, Gather evidence, Decide). The batch button names exactly what it will run ("Run 3 steps for you" — no input needed). The sidebar groups into Home, a foldable Bets section, Evidence and Outputs, and vague names are replaced (Portfolio → Value vs cost, Directions → Ideas to consider, What to learn next → Riskiest assumptions). Jira imports choose what counts as one roadmap item, by default an epic with its tickets inside it; each bet lists the tickets it covers, and only keys that were actually imported are kept.
**Why:** The page worked as a home page without looking like one: a paragraph of stage text, a box mixing your jobs with the app's, and fifteen steps in one column. People need one obvious thing to do next and a sense of where they are. Pinning "your turn" to the top was wrong too: questions matter most when they block the riskiest assumption, so the rule ranks them there, and otherwise later. On imports, a board holds many small tickets; one bet per ticket made noise of the assessment. Grouping by epic is predictable and matches how teams already structure work.
**Trade-off:** Next up is a rule, so it will sometimes pick something you'd skip; every step is still one click away in its phase. Grouping by epic depends on the board using epics; tickets without one stay as their own items, with the model asked to fold small related ones into the bet they serve.

## 031 — Fewer questions, by rule; Next steps says whose turn it is

**Date:** 2026-12-29
**Decision:** A question is kept only if the model says a likely answer would change an assumption's status or whether a bet belongs on the roadmap. Questions about low-importance assumptions are dropped, and each assumption is asked about once, ever. Re-assessment tells the model that asking nothing is the usual result. On Next steps, every step carries a label (Your turn, Due, Optional, Done); the top box separates what only you can do from what can be run; and Re-assess says what changed since the last assessment.
**Why:** Every re-assessment came back with exactly two questions, the cap, so answering just produced more questions. A prompt asking for restraint wasn't enough; a rule is. On Next steps, answering questions didn't change the "steps due" count because that count only covered steps the app can run, and answering made re-assessment due in its place. The labels make that visible.

## 030 — Two uses on one record: exploring a new product, and reviewing a roadmap

**Date:** 2026-12-28
**Decision:** The tool serves two uses rather than one. Exploring: start from an idea, rank assumptions by fixed rules (importance × how untested × horizon), suggest the cheapest test for each of the riskiest, record test results as evidence, and write interview guides. Reviewing: the sceptical second opinion before a review or decision. Both use the same record; the stage decides which the app leads with. The model now says how much each bet depends on each assumption; the ranking itself is a rule.
**Why:** I was using it for the exploratory stage of a new product, where the job isn't defending a roadmap but finding out what has to be true and testing the riskiest parts first. Calling it only a pre-review tool undersold that, and the app lacked the pieces exploring needs: somewhere to start without a roadmap, a ranked list of what to learn, and a way for test results to count. Recording results as evidence, rather than as a separate log, keeps one rule-based score for both uses.
**Trade-off:** Importance is the model's judgement, so the ranking is only as good as that call. It's shown on every row so a bad call is easy to spot.

## 029 — Customer evidence in bulk, reviewed before it counts; conclusions posted to Jira

**Date:** 2026-12-28
**Decision:** Customer files (transcripts, tickets, call notes, survey CSVs) can be uploaded in batches with a kind and a trust level. The model suggests verified quotes against every assumption; suggestions wait for a person to accept or reject them, and only accepted ones count, with the chosen trust. Separately, a bet's assessment can be posted as a comment on its Jira ticket: drafted by fixed rules, ticket suggested from the bet's evidence, shown in full and editable before sending. Nothing else in Jira is written. The README now frames the tool as a pre-review thinking tool and names similar tools.
**Why:** An outside review (DeepSeek, asked as a senior PM) found the strongest gaps were that customer evidence went in one note at a time, though it's the most valuable kind, and that conclusions never reached where the team works, which made it feel like a toy. Review before acceptance keeps a person responsible for the evidence people trust most. A comment, not sync, puts conclusions in the team's workflow without competing with systems of record, which the review rightly said this isn't.

## 028 — Next steps: one place that says what to do, and what's out of date

**Date:** 2026-12-28
**Decision:** Every roadmap opens on a Next steps page listing the work in order (assess, answer questions, re-assess, find evidence online, map competitors, check the code, value and cost, summary, directions), each marked done, not done or out of date, with one button. Bring everything up to date runs the due steps in order and re-checks after each, so a re-assessment that adds assumptions makes the evidence search run too; it stops at the first failure and keeps what was done. The header keeps only the roadmap menu, Delete, New roadmap and Settings; the sidebar is grouped as Overview, bets by horizon, and Evidence. "Check the web" became "Find evidence online", with a line on what it does. Roadmaps can be deleted (moved to books/deleted/), and the app reopens the last one used rather than the demo.
**Why:** As features grew, each landed where it was built: two jobs in the header, re-assess inside the questions page, code checking inside Sources, estimates inside Portfolio, rewriting inside the summary. Nothing said what to do next or what was stale, and "Check the web" didn't say what it checked or why. Real use is a loop (add something, refresh, see what changed), so the page that leads it should be the first one you see.

## 027 — Put value and cost next to confidence

**Date:** 2026-12-28
**Decision:** Each bet can carry a rough value a year, a cost in team-weeks and a cost of delay, set by the user or estimated by the model with its reasoning. Numbers the user sets are never overwritten. A Portfolio view suggests, by fixed rules, whether to back a bet, test it first, do it only if cheap or consider stopping it, from its value relative to the rest of the roadmap and its confidence; ties are broken by cost of delay per team-week. Economics never change a rating. The README now leads with the use case: a living record of bets, where AI does the legwork and argues against you, and you decide.
**Why:** Stepping back to what senior product people are paid for, deciding what to back and what to stop, showed the gap: the tool said how sure you were, not what to do about it. Value and confidence together answer that. Keeping the suggestions rule-based, as with ratings, means they're the same every time and can be explained; letting the model estimate the numbers, labelled as estimates, removes the blank-page problem without hiding that they're guesses.

## 026 — Check the code reads a few chosen files, not the codebase

**Date:** 2026-12-28
**Decision:** A "Check the code" step, off until turned on for a repository, tests assumptions the code can inform: effort, feasibility, dependencies, what already exists. The model sees the file list (paths only), names up to four files per assumption and two search terms; the app reads at most 15 files, each cut to 12,000 characters, and the model quotes lines from them. Each assumption may only cite files read for it. Which files were read for which assumption, and why, is saved and shown. Files that might hold secrets, lock files, build output and binaries are never offered.
**Why:** Decision 025 left source code out entirely, which was too blunt: for effort and feasibility, code is the best evidence there is. Sending a whole codebase is too big for one call, costly on every check, mostly irrelevant to any one bet, and invites quotes of unrelated code. Retrieval by stated reason keeps the cost to a handful of files, keeps each quote tied to a file chosen for that assumption, and lets the user see exactly what was read.

## 025 — Sources can be added to any roadmap, updated, and include a repository's docs

**Date:** 2026-12-28
**Decision:** Jira and GitHub can be imported into an existing roadmap, not only into a new one, and importing the same source again updates it. Each import is one document; an update replaces its text through the existing document-editing path, so cited quotes follow their passage to its new section. Tickets that left the board stay listed as "No longer open". A GitHub repository can also be added for its README, Markdown docs, changelog, structure and recent commits and merged pull requests, but never its source code; the prompt treats these "repo-" documents as evidence about what has been built and how fast, never about demand.
**Why:** A roadmap's evidence builds up over time (answers, notes, web checks), so making people start a new roadmap to bring in their board threw that away, and a one-off import goes stale. The code repository was left out because it says nothing about demand, but it's the best evidence for effort, feasibility and "already built" assumptions, and a decision log holds the reasoning behind the roadmap. Source code itself is large, mostly irrelevant to bets and sensitive, so only the prose and a summary are read, and every file is shown for unticking first.

## 024 — Import from Jira and GitHub through one board step

**Date:** 2026-12-28
**Decision:** Jira Cloud, GitHub project boards and GitHub repository issues are all turned into the same list of board items: key, title, column, description, comments, labels and a guessed horizon. The user checks and changes the horizons, and can leave items out, before anything is sent to the model. The chosen items become one Markdown document with a section per item, so the assessment cites them exactly as it cites a written roadmap. Imports are read-only, capped at 100 items and five comments each, and nothing is written back.
**Why:** The roadmap most PMs would assess already lives in Jira or a GitHub board, and retyping it is the biggest barrier to trying the tool. A shared board step means Linear or Trello is one function that returns board items. Guessing horizons from status is often wrong (a backlog isn't always "later"), so the user confirms them; that's cheaper than a bad assessment. Ticket descriptions and comments are where the reasoning behind an item lives, so they're kept as citable evidence.

## 023 — Questions should end

**Date:** 2026-12-28
**Decision:** The model asks a question only when the answer could change an assumption or whether an item is on the roadmap, and says what it could change. Each question is tied to an assumption and shown beside it on the bet's page, with two or three suggested answers and a **Don't know yet** option that closes it. The first assessment asks at most five; each re-assessment at most two, and the prompt says asking nothing is a good result. A re-assessment records which assumptions changed status and which newly cite the team's answers, and the app shows it.
**Why:** In use, the questions felt like an endless chat with the AI. Every re-assessment asked up to five new questions, nothing said that none was fine, questions that only time could answer stayed open, and nothing showed what an answer had achieved. Capping, closing and showing the effect turns answering into visible progress on specific assumptions rather than a conversation.

## 022 — Directions are a separate step, from fixed angles

**Date:** 2026-12-23
**Decision:** Suggested directions for the product come from their own prompt, not the review. The model gets the same digest of the evidence and must give at most one idea from each of five angles (a different user, a different job, turning a finding round, starting narrower, using what's already there). Each idea must cite a bet or source in the roadmap, or it's dropped. Ideas are never scored.
**Why:** The review is set up to be sceptical, and asking a sceptic for ideas gets the obvious ones. On the project's own roadmap, the review scored strong evidence about alert fatigue only against continuous monitoring; it didn't see that the same evidence argues for building the quiet version. Fixed angles force the ideas apart, and required citations stop them drifting away from the evidence.

## 021 — Product stage shapes the review, not the rules

**Date:** 2026-12-23
**Decision:** Each roadmap has a stage (exploring, validating, scaling) and an optional "what are you trying to find out". The stage changes what the model is asked to look for and how next steps are framed. The scoring rules don't change. Exploring roadmaps hide letter ratings by default, with a button to show them. Changing the stage marks the roadmap for re-assessment.
**Why:** The project's own roadmap, an exploratory portfolio piece, got E on every bet for lacking evidence of a paying market, which isn't the question at that stage. Changing the thresholds per stage would make a C mean different things on different roadmaps; changing what's asked, and hiding a grade that isn't useful yet, keeps ratings comparable.

## 020 — Measure it against roadmaps with known answers

**Date:** 2026-12-21
**Decision:** An evaluation suite runs the real assessment on labelled roadmaps (the three samples, the demo product, and a roadmap with no evidence) and reports citation faithfulness, bet recall, assumption recall, rating sanity and unstated coverage. Labels are matched by keyword, deliberately: it's transparent and cheap, and every miss is listed so paraphrases can be told apart from real gaps. There's no model-graded judging.
**Why:** Outside feedback summed the project up as "good enough to take seriously, not yet good enough to trust", and named the missing evaluation suite as the reason. The v1 scope had a 95% citation target that nothing measured. Using a model to grade a model would add cost and its own errors; keyword labels are cruder but can be checked by eye.

## 019 — Weigh evidence by how direct it is; keep bet identity through re-assessment

**Date:** 2026-12-21
**Decision:**
- Every piece of evidence is marked **direct** (about this market, kind of product or exact claim) or **indirect** (general advice, opinion, another industry, a vendor's marketing). Indirect evidence counts like a low-trust note: some support, never enough on its own, and only 5 points off when against.
- The team's own answers and context count as medium trust, and the model is told to cite them only for facts about the team and product, never as evidence of what customers or the market want.
- Each web check re-judges earlier web evidence for the assumptions it searches, so old evidence meets current rules and stale evidence drops out. Assumptions it doesn't search keep their evidence.
- Re-assessment matches each revised bet to an existing one by its id, then by the bets its kept assumptions came from, then by title.

**Why:** Found by re-assessing this project's own roadmap. Generic blog advice ("the biggest mistake startups make is building on one provider") was weighted the same as a competitor shipping the exact feature, which pushed every bet to E. The author's own answer was cited as evidence that other PMs want the tool. And the model returned new bet ids while keeping assumption ids, which detached every competitor link, positioning and flag from the bets.

## 018 — The first reading isn't final: questions, corrections and re-assessment

**Date:** 2026-12-20
**Decision:** Every assessment includes the model's questions about what it was unsure of. You can answer them, add context or corrections, edit the original text, and edit or add bets and assumptions directly. Answers and context are stored as sources the model can cite ("clar:") and take precedence over the original documents. Re-assessment revises the existing assessment instead of starting again: the model sees current bets and assumptions with their ids and keeps the id of anything it keeps. Your notes, web and Hacker News evidence, competitor links and flags stay attached, and anything you edited keeps your wording.
**Why:** The tool assumed its first input would be complete and read perfectly. In practice, roadmaps use team shorthand, leave out context everyone in the room knows, and contain mistakes. Without a way to correct the reading, the only fix was starting over and losing the evidence trail. Asking questions also makes the model's guesses visible instead of silently baked into the ratings.

## 017 — Plain language over the credit analogy

**Date:** 2026-12-20
**Decision:** The app and README describe what the tool does in product terms: assess a roadmap, check evidence, rate bets. "Underwrite", "the book" and loan comparisons are gone from the interface and the model prompts. The A–E ratings and "not rated" stay, because they're useful on their own terms. The credit inspiration is mentioned once, as where the idea came from. The project and package names are unchanged for now, because renaming would break links and installs.
**Why:** Feedback from using it: the analogy explained the design but was overplayed. The tool borrows a few concepts from underwriting (explicit assumptions, rating on evidence, re-checking) and doesn't actually underwrite anything.

## 016 — Your own notes count, by the trust you give them

**Date:** 2026-12-20
**Decision:** Anyone can attach a note from a conversation to an assumption, as supporting it or going against it, with a trust level. Low trust counts as some support but can't make an assumption hold on its own, and takes off 5 points when against. Medium counts as support and takes off 10. High counts like a document or web source: full support, and 20 off. Trust can be changed at any time and the bet is re-scored immediately.
**Why:** The most useful demand evidence is often anecdotal: sales calls, customer conversations, support chats. Leaving it out made the tool blind to what PMs actually know; treating it like a document would let one enthusiastic call carry a bet. Three explainable levels, set by the person who knows where the note came from, keep it honest without pretending to more precision than exists.

## 015 — Hacker News as a second search source

**Date:** 2026-12-20
**Decision:** Hacker News (via Algolia's free, keyless search) is searched alongside Tavily for web checks and competitor maps, stories and comments both. It's on by default and can be switched off. Either source alone is enough to run a check, and if one source fails, the job continues with the other.
**Why:** Demand assumptions were the ones most often left untested. Hacker News comments are people describing problems in their own words, which is better demand evidence than most web pages, and costs nothing.

## 014 — "Weakly supported" is not "not holding", and a rating needs evidence on half the case

**Date:** 2026-12-20
**Decision:** Assumptions have four states: holding; weakly supported (real, verified support, but not enough to hold); not holding (verified evidence goes against it); and untested. A bet is rated A–E only when at least half its assumptions have been tested by evidence; otherwise it's NR.
**Why:** Found by this project's own executive summary. It flagged an assumption as "not holding" despite a supporting citation, and couldn't say why. Low confidence with some support and evidence against are different situations that call for different actions: gather more evidence versus rethink the bet. Likewise, a bet rated E on the strength of one weak citation, with four of five assumptions untested, was a thin file presented as a bad one.

## 013 — Keys are managed in the app, and the app only talks to this computer

**Date:** 2026-12-20
**Decision:** Settings can add, test, replace and remove API keys. They're written to the same `.env` file the app reads at start-up, and applied immediately. The browser only ever receives a masked key. Testing the Anthropic key lists models, which costs nothing. The server refuses requests that aren't addressed to this computer (blocking DNS rebinding), requests carrying another website's Origin, and any change without the app's own request header (which other sites can't add without a CORS preflight the server never grants).
**Why:** Editing `.env` by hand was the most common setup problem. But once keys can be changed over HTTP, a malicious web page could otherwise send requests to the local app in the background. These guards cost nothing for the real page.

## 012 — Category searches, own-site links and vendor-written sources

**Date:** 2026-12-20
**Decision:** Competitor discovery always searches the product's category ("best X", "X alternatives") as well as its features. A competitor's website is kept only if that domain appeared in the results. Each competitor is labelled with who wrote the page it was found on: itself, another competitor in the map, or an independent source. The model is told to treat vendors' claims about their own market as marketing.
**Why:** Found by mapping this project's own competitors. Searches followed the product description into "competitor analysis" and missed the closest category (evidence-linked roadmap tools). Most sources were vendors' "best tools" lists ranking themselves first, and competitor links pointed at those lists instead of the products.

## 011 — The summary is written from the book, and its numbers aren't written at all

**Date:** 2026-12-20
**Decision:** The executive summary is generated from a digest of the book (ratings, assumption states, flags, competitors, positioning, source publishers) and told to add nothing else. References to bets or sources that don't exist are stripped. The at-a-glance figures beside it are counted in code. The summary is marked out of date when a newer web check or competitor map exists.
**Why:** An executive reads the summary and nothing else, so it's the one place a confident, wrong sentence does most damage. Keeping counts out of the model's hands removes the easiest errors, and the staleness marker stops an old conclusion outliving the evidence it was based on.

## 010 — Competitors exist only if a page shows them

**Date:** 2026-12-20
**Decision:** The competitor map names only products found in that run's search results. Each competitor must come with a verbatim quote from a result showing what it does, or it's dropped. Overlaps with bets need their own verified quote. Positioning ("where it might stand out", "where it doesn't") cites result pages and says "unclear" when the results don't show an advantage.
**Why:** Competitor analysis is where models most readily fill gaps from memory: plausible names, out-of-date features, invented advantages. Tying every competitor to a page keeps the map checkable, and it makes "we couldn't find an advantage" a legitimate answer rather than a gap to paper over.

## 009 — "Not rated" is separate from a bad rating

**Date:** 2026-12-20
**Decision:** A bet where no verified evidence supports or contradicts any assumption gets **NR (not rated)**, not E. Assumptions with no verified evidence show as *Untested*, not as failing. Bets the model proposes from a vision statement are labelled *inferred*, and assumptions the documents rely on without saying are labelled *unstated*.
**Why:** Found by underwriting this project itself. Two sentences of input produced three E ratings, which read as "bad idea" when the truth was "no evidence yet". A thin credit file isn't bad credit, and rating agencies use NR for exactly this.

## 008 — A web check flags a bet only when it changes state

**Date:** 2026-12-18
**Decision:** After a web check, a bet is flagged when its rating changes or one of its assumptions starts or stops holding. Smaller confidence movements are recorded as evidence but not flagged. Each flag names the assumption, its new confidence and the page behind the change.
**Why:** Flags compete for a PM's attention. A flag for every wobble would be ignored within a week. Changes of state are the moments that should change a roadmap conversation.

## 007 — Tavily through its HTTP API, not MCP (for now)

**Date:** 2026-12-18
**Decision:** The web connector calls Tavily's search API directly, behind the same small `SearchConnector` interface Jira and GitHub will use. This revises 003 for the first connector.
**Why:** Tavily's MCP server needs Node.js alongside Python, which would add a second install step for every user to save about 40 lines of code. The interface is what matters: an MCP-backed connector can replace this one without touching the underwriter.

## 006 — Citations are verbatim quotes, checked mechanically

**Date:** 2026-12-18
**Decision:** Every piece of evidence must quote its source section verbatim. Quotes are checked against the source text (ignoring whitespace and curly quotes). A quote that isn't found, or is attributed to the wrong section, is kept but marked unverified, and it can't hold up an assumption.
**Why:** A model that invents supporting evidence is the main way an AI underwriter goes wrong, and it's the failure that would destroy trust fastest. A substring check is cheap and certain, and the verified/total ratio becomes the first eval metric.
**Trade-off:** Paraphrased but faithful evidence gets rejected. We'd rather under-credit than over-credit.

## 005 — The model reads; rules score

**Date:** 2026-12-18
**Decision:** The model extracts bets, assumptions and evidence. Confidence and risk ratings come from deterministic rules:
- an assumption with no verified supporting evidence is capped at 35%
- verified contradicting evidence takes off 20 points
- an assumption is "holding" at 40% or above
- bet confidence = half the weakest assumption + half the average ("only as strong as its weakest assumption")
- ratings: A ≥ 80%, B ≥ 65%, C ≥ 50%, D ≥ 35%, otherwise E

**Why:** Same reasoning as credit decisioning: models are good at reading, but a score has to be explainable, repeatable and tunable. Every number in the book can be traced to a rule and a cited passage.

## 004 — The tool advises; it never edits the roadmap

**Date:** 2026-12-18
**Decision:** Flags and confidence changes are recommendations. The PM accepts, dismisses or overrides, and that response is recorded.
**Why:** Roadmaps are negotiated artefacts. An agent that silently reorders them won't be trusted or adopted. Recording overrides also creates labelled data for improving the underwriter.

## 003 — Connectors are MCP servers

**Date:** 2026-12-18
**Decision:** All data sources are accessed through the Model Context Protocol rather than bespoke integrations.
**Why:** Jira, GitHub and others already publish MCP servers, so v1 spends effort on underwriting logic, not API plumbing. Anyone can add a source by pointing at an MCP server.
**Trade-off:** Dependent on third-party server quality; we wrap each in a thin adapter that normalises output into `Signal` records.

## 002 — Explicit assumptions are the core data model

**Date:** 2026-12-18
**Decision:** A bet's case is decomposed into typed, testable assumptions (demand, competitive, effort, strategic). Monitoring tests assumptions, not the bet as a whole.
**Why:** "Confidence went down" is useless without a reason. Assumptions give every change an explanation and make the system evaluable.

## 001 — Position as roadmap underwriting, not another roadmap tool

**Date:** 2026-12-18
**Decision:** Don't build a general product-management platform. Focus on underwriting and continuously monitoring roadmap bets.
**Why:** Evidence-linked roadmaps are well served (ProductPlan, ProdPad, Atlassian Product Collection, Eververse open source). None continuously re-test the assumptions behind a bet after it's on the roadmap. That's the gap, and it maps directly onto credit underwriting and portfolio monitoring.
