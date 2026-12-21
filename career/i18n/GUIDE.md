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
- Not for players (a code id, a log line for developers, a key name, a font name, a lone symbol, a name)? Return it
  UNCHANGED.

## Glossary (use these, always)
| English | Español |
|---|---|
| crew | banda |
| Founder / Officer / Member / Trial (crew ranks) | Fundador / Oficial / Miembro / Prueba |
| meet | quedada |
| drift session | sesión de drift |
| drift / tandem | drift / tándem |
| drag (race) | drag / carrera de drag |
| time attack | contrarreloj |
| route | ruta |
| race | carrera |
| club race | carrera de club |
| career (the mode) | carrera (modo) — "EVO Career" stays |
| challenge | reto |
| duel | duelo |
| stake | apuesta |
| bet | apuesta |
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
| settings | Ajustes |
| Back / Cancel / OK / Close | Atrás / Cancelar / OK / Cerrar |
| sign in (with Steam) | iniciar sesión (con Steam) |
| free roam | free roam |
| roleplay | roleplay |
| realism rules | normas de realismo |
| the server log | el registro del servidor |
| overlay / HUD | overlay / HUD |
| lap | vuelta |
| driver | piloto |
| app | app |

## Output
Write ONE JSON object to the output path: `{"<english exactly as given>": "<español>", ...}` with an entry for
EVERY item of your batch (unchanged text for the non-player ones). UTF-8, real characters (á é í ó ú ñ ¿ ¡), valid
JSON. Then check it loads with `python -I -c "import json;json.load(open(r'<path>',encoding='utf-8'))"`.
The "where" field (file:line) points into career/
(or the website folder  for evo_actions.py): read the code around it when the meaning is
unclear. Read only; never edit those files.

## Web pages (added 21/12)
Same rules and glossary. The pieces are text nodes of an HTML page in page order: a sentence can be cut into
pieces where the page has a link or bold text, e.g. "Download the app from " + "the guide" + " and run it.".
Translate each piece so the pieces read right when joined in the same order (keep the leading/trailing words
that connect them). Read the page around a piece when needed: the website folder <page>.
Keep command names, menu paths shown in the app, numbers, € amounts and times. App menu names in Spanish:
F7 > Ajustes (Settings), Garaje (Garage), Conducir (Drive), Banda (Crew), Historia (Story), Más (More).
Output: a JSON object {piece: translation} with every piece.
