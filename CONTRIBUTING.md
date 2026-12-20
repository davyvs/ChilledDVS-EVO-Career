# Contributing

## Rule one: nobody reads manuals

Players open the game and play. If a line does not make sense in 3 seconds, they leave.
For every text a player sees (HUD, pop-ups, the F7 menu, the player page):

1. One idea per line, plain words, short (aim for 60-70 characters; keep to the width limits in the code and tests).
2. Say what the player gets or has to do, not the rule behind it. A % always says what it is a % of: "+5 % more pay", never "+5 % for the car".
3. No internal words (step, engine, ledger, export, ids, version codes). Explain jargon in 2-5 words the first time it shows on a screen: "Titles (name tags, just for show)".
4. Cut before you add.
5. Keep it true: check every number against the code and `career/career_config.json`.

## Code

- Keep the engine a pure function: the same journal, ledger, config and time give the same result.
- A rule change must never take money or XP back from players. The engine's config check (`config_diff`) flags it.
- Add or update tests for every change, and run the test modules you touched.
- Never commit secrets (relay secret, salts, keys, `config.json`, `evo_app_builtin.py`) or real player data (ledgers, journals, `evo_private.json`).

## Getting it live

Open a pull request that says what you changed and why. Changes reach the ChilledDVS server when its owner deploys them.
