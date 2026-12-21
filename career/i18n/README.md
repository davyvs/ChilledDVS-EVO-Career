# Languages (app 6.3, Dec 2026)

The app keeps writing English. `career/evo_i18n.py` translates each text as it is drawn (canvas hook, the fit and
wrap helpers, chips, toasts, the voice). Missing text simply stays English, so a gap never breaks a page.

- `catalogue.json`: every player text of the app and the career engine (`extract.py` makes it from the code).
- `out/b*.json`: the Spanish batches, `extra.json`: hand-made fixes (chips, short labels, GPS lines).
- `merge.py`: builds `career/evo_i18n_es.py` from them. `GUIDE.md`: tone, length rules and the glossary.

Add a language: copy the batches, translate them, make `evo_i18n_xx.py` the same way and add the code to
`LANGS` in `evo_i18n.py`. Spanish was checked by machine only: native speakers, please fix lines in `out/` and send
a pull request.
