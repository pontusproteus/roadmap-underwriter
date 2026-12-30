# Roadmap Underwriter

**A living record of your product bets. AI does the legwork and argues against you; you make the calls.**

**[Try the demo →](https://pontusproteus.github.io/roadmap-underwriter/)** No install or sign-up needed.

Product calls get researched in AI chats, then lost. The answers scroll away, the assistant builds your case rather than the case against, and nothing updates when a rival ships. This keeps one record instead: every bet, what it depends on, the evidence for and against, and what changed.

![A bet: the call as it stands, and what would change it](docs/img/bet-file.png)

## What it does

- **Does the legwork.** Reads your roadmap and docs, or imports them from Jira or GitHub, then gathers evidence from the web, Hacker News, competitors, customer transcripts and your own notes.
- **Argues against you.** Finds what each bet depends on, including what nobody wrote down, and looks for evidence on both sides. Every quote is checked word for word against its source.
- **Keeps checking.** Searches again as things change, and flags which bets got weaker or stronger, and why.
- **Says what would change the call.** Each bet opens on the call as it stands (back it, test it first or stop), the riskiest assumptions behind it, and the cheapest way to find out.

The model reads; fixed rules score. A rating means the same thing every time, and you can always see why it moved.

It works on **a new idea** (start from a description, no roadmap needed; a side project isn't judged like a company's big bet) or **an existing roadmap** (a sceptical second opinion before the review).

## What it doesn't do

It doesn't decide for you, replace talking to customers, or sync back to Jira. It's a tool for one person, not a shared workspace, and value and cost are rough on purpose.

## Run it yourself

You need Python 3.11 or later, and one of these for Claude to do the reading (the demo needs neither):

- **Your Claude plan:** if you have [Claude Code](https://claude.com/claude-code) installed and signed in, the app uses it, so assessments count toward your plan's usage and nothing extra is billed.
- **An [Anthropic API key](https://console.anthropic.com/):** pay per use; a typical roadmap costs a few pence.

```bash
git clone https://github.com/pontusproteus/roadmap-underwriter
cd roadmap-underwriter
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[web,llm,pdf]"
roadmap-underwriter serve
```

Open **http://127.0.0.1:8000** and select **New roadmap**. If it doesn't find Claude Code, it asks for an API key or how you'd like Claude to do the reading, and for Jira or GitHub access if you import from them; everything is saved on your computer. Search keys ([Tavily](https://tavily.com), [Brave](https://brave.com/search/api/) or [Exa](https://exa.ai)) are optional and live in **Settings**.

To update: `git pull`, then run the `pip install` line again.

**What leaves your computer:** your roadmap text goes to Anthropic when you assess it (through your API key or your own Claude Code), and search queries (never your documents) go to the search services you turn on. Jira and GitHub are only read when you import, and only written to when you post a comment you've seen. If you use it from Claude, what a chat reads from your roadmap becomes part of that chat. Roadmaps are saved in a local `books/` folder and keys in `.env`. No accounts, no analytics. [The full list](docs/guide.md#what-leaves-your-computer).

## Use it from Claude

Ask about your roadmap, or tell it what you've learned, from a chat in the Claude desktop app. *"What's riskiest on the roadmap?"* gets the call and the one or two assumptions that would change it, with a link that opens the bet in the app. *"The finance lead at Acme said they'd switch if it does pay-by-bank"* gets filed as evidence on the right assumption, in your words, and re-scored by the same rules.

The chat is a quick way in; the record stays in the app. It reads and adds, but it can't rewrite a rating, and it doesn't paste long reports back into the conversation.

Setting up takes a few minutes: add `mcp` to the install, then run `roadmap-underwriter mcp --print-config` and paste what it prints into the desktop app. Optionally, add [the skill](https://pontusproteus.github.io/roadmap-underwriter/roadmap-underwriter.skill) so Claude knows how to use it. [Step by step](docs/guide.md#use-it-from-claude).

## Learn more

- **[Guide](docs/guide.md):** every feature in the order you'd use it, using it from Claude, the command line, and fixes for common problems.
- **[Decision log](docs/decision-log.md):** why it works the way it does.
- **[Evaluation suite](evals/README.md):** how the assessments are tested.

**Why the name:** it borrows from credit underwriting, where I shipped AI underwriting into production: state the assumptions, rate on evidence, and keep re-checking.

For contributors: `pip install -e ".[web,llm,pdf,dev]"` then `pytest`. The tests use recorded responses, so they need no keys.

## Licence

MIT

---

Web search results come from the services you turn on: [Tavily](https://tavily.com), [Search by Brave](https://brave.com/search/api/) (Brave Search API), [Exa](https://exa.ai) and [Hacker News](https://news.ycombinator.com).
