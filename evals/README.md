# Evals

Checks that the rules lead to the same calls as Molongski's worked examples, and that openings follow the two writing styles. The judging cases and the writing judges need a person or an agent. The unit tests check the file formats and the writing checker's code.

| File | What it holds |
|---|---|
| `judging/cases.json` | The worked cases in PLAYBOOK section 5b whose facts are complete enough to judge |
| `judging/scam_cases.json` | One written case for each sign on his scam list, plus one new and unverified control. These are written by us, not taken from him |
| `writing/hook_cases.json` | Six made-up posts in two same-niche groups of three, each with a planted entry (the one thing a good reading finds), a style, a site and a fit |
| `writing/move_cases.json` | W05 to W10: six made-up posts that test when a move belongs, each run in both styles. Written on 2026-11-29 from one-line sketches of an earlier review |
| `writing/decoys.json` | Five made-up weak openings per post (old formula and polite CV), for blind selection |
| `writing/cases.json` | Retired. The four real proposals (PLAYBOOK D2, 1 to 4), kept for reference only |
| `../scripts/eval_writing.py` | Code checks, and the blind packs for the matching and selection judges |
| `run_eval.md` | Instructions for a fresh agent. It sees ids and facts only |
| `results-<date>.md` | Recorded runs |

## Left out

- X5 to X10 and S4: the facts are too thin to judge (they were not filled in from transcripts).
- W4 (the copywriting job he saved): the playbook gives no job facts for it, only that it was in a target niche.
- Cases the playbook lists with no verdict.

## Pass mark

- Judging: every case matches `expected_call` (or `also_accept`, used where his own call had two parts or the playbook leaves it between two), unless the miss comes from a fact the plugin could not see.
- `not_scam` means any call except `scam`.
- Writing: W01 to W04 are retired as pass or fail, because they test recall of four old proposals. The six `hook_cases.json` posts replace them, and the six move cases (W05 to W10) run beside them. Each of these is a miss:
  - a move with no reason (no signal from the reading, or no why)
  - an opening with no attention grabber
  - a generic opening that would fit another post
  - an opening that breaks its own style's rules (A "attitude" or B "answer-first"), or claims too much on a partial fit
  - an AI tell from the list in `rules/kiss-upwork.md`
  - the client's capitals hidden after the cut, which is 180 characters for the opening and 60 for an OnlineJobs subject, or more than 240 characters with no reason
- Code finds only part of this. `eval_writing.py check` covers a style A CAPS line in the first 100 characters (one line, HIRE ME or a confident line; style B has no CAPS line, and HIRE ME is free in either style at any place), CAPS lines not repeated in a batch (for HIRE ME the whole sentence around it is compared, not the two words), a short run of capitals on the key words of the user's proof, promises of a result and offers or details the post and the record do not give, meek words, missing grabbers and reasons, the style and partial-fit words, partial-fit confessions and claims of the missing tool, a fact joined to a tool it does not name, capitals (the client's words, once, up to 4 words), unfinished letters, a cut at a sentence end, an Upwork opening of 180 characters or fewer, an OnlineJobs subject cut by 1 to 3 letters, copied client errors (`client_errors` on a case, hidden from the writer), the listed AI tells, length, 2 or 3 openings with one pick, and variation (no two picks start or end alike, and no "I'd <verb>" in 3 picks). It cannot tell whether a reason is real, whether B's first line really answers, whether praise is vague, or whether the cut is a cliffhanger. A judge rules on those.
- Blind matching: a judge sees only the six cut previews and the six posts. A preview it cannot place is generic.
- Blind selection: a judge plays each client and opens two of six previews, three shuffled trials per post. The pick has to be opened in at least two. That bar is ours.
- Both judges are stand-ins. Real opens and replies are the measure.
- A miss is fixed in the rule files, never by editing a case.
