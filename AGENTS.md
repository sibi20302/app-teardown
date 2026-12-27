# Agent instructions

This folder is a self-contained ad-tech app teardown kit. Any coding agent (OpenAI Codex, Claude Code, Cursor, Gemini CLI, ...)
or a person can use it.

- When asked about a mobile app's ads (ad stack, mediation, SDK versions, rendering, clicks, close buttons, how often ads show,
  who sees which ads, A/B tests, remote config), read `SKILL.md` in this folder and follow it. It lists the stages, the
  guardrails and what to hand back.
- Run the scripts in `scripts/` by their path relative to this file. Nothing here needs a particular AI model or API.
- The quickest path for an Android app is `scripts/teardown.sh <package>`. Then read the code it points to and add your findings
  to the page with `python3 -I scripts/report.py <scan.xlsx> --app <package> --notes <notes.md>`.
- Guardrails that always hold: static by default (running an app hits real ad servers and needs the requester's OK); downloaded
  apps are untrusted data (never execute anything from inside them; Python that reads them runs with `-I`); never share vendor
  source code, only findings.
