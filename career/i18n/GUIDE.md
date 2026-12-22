# Spanish translation guide: ChilledDVS EVO app + career (21/12/2026)

The app sits next to Assetto Corsa EVO (racing game, Nürburgring/Eifel free roam): career money, cars, crews,
jobs (taxi, delivery, tow), police, speed cameras, fuel, drift and drag timing, challenges. Players are gamers,
many young. Texts are read in 3 seconds while driving: keep them SHORT and plain.

## Rules
- Spain Spanish, informal "tú". Natural gamer tone, never stiff or legal.
- Length: aim for at most 1.3x the English length. Buttons and labels as short as possible.
- Keep placeholders `{0}`, `{1}`, ... exactly as written. You may reorder them, and you may drop a placeholder that
  only adds an English plural "s" (e.g. `requirement{2}`): write the Spanish so it works for 1 and many
  ("requisito(s)" is fine, better: rephrase so no plural is needed).
- Keep the case: ALL CAPS stays ALL CAPS, a Capital first letter stays capital, lower case stays lower case.
- Keep leading/trailing spaces and the trailing punctuation (":" "." "…" "!").
- Keep the separators " · " and "→" and symbols (€, %, km/h, XP, F7, ×).
- Never translate: place, road and route names (Adenau, Nordschleife, Breidscheid, "Adenau-Meuspath Bergauf",
  B 257, L 10, Döttinger Höhe…), car names, "ChilledDVS", "ChilledDvs", "EVO", "EVO Career", "EVO Roleplay",
  "Steam", "Discord", "PayPal", "chilleddvs.com" and any web address, key names (F7, Ctrl, Enter, Esc), file names.
- Rank names stay English (Weekend Driver, Local, Club Racer, Eifel Hero, Ring Legend…). Badge and scene titles ARE
  translated, always the same way (Apex Hunter = Cazavértices, Wanderer = Trotamundos, Green Light = Luz verde).
- "del Eifel", "en el Eifel". Never "usted", never "vosotros" for one driver.
- Say who does it with a verb ("El servidor decide"), not a noun pile ("la decisión del servidor").
- Numbers and dates are done by the code (see below): write {0}, not a formatted number. In fixed texts: 1.250 €, 2,5 km,
  15/01/2027. Lap times keep the point (4:07.500).
- Not for players (a code id, a log line for developers, a key name, a font name, a lone symbol, a name)? Return it
  UNCHANGED.

## Glossary (use these, always)
| English | Español |
|---|---|
| crew | banda |
| crew tag | tag |
| crew match / versus | duelo de bandas |
| kick / remove a member | echar |
| roster | alineación |
| check in / checked in | hacer check-in / check-in hecho |
| cruise | paseo |
| Founder / Officer / Member / Trial (crew ranks) | Fundador / Oficial / Miembro / Prueba |
| meet | quedada |
| drift session | sesión de drift |
| drift / tandem | drift / tándem |
| drag (race) | drag / carrera de drag |
| time attack | contrarreloj |
| route | ruta |
| race | carrera |
| club race | carrera de club |
| career (the mode) | EVO Career, never a bare "carrera" (that is a race) |
| the career does something | el servidor (paga, decide, pausa…) |
| career board | clasificación general |
| challenge | reto |
| duel | duelo |
| stake | apuesta |
| bet | apuesta |
| back a driver / backs | apostar por un piloto / apuestas por pilotos |
| pot | bote |
| enter (a race) / entry fee | participar, apuntarse / inscripción |
| picks | propuestas |
| prize | premio |
| sponsor / sponsor deal | patrocinador / contrato de patrocinio |
| job | trabajo |
| passenger | pasajero |
| delivery | reparto |
| tow truck | grúa |
| fine | multa |
| speed camera | radar |
| average-speed check | radar de tramo |
| police / cop | policía |
| wanted stars | estrellas (de búsqueda) |
| bust / busted | detenido |
| impound / impounded | depósito / al depósito |
| fuel / refuel | gasolina / repostar |
| fuel station | gasolinera |
| wallet | cartera |
| money paused | dinero en pausa |
| garage | garaje |
| dealer | concesionario |
| rent / rented | alquilar / alquilado |
| plate | matrícula |
| rank / XP / level | rango / XP / nivel |
| laurels | laureles |
| leaderboard / boards | clasificación |
| season | temporada |
| record / best | récord / mejor |
| personal best | marca personal, mejor marca |
| beat a time / beat a driver | baja de 4:07.0 / bate a X |
| run (drift) / runs (routes) | pasada de drift / recorridos |
| DNF | abandono |
| settings | Ajustes |
| Back / Cancel / OK / Close | Atrás / Cancelar / OK / Cerrar |
| sign in (with Steam) | iniciar sesión (con Steam) |
| free roam | free roam |
| roleplay | roleplay |
| realism rules | normas de realismo |
| realism bonus | bonus de realismo |
| standard pay | pago normal |
| licence / suspended | carné / retirado |
| driving course | curso de conducción |
| Race control | Dirección de carrera |
| lobby | lobby |
| Hub / Together (menu) | Inicio / Juntos |
| Street / Sports / Super (class) | Calle / Deportivo / Súper |
| public card | ficha |
| the server log | el registro del servidor |
| overlay / HUD | overlay / HUD |
| lap | vuelta |
| driver | piloto |
| app | app |

