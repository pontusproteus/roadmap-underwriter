# Roadmap Underwriter

**A living record of your product bets. AI does the legwork and argues against you; you make the calls.**

**[Try the demo →](https://pontusproteus.github.io/roadmap-underwriter/)** No install or sign-up needed.

As a product leader I used AI chat for the parts of the job it's genuinely good at: trawling for competitors, sifting evidence, and pressure-testing a plan. The results ended up scattered across long chat logs that nobody could reuse, check or update. Meanwhile the roadmap itself kept the confidence it had on planning day, long after a competitor shipped, the estimate tripled or the demand went quiet.

A roadmap is a set of bets. Deciding well means knowing, for each one, what it rests on, how sure you are, what it's worth and what has changed. That needs a record that lasts, is structured, and changes over time, which a chat can't be. This is that record.

**Two ways to use it**, on the same record:

- **Exploring a new product.** Start from an idea, not a roadmap. Work out what has to be true for it to work, rank those assumptions by how badly a wrong one would hurt, and test the riskiest first with the cheapest test that would tell you. Each result you record becomes evidence and the bet is re-scored. Interview guides help you talk to people without leading them.
- **Reviewing an existing roadmap.** Before a roadmap review, a planning session or a decision on one big bet, get a sceptical second opinion: what each bet rests on, what the evidence says, and what each is worth against how well supported it is. Take that into the room.

The product's stage decides which the app leads with. Exploring products start from what to learn next; established ones start from the evidence and the portfolio. Neither replaces your roadmap tool or the conversation; it makes you better prepared for both.

## What it does for you

**1. Does the legwork.** It reads your roadmap and the documents behind it, or imports them from Jira or GitHub, and gathers evidence for every assumption: customer interviews, support tickets and call notes you upload, the web, Hacker News, a competitor map, your repository's docs and activity, and, if you allow it, a few chosen source files to check effort and feasibility. This is the brute-force research that takes a person days.

**2. Argues against you.** It states what each bet has to be true to pay off, including assumptions nobody wrote down, and looks for evidence on both sides. Every quote is checked word for word against its source. A vendor's blog counts for less than a customer, your own answers never count as proof of demand, and an early idea is rated "too early to rate" rather than given a made-up grade. A separate step suggests directions you may not have considered.

**3. Keeps the record.** Ratings come from fixed rules you can read, not from the model. When new evidence changes an assumption, the bet is flagged with the reason; otherwise it stays quiet. You can see what each re-assessment changed and why, and the reasoning stays attached to every bet.

**4. Says what to learn next.** It ranks assumptions by fixed rules (how much the bet depends on it, how untested it is, how soon the bet is) and suggests the cheapest test for each of the riskiest: a handful of conversations, a fake door, a manual version. You plan the tests worth running, record what happened, and the result counts as evidence with the trust you give it. It writes interview guides that ask about past behaviour, not hypotheticals.

**5. Weighs value against confidence.** Each bet gets a rough value, cost and cost of delay, set by you or estimated by the model as a labelled starting point. The **Value vs cost** page puts every bet's value next to how well supported it is, and suggests by fixed rules which to back, which to test first, which to do only if cheap and which to consider stopping.

It all lives in one app rather than a chat: a page per bet, the evidence one click from each claim, and a summary you can share. When a bet's assessment should reach the team, **Post to Jira** adds it as a comment on the bet's ticket, after you've seen the exact text.

## What it doesn't do

- **Decide for you.** It informs the call; the judgement, and the accountability, stay with you.
- **Bring people with you.** The summary, shareable pages and Jira comments help, but alignment happens in conversations. It's a single-person tool, with no shared workspace, permissions or approvals.
- **Replace talking to customers.** It reads what customers said, in transcripts and tickets you upload, but it can't have the conversation. It doesn't connect to your CRM or product analytics yet.
- **Sync with Jira.** It reads from Jira and can post a comment; it doesn't update statuses, fields or anything else.
- **Forecast precisely.** Value and cost are rough on purpose: enough to tell a bet worth backing from one worth stopping.

## Who it's for

- **Heads of product and senior PMs** who need to defend a roadmap, and want to know which bets are weakening and which are worth most before the quarterly review.
- **PMs inheriting a roadmap** who need to see what it was actually betting on.
- **Founders and small teams exploring an idea**, who need to know what to test next rather than a grade for a product nobody has used yet.

## How it works

```
 Your roadmap and documents              Evidence sources
 written in, uploaded, or imported       Web (Tavily, Brave, Exa), Hacker News,
 from Jira or GitHub                     competitor map, repository docs and
            |                            activity, chosen source files, your notes,
            |                            answers and test results
            v                                        |
   Bets and their assumptions  <-------  quotes checked against each source
            |
            v
   Rating per bet (A-E, or not rated), by fixed rules        Value and cost per bet
            |                                                          |
            v                                                          v
   Flags when a bet changes, what changed and why, summary   Value vs cost: back, test first,
                                                             do if cheap, consider stopping
```

The model reads and suggests; fixed rules score. That split is deliberate: a rating should mean the same thing every time, and you should be able to see why it is what it is.

### Terms used in the app

- **Bet:** a roadmap item, treated as an investment of team time.
- **Assumption:** a testable statement the bet depends on, typed as demand, competitive, effort or strategic. Each is holding, weakly supported, not holding, or untested.
- **Evidence:** a quoted passage from a document, ticket, web page, Hacker News thread, repository file or your own note, linked to the assumption it supports or goes against. Notes carry a trust level you choose.
- **Rating:** A to E from the evidence, or NR (not rated) until at least half a bet's assumptions have been tested. Exploring products hide ratings by default.
- **Value and cost:** a bet's rough value a year, cost in team-weeks, and value lost for each month it ships later.
- **Stage:** exploring, validating or scaling. It changes what the review looks for, not how it scores.

**Why the name:** the idea comes from credit underwriting, where I shipped AI underwriting into production: state the assumptions, rate on evidence, and keep re-checking. It borrows that discipline, not the jargon.

## Similar tools

- **[Askovo](https://pypi.org/project/askovo/)** is the closest in spirit: open source, evidence and counter-evidence, a reviewable decision. It's built around running research on one question (is there demand for this?), with study design and evidence grading. Roadmap Underwriter is built around a whole roadmap over time: every bet's assumptions, a rating by fixed rules, value and cost, and what changed since you last looked.
- **ProdPad, Aha!, Productboard, Dragonboat** are systems of record for whole teams: feedback, roadmaps, portfolios, and deep integrations with Jira, Salesforce and support tools, with AI built in. Use one of them to run your roadmap. This is a sharper, more sceptical second opinion on it, kept on your own computer.
- **A chat with an AI assistant** does a lot of this in the moment. What it can't do is keep the record: checked quotes, ratings that mean the same thing every time, and a history of how each bet moved.

## What it does today, and what's next

**Working now**
- **Legwork:** write in, upload (Markdown, text, PDF) or import from Jira Cloud or GitHub; bulk customer evidence (transcripts, tickets, call notes) with review before it counts; add sources to an existing roadmap and update them later; web and Hacker News checks; competitor maps; repository docs and activity; Check the code.
- **Sceptic:** assumptions including unstated ones; quoted, checked evidence; trust levels; direct and indirect evidence; questions that end, with suggested answers; product stage; ideas to consider.
- **Record:** rule-based ratings; quiet flags; what each re-assessment changed; editing and correcting the model; executive summary; shareable pages and cards; posting a bet's assessment to its Jira ticket.
- **Learning:** start from an idea; riskiest assumptions ranked by rules; suggested tests; tests with results that count as evidence; interview guides.
- **Economics:** value, cost and cost of delay per bet; a Value vs cost page with rule-based suggestions.
- Plus key management in the app, an [evaluation suite](evals/README.md), and a public demo.

**Next**
- **Product analytics and CRM:** what customers did, not only what they said.
- **Bet history:** a dated timeline on each bet of how its confidence and evidence moved.
- **Scheduled, quiet re-checks**, and a connector so AI assistants can add evidence from a chat.

See the [decision log](docs/decision-log.md) for why it works the way it does.

## See it

![A bet file: rating, case, assumptions and cited evidence](docs/img/bet-file.png)

In the demo, the *Now* bet rates **E**: the PRD's own risks section contradicts a demand assumption it depends on. The *Next* bet rates **B**. The evidence says they're in the wrong order.

Then a search for evidence online finds that a competitor has just shipped the same feature. The "no competitor will launch first" assumption stops holding, and the bet is flagged with the page that caused it. (The demo product, its competitor and their web pages are fictional.)

A competitor map then shows who else does what each bet plans. Every competitor is quoted from a page it was found on, and each bet shows where it might stand out and where it doesn't.

![The competitor map](docs/img/competitors.png)

Every citation opens in its source, a document section or a web page, with the quoted passage highlighted. Quotes that can't be found in the source are marked and don't count as evidence.

![A cited passage highlighted in its source](docs/img/source.png)

Every number comes from a rule in [`underwriter.py`](src/roadmap_underwriter/underwriter.py). See the [decision log](docs/decision-log.md).

## Run it yourself

It runs on your own computer. **What leaves it:**

| Where | What, and when |
|---|---|
| Anthropic | When you assess or re-assess a roadmap, find evidence online, map competitors or write a summary: the text of your roadmap and documents, your answers and context, and your notes. Sent under your own API account. |
| Web search: Tavily, Brave, Exa and Hacker News | Whichever you've turned on, when you find evidence online or map competitors: the search queries the model writes, which can include your product's name and what it does. Never your documents. |
| Customer evidence | Only when you upload it: the text of the files you choose is sent to Anthropic to be read against your assumptions. Sections with nothing relevant aren't kept. |
| Jira (posting) | Only when you select **Post comment**: the comment you've seen is added to the ticket you chose. |
| Jira and GitHub | Only when you import: the app reads the issues, or the repository docs and activity, you ask for, with your own token, and changes nothing there. What you choose to include is then sent to Anthropic like any roadmap. Source code is read only if you turn on Check the code, and then only the few files listed for each assumption. |
| Google Fonts | The page loads its typefaces from Google, which sees that request. |

Nothing else: no accounts and no analytics. Roadmaps are saved in a local `books/` folder and keys in `.env`. Exported pages contain only what you choose. The same summary is in the app, under **Settings**.

### 1. What you need

- **Python 3.11 or later.** Check with `python3 --version` (on Windows, `python --version`). If it's missing, install it from [python.org](https://www.python.org/downloads/).
- **Git**, to download the code. Or use **Code → Download ZIP** on this page and unzip it.
- **An Anthropic API key**, but only to assess your own roadmap. The demo works without one. Create a key at [console.anthropic.com](https://console.anthropic.com/). Underwriting a typical roadmap and a few PRDs costs a few pence.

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

Then go to **http://127.0.0.1:8000** in your browser. The Ledgerly demo always opens first; your own roadmaps are in the **Roadmap** menu. Stop the app with `Ctrl+C`.

### 4. Add your keys

Open the app, select **Settings**, paste your Anthropic key and select **Save**. **Test** checks the key with Anthropic without using any credit. Add a web search key the same way if you want to find evidence online and map competitors: [Tavily](https://tavily.com), [Brave Search](https://brave.com/search/api/) or [Exa](https://exa.ai), or several. Each one you add is searched alongside the others, and a page two of them find counts once. Brave searches its own index, so it fills gaps the others miss; Exa searches by meaning, which is good at finding products like yours for the competitor map. The free tiers are enough for one person (Brave asks for a card, and its monthly credit covers about 1,000 searches; set any top-up to zero). **Test** beside each key runs one search.

Keys take effect straight away, with no restart. They're saved in the `.env` file in the folder you started the app from, so you can also edit that file directly (`.env.example` shows the format). Settings shows a shortened version of each key; the full key never goes back to the browser. **Remove** deletes a key from `.env`.

![Settings](docs/img/settings.png)

### 5. Assess your own roadmap

1. Select **New roadmap**. Then either:
   - **Start from an idea:** no roadmap yet? Describe the idea, who has the problem, how they cope today, and optionally what you believe and what you're unsure about. The model proposes the first two to four bets worth testing and what each depends on, and the stage is set to Exploring. Then go to [Riskiest assumptions](#riskiest-assumptions).
   - **Write it here:** describe the product and add each roadmap item with Now, Next or Later and what you know about it: customer evidence, estimates, risks, competitors. The more you write, the more evidence there is to cite.
   - **Upload documents:** Markdown (`.md`), plain text (`.txt`) or PDF. A roadmap plus the PRDs or briefs behind its main items works best. Headings help, because each section becomes a citable source.
   - **Import from Jira or GitHub:** a Jira project key or JQL search, a GitHub project board, or a repository's open issues. Select **Load items** and check where each item goes: the app guesses Now, Next or Later from its status, column, milestone or a `now`/`next`/`later` label, and you can change any of them or leave items out. Each item's description and recent comments become a citable source. Nothing is changed in Jira or GitHub.

     A board isn't a roadmap: twenty small tickets aren't twenty bets. For Jira, choose **what counts as one roadmap item**. The default is **each epic, with its tickets inside it**: an epic and its tickets become one section, tickets whose epic wasn't imported are gathered under that epic, and tickets without an epic stay on their own. You can also choose **epics only** or **every ticket on its own**, and bugs and sub-tasks are left out unless you say otherwise. Each bet then lists the tickets it covers, with links, and the choice is remembered when you import again. See [Jira and GitHub](#jira-and-github) for setting up access.

   - **Try a sample:** three fictional roadmaps (a B2B research tool, a consumer habit app and courier routing software), each written to read like a real one, with a weak spot or two. One click, no documents needed.

2. Say how far along the product is. **Exploring** means you're still working out whether there's a real problem and what might be useful; **validating** means you're testing whether people want it and will use or pay for it; **scaling** means it's established and you're deciding where to invest. Optionally, say what you're trying to find out right now.

   Then say **what's at stake** (a side project, a team bet or a company bet) and **how it's built** (one person with AI coding help, a small team or a larger team). Both are optional. A side project isn't judged like a company's make-or-break bet: the questions are about what would make it worth your time, the value suggestions read **Go for it**, **Try a small version first** or **Park it for now**, and each bet gets a break-even on your own time (how many hours it's worth before you'd want a sign it's working). A solo build with AI help is costed in your days and weeks, not team-weeks, because what used to take a team weeks can take one person days.

   The stage changes what the review looks for. An exploring product is judged on signs of a real problem, not on market size, and its next steps are the cheapest tests rather than research projects. Ratings use the same rules at every stage, so a rating always means the same thing, but exploring roadmaps hide them by default: at that stage most assumptions are untested, and an E says more about the stage than the idea. **Show ratings anyway** brings them back. You can change any of these later from the stage chip on Home.

Most runs take under a minute.

### Home: what to do next

Every roadmap opens on **Home**, at the top of the sidebar. It shows the product name, its stage (click it to change it, or what's at stake and how it's built), **Add context**, and what you're trying to find out, then three things:

- **Next up:** one recommended action, picked by fixed rules in this order: assess if nothing has been assessed; review customer evidence waiting for you; answer a question that could settle your riskiest assumption; re-assess if you've changed something; plan how to check your riskiest assumption; answer the remaining questions; record running tests; then search, map competitors, add value and cost, and write the summary. It can be your job or the app's, and it says why. When it's a question, you answer it right there, and the next one follows; open questions always come before re-assessing, so one re-assessment applies everything. When it's the app's job, the second button says exactly what it adds (for example **Re-assess, then plan tests**, or **Run all 3 steps** with the steps listed underneath).
- **Four phases:** *Set up* (assess), *Fill gaps* (answer questions, re-assess), *Gather evidence* (web search, competitors, customer evidence, code, and tests if you use them) and *Decide* (value and cost, summary, ideas). Each shows what's left in it. Click one to see its steps; Home stays short until you do.
- **Steps:** each labelled **Your turn** (only you can do it), **Due** (the app can run it, or it's out of date because something changed since), **Optional** or **Done**. Answers don't change anything on their own: answering a question makes **Re-assess** due, and its line says what you've changed since the last assessment.

**Run N steps for you** works through the due steps in order and re-checks after each one, because one step can make a later one out of date (a re-assessment adds assumptions the last search hasn't seen). It stops at the first failure and keeps what was done. Searches and competitor maps count as out of date after 30 days. A re-assessment brings you back to Home with a one-line result, and **What changed** lists each assumption that moved, one line each: weaker, stronger, new, or now citing your answer, with its bet. Click one to open it.

![Home: the recommended next action and the four phases](docs/img/steps.png)

The sidebar: **Home**; **Bets**, which you can fold away, grouped by horizon; **Evidence** (riskiest assumptions, questions and answers, sources, competitors); and **Outputs** (executive summary, value vs cost, ideas to consider).

### What would change this decision

Every bet opens with **What would change this decision**: the call as it stands (from the value-and-cost rules when the bet has numbers, otherwise from its assumptions: doesn't stand up yet, not ready to back, mostly or well supported), then the bet's riskiest assumptions that aren't holding, at most three, riskiest first. Each says why it matters and how you'd find out: the check planned or suggested for it, and what result would count either way, or its result once recorded. **Suggest how to check these** asks the model for the cheapest check for just those assumptions. Everything else on the bet page is the detail behind it, folded away until you want it: what it depends on (each assumption with its evidence), the case, value and cost, and who else does this. **Add context** at the top of every bet tells the model something about that bet in your own words.

Evidence about the outside world (web, Hacker News, customer evidence and your notes) is flagged **Stale** once it's a year old. It still counts; the flag says it's worth checking it's still true.

### Riskiest assumptions

**Riskiest assumptions**, under Evidence in the sidebar, is where exploring work happens, though it works at any stage.

- **Riskiest assumptions** are ranked by a rule you can read: how much the bet depends on the assumption (the model says high, medium or low when it assesses), times how untested it is (untested or contradicted counts fully; otherwise one minus its confidence), a little more for Now than Later. Holding assumptions aren't listed.
Tests are optional. Nothing pushes them until you plan one or ask for suggestions; after that, Next up reminds you about suggestions waiting and results to record.

- **Suggest tests for the riskiest** asks the model for the cheapest test that would tell you something about each risky assumption without one, with what result would count either way. It sees the tests you already have and reuses one where it would settle an assumption, and one new test can cover several assumptions: a single side-by-side trial might settle three. It stops suggesting while eight suggestions are waiting for your review. Suggestions wait for you: **Plan it** or **Not now**. You can also **Plan a test** of your own.
- **Record the result** when a test is done: what happened in your words, whether it supported the assumption, went against it or was inconclusive, and how much it should count. The result becomes evidence on the assumption, quoted and checked like any other, and the bet is re-scored straight away. Removing a test removes its evidence.
- **Write an interview guide** turns the untested assumptions into 8 to 12 questions about what people have actually done, with what to listen for and what not to ask. After the interviews, upload the transcripts as [customer evidence](#customer-evidence).

Tests and their results are kept through re-assessments.

### 6. Find evidence online

With a search key added in **Settings** (Tavily, Brave or Exa), or Hacker News turned on, open **Home** and select **Find evidence** (under Gather evidence).

The model writes searches for each demand, competitive and strategic assumption, reads the results, and adds any it can quote as evidence. Bets are re-scored with the same rules. If a bet's rating changes or an assumption stops (or starts) holding, the bet is flagged with the reason and the page behind it. Checking the demo saves a copy, so the demo itself never changes.

A check makes a few searches per assumption on each search service you've turned on, and a model call for each batch of results.

### Correct what the model got wrong

The first assessment is only as good as the model's reading of your roadmap, so you can correct it:

- **Answer its questions.** The model asks only where your answer could change the assessment, and says what it could change, for example "could move this from untested to holding". Each question appears on the bet's page, beside the assumption it's about. Pick one of the suggested answers, write your own, or choose **Don't know yet**, which closes the question without re-asking it and leaves the assumption untested. The first assessment asks at most five questions; each re-assessment asks at most two, so answering doesn't just produce more questions. All of them are also listed under **Questions and answers**.
- **Add context or corrections** in your own words, for example "by 'agents' we mean scheduled checks". **Add context** is on Home and on every bet.
- **Edit the original text** you wrote or uploaded. Quotes are re-checked against the new text, and any that can no longer be found stop counting as evidence.
- **Edit bets and assumptions directly:** rename a bet or change when it's planned, reword or retype an assumption, add one the model missed, or remove anything that's wrong. Your edits are labelled and kept.

Answers and context become sources the model can cite, and they take priority over the original documents. Select **Re-assess** (on Home, or under Questions and answers) to apply them. It revises the current assessment rather than starting again, so bets and assumptions keep their identity: your notes, web evidence, competitor links and edits all carry across. Afterwards, **Questions and answers** lists what moved (each assumption that changed status, appeared or was removed, and whether it now cites your answer), each assumption is marked with its change, and every answer shows how many assumptions cite it.

![Questions and answers](docs/img/context.png)

### Share a result

- **Card:** every bet has a **Card**: its rating, what it depends on, and the single piece of evidence that best explains the rating. Select **Full size** for a 1200 × 627 version, the size LinkedIn uses for images in posts, ready to screenshot. The executive summary links to the card for your **most fragile bet**.
- **Share as a page:** download a whole roadmap, one bet or a card as a single page that opens in any browser with no server. Nothing is published; you decide where the file goes. By default your documents, notes and answers are reduced to the passages quoted as evidence, so citations still work without sharing the full text. Questions, answers and your original documents are never included.

![A bet's card](docs/img/card.png)

### Jira and GitHub

Both are read-only, and set up under **Settings**, where **Test** checks the connection.

- **Jira Cloud:** your site (`https://your-team.atlassian.net`), the email you sign in with, and an [API token](https://id.atlassian.com/manage-profile/security/api-tokens). Classic tokens and tokens with scopes both work; a token with scopes needs `read:jira-work` and `read:jira-user`, or the granular read scopes for issues, projects and users. Enter a project key such as `PAY` to import its open issues in board order, or any JQL search, such as `project = PAY AND labels = roadmap`. Jira Server and Data Center aren't supported yet.
- **GitHub:** a [fine-grained token](https://github.com/settings/personal-access-tokens/new) with read access to issues, and to projects if you use a project board (or a classic token with `repo` and `read:project`). For a board, paste its address, such as `https://github.com/orgs/acme/projects/3`; its Status column sets the horizons. For a repository, enter `owner/name`; milestones and `now`/`next`/`later` labels set the horizons. Public repositories work without a token, but GitHub then allows only 60 requests an hour, so comments aren't read.

Up to 100 open items are imported, with up to five recent comments each. Closed and done items are left out.

**Adding to an existing roadmap.** Open **Sources** on any roadmap to add Jira or GitHub to it, alongside what's already there. **Update** imports the same source again: changed tickets replace their old text, new ones are added, and tickets no longer open are listed under "No longer open" so the assessment can see they left the board. The horizons you chose last time are kept. Quotes already cited follow their passage to wherever it now sits, and your notes, answers, edits and web evidence are untouched. Re-assess afterwards to use the changes.

**A repository's docs and activity.** Under **Sources**, choose *GitHub: a repository's docs and activity*. It reads the README and other top-level Markdown, Markdown under `docs/` (and `adr/`, `decisions/`, `rfcs/`, `design/`), the changelog, a summary of the folder structure and languages, and commits and merged pull requests from the last 90 days. It doesn't read the source code (for that, see Check the code below). You see every file and can untick any before anything is sent; files you untick stay unticked when you update. The assessment treats all of it as evidence about what has been built, how and how fast, which matters most for effort and feasibility assumptions, and never as evidence that customers want something.

### Check the code

Docs say what the team believes about effort and feasibility; the code shows whether it's true. Once a repository is added under **Sources**, tick **Let Check the code read source files** and select **Check the code**. For each assumption the code can inform (how much work something is, whether it's feasible, what it depends on, whether part of it already exists), the model looks at the repository's file list and names the files to read, plus a couple of terms to search for. The app reads at most four files per assumption and 15 in all, each cut to 12,000 characters, and the model quotes the lines that matter. Quotes are checked word for word, bets are re-scored, and changes are flagged as with an evidence search. **Files read last time** lists which files were read for which assumption, and why.

It never reads demand assumptions, and it skips files that might hold secrets (`.env` files, keys, anything named like secrets or credentials), lock files, build output and binaries. With a GitHub token it uses GitHub's code search; without one it matches the search terms against file paths. Untick the box to turn it off; code evidence already gathered stays until you check again or re-assess.

### Customer evidence

What customers said is usually the strongest evidence a roadmap has, and it comes in piles. Under **Sources**, in **Customer evidence**, choose what the files are (interviews, support tickets, sales call notes, survey answers), how much they should count (low, medium or high trust), and upload up to 20 text, Markdown, PDF or CSV files. A CSV export of tickets or survey answers is read one row at a time.

The model reads them against every assumption and suggests the strongest quotes for and against, up to four per assumption. Each quote is checked word for word against the file, and any that can't be found are dropped. Nothing counts yet: the suggestions wait under **Waiting for your review**, grouped by assumption. Tick the fair readings and **Accept**: they become evidence with the trust you chose, marked as customer evidence, and the bet is re-scored straight away. **Reject** throws the rest away. Sections of the files that nothing cites aren't kept. Accepted customer evidence carries through re-assessment, like notes and web evidence.

### Post to Jira

When a roadmap was imported from Jira, each bet has **Post to Jira** beside Card and Share. It drafts a short comment from the assessment, by fixed rules rather than the model: the rating and confidence, how the assumptions stand, the weakest one, value and cost if set, and the last change. It suggests the ticket the bet came from. You can edit the text and the ticket; nothing is sent until you select **Post comment**, and nothing else in Jira changes. The bet page then shows where and when it was posted. A Jira token with scopes needs `write:jira-work` to comment.

### Hacker News

Hacker News search is on by default and needs no key. Finding evidence online and the competitor map search it alongside your other search services, so you can run both with Hacker News alone if you have no search key. Comments are included, because that's often where people describe a problem in their own words. Turn it off in **Settings**.

### Add evidence from your own conversations

Open an assumption and select **Add evidence from a conversation**. Write what was said, where it came from (for example, "Customer calls, December") and when. Say whether it supports the assumption or goes against it, and how much you trust it:

| Trust | Use it for | What it does |
|---|---|---|
| **Low** | One person, or second-hand | Counts as some support, but can't make an assumption hold on its own. Against an assumption: takes off 5 points. |
| **Medium** | First-hand, from a few people | Counts as support. Against: takes off 10 points. |
| **High** | Consistent across many conversations, or backed by data | Counts like a document or web page. Against: takes off 20 points. |

You can change a note's trust or remove it at any time, and the bet is re-scored immediately.

The same weighting applies to other evidence. Evidence the model marks as **indirect** (general advice, opinion, another market, or a vendor's claim about itself) counts like a low-trust note, and is labelled in the app. **Your own answers and context** count as medium trust, and only for facts about you and your product, never as proof that customers want something. Documents and direct web evidence count in full.

Each search for evidence online also re-judges the earlier web and Hacker News evidence for the assumptions it searches, so old evidence is held to the current rules, and evidence that no longer bears on an assumption drops out. Notes appear in the executive summary as team notes, with their trust level.

### 7. Map competitors

Select **Map competitors** on Home or on the Competitors page (it needs the Anthropic key and a search source). It searches for products that do what your product and each bet do, then:

- lists each competitor with a quote from a page showing what it does (any it can't quote is dropped)
- marks which bets each one overlaps with, as **direct** or **partial**
- notes who wrote the page each competitor was found on: its own site, an independent page, or **another competitor** (vendors' "best tools" lists usually rank themselves first, so treat those as marketing)
- links to a competitor's own website only when it appeared in the search results

It always searches the product's category as well as its features, so the obvious incumbents aren't missed.
- adds **Who else does this** to each bet, with where it might stand out and where it doesn't

Select **Competitors** in the list to see the whole map. To share it, **Download as a page** gives a single HTML file anyone can open, **Download CSV** opens in a spreadsheet, and **Copy as Markdown** is ready to paste into a doc or chat. Each competitor keeps its quote and source link; nothing else from your roadmap goes in. Mapping again replaces the previous map. It makes up to five searches on each search service you've turned on, and two model calls.

Each assumption is **holding**, **weakly supported** (real support, not enough to hold), **not holding** (the evidence goes against it) or **untested**. A bet is rated A–E only once at least half its assumptions have been tested; until then it shows **NR** (not rated), rather than a low rating. Mapping competitors and checking the web are the quickest ways to give them evidence.

Your roadmaps appear in the **Roadmap** menu, newest first, with the demo last, and are saved as JSON in `books/`. The app reopens the one you used last. **Delete** next to the menu moves a roadmap to `books/deleted/`; move the file back to restore it.

### 8. Executive summary

Select **Executive summary** at the top of the list, then **Write summary**. It needs only the Anthropic key. The model writes a one-page read of the whole roadmap: the headline conclusion, where it stands out, where it's exposed, what's untested, next steps that would produce evidence, and the limits of the analysis.

It writes only from the roadmap's assessment, adding nothing of its own, and any reference to a bet or source that isn't there is removed. The numbers at the top (bets by rating, untested assumptions, flags, competitors) are counted, not written by the model. If you re-assess, find evidence online or map competitors afterwards, the summary is marked out of date.

### 9. Ideas to consider

The review is deliberately sceptical: it asks whether each bet will pay off. That's the wrong frame of mind for new ideas, so **Ideas to consider** is a separate step. It looks at the same assessment from five fixed angles, so the ideas spread out instead of all being the obvious next feature:

- **A different user:** someone else with the same problem, or a sharper version of it
- **A different job:** something else people could use what you've built for
- **Turn a finding round:** what product the strongest evidence against you is asking for (if people abandon tools because they're noisy, the opening may be the quiet one)
- **Start narrower:** the smallest version one kind of person would want badly
- **Use what's there:** something your existing work makes easy that isn't on the roadmap

Each idea says what prompted it, with links to the bets and sources behind it, and the cheapest first test. Ideas that don't point at anything real in the roadmap are dropped. They're ideas to consider, not findings, and they never change a rating.

### 10. Value vs cost

Open **Value vs cost** under Outputs. **Estimate value and cost** asks the model for a rough value a year, a cost in team-weeks (or your own weeks, for a solo build) and a cost of delay for each bet, from the roadmap's own evidence, with a sentence or two on how it got there. Change any of them on the bet's page under **Value and cost**; numbers you set are marked as yours and never overwritten by a new estimate. Set the currency at the top of the page.

The chart puts each bet's value against its confidence, and the table suggests what to do, by fixed rules:

- worth at least the middle value and 65% confidence or more: **back it**
- worth at least the middle value, less confident: **test first**, cheaply, before committing
- worth less, well supported and nothing contradicted: **do it if it's cheap**
- worth less and the evidence is thin or against it: **consider stopping**

![Value vs cost: each bet's value against its confidence, with a suggestion](docs/img/portfolio.png)

Within each group, the bets losing the most value per team-week of delay come first. The suggestions are relative to the rest of the roadmap, so changing one bet's numbers can move another. None of this changes a rating: a valuable bet can still rest on weak evidence, and the point is to see both.

### Command line

The same features work without the browser:

```bash
roadmap-underwriter demo                                       # print the demo roadmap
roadmap-underwriter underwrite ./my-docs --project "My product" # assess a folder of documents
  # add --stage exploring|validating|scaling and --goal "what you're trying to find out"
roadmap-underwriter check book.json                            # check a saved roadmap against the web
roadmap-underwriter competitors book.json                      # map a saved roadmap's competitors
roadmap-underwriter summary book.json                          # write an executive summary
roadmap-underwriter directions book.json                       # suggest directions to take the product
roadmap-underwriter economics book.json                        # estimate value and cost, and suggest what to back or stop
roadmap-underwriter eval                                       # run the evaluation suite
roadmap-underwriter show book.json                             # print a saved roadmap
```

### If something goes wrong

| What you see | What to do |
|---|---|
| `command not found: roadmap-underwriter`, or on Windows `'roadmap-underwriter' is not recognized` | The virtual environment isn't active. It only lasts for one terminal window, so run `source .venv/bin/activate` (Windows: `.venv\Scripts\Activate.ps1`) in each new window. You'll see `(.venv)` in the prompt. |
| Windows: `running scripts is disabled on this system` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again. |
| **Assess roadmap** is greyed out | The app has no Anthropic key. Add one in **Settings**. If you edited `.env` by hand, check it's named `.env` (Windows can hide a `.txt` ending) and in the folder you ran `serve` from, then restart. |
| Settings says a key is "from your system environment" | It's set outside the app, which takes priority over `.env`. Change or remove it in your system settings. |
| `Roadmap Underwriter only accepts requests to this computer` | The app only answers at `127.0.0.1` or `localhost`. To open it from another device, add that host name to `ROADMAP_UNDERWRITER_ALLOWED_HOSTS` in `.env` and start it with `--host 0.0.0.0`. Anyone who can reach it can then use your keys. |
| `pip` fails on an old Python | Install Python 3.11 or later and recreate `.venv`. |
| `ModuleNotFoundError: No module named ...` after updating | A new version needs a new package. Run `pip install -e ".[web,llm,pdf]"` again. |
| **Find evidence online** or **Map competitors** says it needs keys | Add both keys in **Settings**. |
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

---

Web search results come from the services you turn on: [Tavily](https://tavily.com), [Search by Brave](https://brave.com/search/api/) (Brave Search API), [Exa](https://exa.ai) and [Hacker News](https://news.ycombinator.com).
