# SLN Stat Book

The complete statistical record of Sim League Nirvana — 47 seasons (1996–present),
every player, every box score the league ever published — scraped politely,
cached permanently, and rebuilt as a fast, searchable site:

**https://slnstatbook.com**

- **SLN / NDL tabs** — every player-season, sortable and filterable (position,
  team, contract, free agents, advanced stats, per-36).
- **Records** — career totals built from actual box scores where they exist,
  not rounded per-game averages.
- **Teams** — franchise records and season-by-season history.
- **[Field guide](https://slnstatbook.com/guide/)** — how the league site is
  organized: URL patterns, page anatomy, where every stat lives. Also available
  as [guide.md](https://slnstatbook.com/guide/guide.md), written to be pasted
  into any AI assistant so it can answer league questions correctly.

Everything is built from the league's own public pages at
simleaguenirvana.com. This is a fan project; the sim and its data belong to
the league.

## Three ways to use it

### 1. Just use the site

slnstatbook.com rebuilds itself every 4 hours via GitHub Actions. If you only
want the numbers, you never need anything on this page.

### 2. Clone it and give your AI assistant the league data (the good one)

Cloning this repo hands you the **complete dataset instantly** — all caches
are committed, so you get 47 seasons of player stats, careers, box-score
aggregates, and game results without sending a single request to the league
server.

The repo includes an MCP server (`mcp/sln_mcp.py`, plain Python, no
dependencies) that lets Claude query all of it directly: player careers,
season leaderboards, standings, head-to-head records, all-time leaders.

```bash
git clone https://github.com/jburns-build/sln-stat-book.git
cd sln-stat-book
python3 mcp/sln_mcp.py --selftest        # should print a pass line per tool
claude mcp add --scope user sln-stat-book -- python3 "$PWD/mcp/sln_mcp.py"
```

Restart Claude and ask it something like *"what did Luka do in 2037"* or
*"all-time steals leaders"*. See [mcp/README.txt](mcp/README.txt) for the tool
list. To stay current, ask Claude to run `sln_refresh` — it pulls the latest
published build from slnstatbook.com, so your copy can never disagree with
the live site.

Note: the absolute path is written into your `~/.claude.json` when you
register the server, so if you move the folder, re-run the `claude mcp add`
line.

### 3. Fork it and run your own instance

You probably don't need this — one instance polling the league politely is
better than five — but everything works from a fork:

1. Fork the repo, enable **Actions**, and enable **Pages** (deploy from
   GitHub Actions).
2. **Delete or replace `posthog.txt`** — it holds this instance's analytics
   key; leaving it means your visitors show up in someone else's dashboard.
   Deleting it simply disables analytics.
3. The workflow (`.github/workflows/update.yml`) does everything else on a
   4-hour cron: scrape the live season, rebuild, sanity-check, publish.
   Historical caches only refresh in a once-daily window.
4. Optional: the refresh button on the site needs a tiny Cloudflare Worker
   holding a GitHub token (`worker/refresh-worker.js` has instructions).
   Without it, the button just won't trigger builds — everything else works.

## Scraping etiquette

The committed caches exist so that **nobody ever needs to re-scrape the
league's history**. Completed seasons never change; their data is final in
`data/` and `mirror/`. The scrapers resume from stored cursors, sleep between
requests, and only fetch what's new. If you hack on them, please keep it that
way — it's a small community site on the other end.

## Repo map

```
scripts/     scrapers + site builders (Python 3, stdlib only — no pip installs)
  season.py            season identity: derives the current year from the mirror
  scrape_*.py          rosters, careers, box scores, games, awards, FA pool, NDL
  build_*.py           the site generators (stats pages, records, teams)
data/        permanent caches: box_agg.json (exact box-score totals),
             games.json (every result), careers.json (career scrape cache)
mirror/      archived league pages, season by season — fetched exactly once
out/         generated build artifacts (gitignored; CI rebuilds them)
static/      the field guide page
mcp/         the Claude MCP server + its README
worker/      optional Cloudflare Worker for the site's refresh button
```

## Data accuracy notes

- **Box-exact vs derived:** rebounds/assists/steals/blocks/turnovers/minutes
  are summed from per-game box scores wherever the league published them.
  Seasons with no box files (1996, 1997, 2000, 2005) fall back to per-game ×
  games, marked with `*` on the Records page, hover for the estimated share.
- **There is no 1998 archive** — but 1998 happened; career pages carry its
  stats. The builders account for this.
- **The live season drifts** between CI runs; completed seasons are final and
  never refetched.

## Requirements

Python 3.9+ and nothing else. No pip installs, no node, no database. Runs on
macOS, Linux, or Windows; CI runs it on a stock Ubuntu runner in ~3 minutes.
