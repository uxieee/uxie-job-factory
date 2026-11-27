# uxie-job-factory-ojp

OnlineJobs.ph companion plugin for uxie-job-factory. It runs a local MCP server (`ojp`) on your own
machine and uses your own browser login. No hosted service.

## Requirements

- Node 18 or newer
- Google Chrome
- The chrome-devtools-mcp plugin, whose browser profile you log in to once
- macOS (confirmed). Other systems are not tested.

## Setup

Install the plugin, then run `/uxie-job-factory-ojp:ojp-connect`. You log in yourself; the site's
reCAPTCHA is yours to pass.

## Sending

`apply_to_job` sends a real message and cannot be undone. Without `confirm:true` it only returns a
preview. It spends 1 apply point unless you ask for more. Using this tool is subject to the
site's own terms; mass or copy-pasted applications can get an account banned.

## What has been proven

The SEND half of `apply_to_job` was executed live on 2026-09-11, in the standalone server this
plugin was copied from. The tests here are fully mocked (no test makes a network call) and use
made-up pages. Server internals are described in `mcp-server/README.md`.