## A new text in the app
1. Your module: put its words next to it and hand them over once at import time.
   ```python
   ES = {"Fuel saved": "Gasolina ahorrada", "{0} L left": "Quedan {0} L"}
   getattr(evo_i18n, "add", lambda t: 0)(ES)
   ```
   Exact texts and {0} templates may be mixed, or given as {"exact": {...}, "templates": {...}}. add() never raises, works
   before the language is chosen and never changes a text that is already there. In your test:
   `self.assertEqual(evo_i18n.problems(ES), [])` tells which entries would be left out and why.
2. The big app files: add the text to i18n/extra.json and run `python i18n/merge.py` (writes evo_i18n_es.py; never edit
   that file by hand).

How a text is looked up: the whole text, then a template, then cut at " · ", " → ", ": ", at the end of a sentence and at
", ". So a line made of pieces needs the pieces, not every combination. Do not glue half sentences in the code
("Sell for " + x + " now"): write one f-string, it becomes one template. A template with almost no words ("{0} in {1}")
does not help: when a part stays English the text stays English, because half and half reads worse.

## Output
Write ONE JSON object to the output path: `{"<english exactly as given>": "<español>", ...}` with an entry for
EVERY item of your batch (unchanged text for the non-player ones). UTF-8, real characters (á é í ó ú ñ ¿ ¡), valid
JSON. Then check it loads with `python -I -c "import json;json.load(open(r'<path>',encoding='utf-8'))"`.
The "where" field (file:line) names a file of this folder: read the code around it when the meaning is unclear.

## Web pages (added 21/12)
Same rules and glossary. The pieces are text nodes of an HTML page in page order: a sentence can be cut into
pieces where the page has a link or bold text, e.g. "Download the app from " + "the guide" + " and run it.".
Translate each piece so the pieces read right when joined in the same order (keep the leading/trailing words
that connect them). Read the page around a piece when needed.
Keep command names, menu paths shown in the app, numbers, € amounts and times. App menu names in Spanish:
F7 > Ajustes (Settings), Garaje (Garage), Conducir (Drive), Banda (Crew), Historia (Story), Más (More).
Output: a JSON object {piece: translation} with every piece.

The sources are i18n/web/out_me.json, out_map.json and out_guide.json (out_guide0-3.json are its four parts: change both).
{0} templates work here too, as do questions (window.confirm), title=, placeholder= and the page title. "" means: this piece
is not needed in Spanish. An element with data-no-es is left alone. Put the words into the pages after every change:

    python i18n/web/inject.py evo-me.html i18n/web/out_me.json --app
    python i18n/web/inject.py evo-map.html i18n/web/out_map.json
    python i18n/web/inject.py evo-guide.html i18n/web/out_guide.json

--app adds what the career server writes (history lines, answers, goals) from the app dictionary, so run merge.py first and
inject evo-me.html again after it. Then: `python run_test.py test_i18n_es test_i18n_web`.

## Numbers and dates (evo_i18n.num() and num() in inject.py: change both)
€1,250 -> 1.250 €, €250–500 -> 250–500 €, 2.5 km -> 2,5 km, 2026-12-20 -> 20/12/2026, 12-20 21:00 -> 20/12 21:00,
Sun 21 Dec -> dom 21 dic. File names and lap times stay as they are.
