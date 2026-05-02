# sandbox-web

Disposable static-web playground for Project Jarvis.

## Purpose

This project exists **only** so Jarvis (Qwen → Gemini/Codex/Claude routing) has a
safe surface for end-to-end tests:

- routing decisions
- task packet generation
- Codex edits to real files
- review / recovery flows
- Claude escalation rehearsals (when wired)

It is **not** a product. Anything here may be overwritten, rewritten, or
deleted by an agent run. Do not put real content, secrets, or anything you
cannot afford to lose in this directory.

## Constraints

- Plain HTML / CSS / JS only.
- No package managers, no build step, no Node dependencies.
- No Next.js, no React, no frameworks.
- No network calls or API keys.
- All assets stay local to `projects/sandbox-web/`.

## Try it locally

Open `index.html` directly in a browser, or:

```sh
cd /Users/syedraza/AI/jarvis/projects/sandbox-web
python3 -m http.server 8765
# then visit http://localhost:8765
```

## Structure

```
projects/sandbox-web/
├── README.md      # this file
├── index.html     # one-page demo surface
├── styles.css     # minimal styling
└── script.js      # tiny vanilla-JS interaction
```

## Reset

If an agent run leaves the project in a weird state, `git restore` it from the
last good commit. There is no other state to clean.
