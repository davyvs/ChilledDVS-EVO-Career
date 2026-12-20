"""Copy to evo_app_builtin.py next to evo_drift.py before a build. The real file holds your relay address and
secret and must never be committed (it is in .gitignore)."""
SETTINGS = {"relay_url": "https://example.com/api/evo-app", "relay_secret": "CHANGE-ME"}
