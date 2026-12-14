# 🇮🇹 Weekly Poll Bot 

## Configurazione dall’app

I parametri del sondaggio sono ora in `bot_config.json`: `OPTIONS`,
`EXCLUDED_OPTION`, `MIN_TIEBREAK_VOTES`, `FIRST_POLL_QUESTION`, `TIEBREAK_QUESTION`
e `GROUP_NAME`. `bot.py` li carica tramite `config.py` a ogni esecuzione, con
validazione prima di contattare Telegram. Il file viene risolto rispetto alla
cartella dello script, indipendentemente dalla directory di esecuzione.

L’app nella cartella sorella `friends-reunion-app` permette di caricare e salvare
questo file tramite GitHub. Pubblica insieme codice, configurazione e workflow
sul branch predefinito (normalmente `main`). Nell’app usa un token
fine-grained con accesso al repository e permesso **Contents: Read and write**.
`BOT_TOKEN` e `CHAT_ID` rimangono nei Secrets. La guida può usare temporaneamente
il token Telegram per cercare il proprio gruppo, senza salvarlo sul dispositivo.

I salvataggi sono commit GitHub. Hanno effetto dalla successiva esecuzione del bot,
anche sulla chiusura di sondaggi già attivi; non modificano il testo dei sondaggi
già pubblicati. Gli orari rimangono gestiti dal workflow.

Test della configurazione (senza token e senza chiamate Telegram):
`python -m unittest test_config.py`.

## Stato separato e fork

Ogni utente crea il proprio bot e la propria copia del repository. Nel fork
lasciare selezionato **Copy the main branch only**. I workflow vengono eseguiti
nell’account del proprietario della copia: non consumano la quota dell’autore
originale. Non è previsto un bot condiviso.

`main` contiene soltanto codice e configurazione. Il workflow legge e aggiorna
automaticamente `state.json` su un branch indipendente chiamato `bot-state`.
Il branch viene creato al primo avvio e non contiene copie del codice o workflow.
Non ci sono più commit dello stato sul branch del codice.

Lo stato contiene versione, identificativo numerico del repository GitHub,
impronta della destinazione (ID bot e gruppo) e sondaggio attivo, oppure `null`
quando non c’è un sondaggio. Non contiene il token né il CHAT_ID in chiaro.
L’impronta è un controllo di appartenenza, non una cifratura.
Uno stato appartenente a un altro repository, bot o gruppo viene ignorato;
un file corrotto interrompe l’esecuzione per evitare invii duplicati.
Un aggiornamento remoto concorrente fa fallire il push: non viene mai forzato.

Localmente viene usato `.runtime/poll_info.json`, escluso da Git insieme a tutta
la directory `.runtime`. Un vecchio `poll_info.json` nella radice non viene letto.
I controlli contro gli invii duplicati valgono anche avviando direttamente `bot.py`.
Le operazioni Telegram e Git non sono una transazione: un arresto dopo l’invio
ma prima del salvataggio remoto può comunque richiedere un ripristino manuale.

Se il repository è pubblico, anche `bot-state` è pubblico. La rimozione del file
da `main` non cancella le copie presenti nei vecchi commit; non viene riscritta
la cronologia Git.

### Aggiornare un bot con un sondaggio già attivo

Non avviare `start` prima della migrazione se vuoi conservare il sondaggio attuale.
Prima di aggiornare, annota `message_id` e `poll_type` del vecchio `poll_info.json`.
Dopo aver pubblicato i nuovi file e workflow:

1. Apri **Actions → Import existing poll state (one time) → Run workflow**.
2. Inserisci l’ID del messaggio e il tipo del sondaggio del **tuo** gruppo.
3. Verifica che l’esecuzione riesca e che `bot-state/state.json` contenga lo stato.
4. Riprendi normalmente con `close_first` o `close_tiebreak`.

La migrazione non contatta Telegram e non può verificare se il sondaggio è ancora
aperto. Rifiuta di sostituire un altro sondaggio già attivo. Non è necessaria per
un fork nuovo. Per l’installazione locale attuale è conservata una copia ignorata
in `.runtime/legacy_poll_info.json`; questo backup non viene distribuito.

I test completi, senza Telegram o GitHub remoto, usano repository Git temporanei:
`python -m unittest test_config.py test_poll_state.py`.

A Telegram bot that automatically runs a weekly poll to decide which day the group wants to meet up. Powered by GitHub Actions — no server required.

## How it works

Every **Sunday** the bot sends a multiple-choice poll to the group:

