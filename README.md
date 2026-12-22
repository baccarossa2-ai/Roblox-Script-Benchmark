# Script Roblox per misurare le AI

Un file Python per gioco e uno universale. Lo script muove personaggio e camera a circa 60 cicli al
secondo usando solo schermo, tastiera e mouse; l'AI decide la strategia tramite MCP o comandi JSON.

- **Da usare:** [`dist/script-roblox.zip`](dist/script-roblox.zip), istruzioni in [`LEGGIMI.txt`](LEGGIMI.txt).
- **Sorgenti:** motore in `rbxkit/`, un profilo per gioco in `rbxkit/games/`.
- **Ricostruire lo zip:** `python build.py`
- **Test:** `python -m pytest -q` (serve `pytest`; girano in un simulatore, senza Roblox)

Il combattimento automatico contro altre persone funziona solo se il proprietario del PC imposta
`"server_privato": true` in `config.json`, cioè in partite private concordate.
