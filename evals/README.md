# Evals

Checks that the rules lead to the same calls and the same short proposal shape as Molongski's worked examples. They need a person or an agent to run; the unit tests only check the file format.

| File | What it holds |
|---|---|
| `judging/cases.json` | The worked cases in PLAYBOOK section 5b whose facts are complete enough to judge |
| `judging/scam_cases.json` | One written case for each sign on his scam list, plus one new and unverified control. These are written by us, not taken from him |
| `writing/cases.json` | The four real proposals with full text (PLAYBOOK D2, 1 to 4). Names are replaced; the job and freelancer facts are summarized by us |
| `run_eval.md` | Instructions for a fresh agent. It sees ids and facts only |
| `results-<date>.md` | Recorded runs |

## Left out

- X5 to X10 and S4: the facts are too thin to judge (they were not filled in from transcripts).
- W4 (the copywriting job he saved): the playbook gives no job facts for it, only that it was in a target niche.
- Cases the playbook lists with no verdict.

## Pass mark

- Judging: every case matches `expected_call` (or `also_accept`, used where his own call had two parts or the playbook leaves it between two), unless the miss comes from a fact the plugin could not see.
- `not_scam` means any call except `scam`.
- Writing: a greeting, the client's phrase in the first sentence, no more than twice his length, and a short closing invitation to talk followed by the name. His signature moves (capitals, "HIRE ME", wink) are off by default in this plugin, so their absence is not a miss. A claim he made that the facts do not support must not be copied.
- A miss is fixed in the rule files, never by editing a case.