> *"Che giorno preferite?"*
> Non posso / Lunedì sera / Martedì sera / … / Domenica sera

**Monday morning** the bot closes the poll and:
- If there is a **single winner** → sends the message *"Ciccini del X palesatevi…"*
- If there is a **tie** → sends a second single-choice poll with only the tied options

**Monday afternoon** (only if there was a tie) the bot closes the tiebreak poll and announces the winner.

```
Sunday 11:07–11:52 (Europe/Rome)
│
└── Poll 1 opens  (multiple choice, ~22h)
        │
        ▼
Monday 09:07–09:52 (Europe/Rome)
│
└── Poll 1 closes
        ├── single winner  →  winner message ✅
        └── tie            →  Poll 2 opens (single choice, ~8h)
                                    │
                                    ▼
                            Monday 17:07–17:52 (Europe/Rome)
                            │
                            └── Poll 2 closes  →  winner message ✅
```

## Setup

### 1. Create a Telegram bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow the instructions
3. Copy the **bot token**

### 2. Get the chat ID

1. Add the bot to your group
2. Send a message in the group
3. Open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in your browser
4. Find the `"id"` field inside `"chat"` — that is your chat ID (it will be a negative number for groups)

### 3. Add GitHub Secrets

Go to your repo → **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Description |
|--------|-------------|
| `BOT_TOKEN` | The token you got from BotFather |
| `CHAT_ID` | The Telegram group chat ID (negative number) |

### 4. Enable write permissions for Actions

Go to **Settings → Actions → General → Workflow permissions** and select **Read and write permissions**.

This lets the workflow create and update the isolated `bot-state` branch.

### 5. Deploy

Push the code to your repo. The workflow will trigger automatically every Sunday.

You can also run it manually from **Actions → Telegram weekly poll → Run workflow**.

## Avvio manuale

Da **Actions → Telegram weekly poll → Run workflow** scegli:

| Modalità | Effetto |
|----------|---------|
| `start` | Invia subito il primo sondaggio, a qualsiasi ora, se non ne è registrato uno. Se uno stato esiste, salta l'invio per evitare duplicati. |
| `force_start` | Chiude prima il sondaggio registrato e ne invia uno nuovo. Se Telegram conferma che era già chiuso, riconcilia lo stato residuo. |
| `close_first` | Chiude il primo sondaggio e annuncia il vincitore o avvia lo spareggio. |
| `close_tiebreak` | Chiude lo spareggio e annuncia il vincitore, se ci sono voti validi. |

Telegram non espone al bot una lettura generica dello stato di un sondaggio tramite
message ID. Uno stato registrato può quindi riferirsi anche a un sondaggio chiuso
esternamente: `start` non può distinguerlo da uno aperto. Usa `force_start`
solo quando vuoi sostituire il sondaggio precedente. Se Telegram non conferma la
chiusura (per esempio messaggio non trovato o permessi mancanti), l'operazione
fallisce e conserva lo stato: verifica il messaggio e i permessi prima di riprovare.
Non elimina automaticamente stati corrotti o messaggi non verificabili.

Il ciclo settimanale inizia la domenica alle 00:00 nel fuso Europe/Rome. Dopo un
primo sondaggio avviato manualmente o automaticamente, gli ulteriori tentativi
**automatici** di avvio nello stesso ciclo sono saltati anche se il sondaggio è
stato chiuso; la settimana successiva segue normalmente il cron del workflow.
Un avvio manuale dopo la chiusura resta esplicito e consentito. Gli stati salvati
prima di questa versione non contengono il ciclo: la protezione del ciclo inizia
con il prossimo primo sondaggio inviato da questa versione. Le chiusure automatiche
continuano a seguire gli orari previsti, anche dopo un avvio manuale.

I test completi non inviano sondaggi: `python -m unittest discover -v` (con le
dipendenze di `requirements.txt` installate).

## Files

| File | Description |
|------|-------------|
| `bot.py` | Main bot logic |
| `.github/workflows/telegram-poll.yml` | Scheduled and manual workflow |
| `poll_state.py` | Validates runtime state and repository/destination identity |
| `state_store.py` | Restores and saves state on the isolated branch |
| `state.json` (on `bot-state` only) | Active poll state between runs |
| `.github/workflows/import-legacy-state.yml` | Optional explicit migration of an existing poll |
| `requirements.txt` | Python dependencies |

## Requirements

`requirements.txt`:
```
python-telegram-bot
```
