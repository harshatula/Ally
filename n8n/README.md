# Ally — Optional n8n Automation Workflow

> **Team TechForage · Aavishkaar 48-Hour Hackathon**

This folder contains [`ally_workflow.json`](ally_workflow.json), an optional, asynchronous **n8n** workflow for routing post-call logs and safety escalations outside the live audio loop.

> **Status:** Optional template only — Ally runs without `n8n`. By default `N8N_WEBHOOK_URL` is blank, so no webhooks are sent.

## How to Enable

1. Start a local or hosted `n8n` instance.
2. Import `n8n/ally_workflow.json` in the n8n UI.
3. Attach downstream nodes (e.g., Telegram/Gmail/Slack for `Format Alert Message`, or Notion/Sheets for `Format Call / Task Log`).
4. Activate the workflow and set `N8N_WEBHOOK_URL` (and optional `N8N_WEBHOOK_SECRET`) in root `.env`.
5. Restart the FastAPI backend / GSM bridge.
