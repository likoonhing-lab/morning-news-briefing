# Morning News Briefing

A calm, warm-broadsheet morning news webpage built automatically every day at **05:00 UK time (`Europe/London`)** via GitHub Actions and published on GitHub Pages.

Designed to be listened to in **any browser** in **English or Cantonese (廣東話)** using the built-in **Read aloud** button (Web Speech API), while staying cleanly formatted for **Microsoft Edge Read Aloud** (`Ctrl + Shift + U`):

- **15 stories every morning**: Top 5 UK, Top 5 Global, and Top 5 Hong Kong
- **English / 廣東話 toggle**: Switch instantly between English and Hong Kong Cantonese (`yue`, with Hong Kong vocabulary normalization) — updates both the page text and spoken voice, even mid-story
- **Built-in Read aloud player**: Play/pause/resume, previous/next story, stop, reading speed (`0.9×`–`1.5×`), voice selector (auto-picks `en-GB` or `zh-HK`/`yue` Cantonese voices), gentle live highlight, and per-story **Listen** buttons
- **Radio-bulletin pacing**: ~60–90 words per story (~8–9 minutes listening)
- **Clean spoken structure**: Natural welcome, section transitions, spoken outlet credit (*"Reported by BBC News."* / *"由BBC新聞報道。"*), and closing sign-off
- **TTS-friendly text cleanup**: Strips raw URLs, photo credits, tracking params, and expands currencies (`£2.5bn` → `2.5 billion pounds`, `HK$5m` → `5 million Hong Kong dollars`), percentages, and common abbreviations
- **Zero API keys, free forever**: Pure Python standard library (`scripts/build_briefing.py`)

## Sources

- **UK**: The Guardian, BBC News, Sky News
- **Global**: The Guardian, BBC News, Al Jazeera
- **Hong Kong**: RTHK News, South China Morning Post, Hong Kong Free Press

## Schedule (GMT / BST Automatic)

GitHub Actions cron schedules run in UTC, so `.github/workflows/daily-briefing.yml` wakes at both `04:00 UTC` and `05:00 UTC` and executes only when `TZ="Europe/London"` is `05:00`.

You can also run it on demand from **Actions → Daily 05:00 UK Morning News Briefing → Run workflow**.

## Local Build

```bash
python3 scripts/build_briefing.py
```

The self-contained output page is written to `site/index.html`.
