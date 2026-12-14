import os
import asyncio
from collections.abc import Sequence

from telegram import Bot, InputPollOption, PollOption
from telegram.error import BadRequest
from config import load_config
from poll_state import (
    PollType, cycle_id, delete_poll_info, load_poll_info, load_state, mode_allowed, save_poll_info,
)


def get_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(
            f"Variabile d'ambiente '{name}' mancante o vuota. "
            f"Controlla i GitHub Secrets (BOT_TOKEN, CHAT_ID) e il MODE passato dal workflow."
        )
    return value.strip()

BOT_TOKEN = get_env("BOT_TOKEN")
CHAT_ID = int(get_env("CHAT_ID"))
MODE = get_env("MODE")

CONFIG = load_config()
OPTIONS: list[str] = CONFIG["OPTIONS"]
EXCLUDED_OPTION = CONFIG["EXCLUDED_OPTION"]
MIN_TIEBREAK_VOTES = CONFIG["MIN_TIEBREAK_VOTES"]
FIRST_POLL_QUESTION = CONFIG["FIRST_POLL_QUESTION"]
TIEBREAK_QUESTION = CONFIG["TIEBREAK_QUESTION"]
GROUP_NAME = CONFIG["GROUP_NAME"]

async def create_poll(
    bot: Bot,
    options: Sequence[str],
    question: str,
    multiple_answers: bool,
    poll_type: PollType,
) -> None:
    message = await bot.send_poll(
        chat_id=CHAT_ID,
        question=question,
        options=[InputPollOption(text=o) for o in options],
        is_anonymous=True,
        allows_multiple_answers=multiple_answers,
    )
    save_poll_info(message.message_id, poll_type)
    print(f"Sondaggio creato: poll_type={poll_type} message_id={message.message_id}")

async def send_winner_message(bot: Bot, winner: str) -> None:
    await bot.send_message(
        chat_id=CHAT_ID,
        text=f"{GROUP_NAME} del {winner} palesatevi con la vostra id reaction e proponete eventuali film nei commenti",
    )
    print(f"Messaggio vincitore inviato: {winner}")


async def close_poll(bot: Bot) -> list[PollOption]:
    data = load_poll_info()
    if data is None:
        print("ERRORE: poll_info.json non trovato")
        return []

    print(f"Chiudo sondaggio message_id={data['message_id']}")
    poll = await bot.stop_poll(chat_id=CHAT_ID, message_id=data["message_id"])

    valid = [
        opt for opt in poll.options
        if opt.text != EXCLUDED_OPTION and opt.voter_count > 0
    ]
    print(f"Opzioni valide: {[(o.text, o.voter_count) for o in valid]}")

    if not valid:
        print("Nessun voto valido")
        return []

    max_votes = max(o.voter_count for o in valid)
    tied_opts = [o for o in valid if o.voter_count == max_votes]
    print(f"In parità ({max_votes} voti): {[o.text for o in tied_opts]}")
    return tied_opts


async def close_first_poll(bot: Bot) -> None:
    tied = await close_poll(bot)
    if len(tied) == 1:
        await send_winner_message(bot, tied[0].text)
        delete_poll_info()
    elif len(tied) > 1:
        if tied[0].voter_count >= MIN_TIEBREAK_VOTES:
            print(f"Ex aequo: {[o.text for o in tied]} → avvio secondo sondaggio")
            await create_poll(
                bot, [o.text for o in tied], TIEBREAK_QUESTION,
                multiple_answers=False, poll_type="tiebreak",
            )
        else:
            print(f"Ex aequo con partecipazione insufficiente ({tied[0].voter_count} voti) — nessuna azione")
            delete_poll_info()
    else:
        print("Nessun voto — nessuna azione")
        delete_poll_info()


async def close_tiebreak_poll(bot: Bot) -> None:
    data = load_poll_info()
    if data is None or data.get("poll_type") != "tiebreak":
        print("Nessun tiebreak attivo — skip")
        return
    tied = await close_poll(bot)
    if tied:
        await send_winner_message(bot, tied[0].text)
    delete_poll_info()


async def main() -> None:
    state = load_state()
    poll = state['poll']
    if MODE == 'start' and poll is not None:
        print(f"Sondaggio registrato (message_id={poll['message_id']}, tipo={poll['poll_type']}): "
              "start saltato per evitare duplicati. Lo stato potrebbe essere residuo; "
              "usa force_start per chiudere o riconciliare il sondaggio precedente.")
        return
    if not mode_allowed(MODE, poll):
        print(f"Modalità {MODE} saltata: nessun sondaggio del tipo richiesto.")
        return
    if (MODE == 'start' and os.getenv('GITHUB_EVENT_NAME') == 'schedule'
            and state['last_start_cycle'] == cycle_id()):
        print('Avvio automatico saltato: sondaggio già inviato in questo ciclo settimanale.')
        return
    bot = Bot(BOT_TOKEN)
    if MODE == 'force_start' and poll is not None:
        try:
            await bot.stop_poll(chat_id=CHAT_ID, message_id=poll['message_id'])
            print(f"Sondaggio precedente chiuso: message_id={poll['message_id']}")
        except BadRequest as exc:
            # Telegram may report a poll that was already closed externally.
            if 'poll has already been closed' not in str(exc).lower():
                raise
            print(f"Stato residuo: sondaggio {poll['message_id']} già chiuso su Telegram.")
        delete_poll_info()
    if MODE in ('start', 'force_start'):
        await create_poll(bot, OPTIONS, FIRST_POLL_QUESTION,
                          multiple_answers=True, poll_type='first')
    elif MODE == 'close_first':
        await close_first_poll(bot)
    elif MODE == 'close_tiebreak':
        await close_tiebreak_poll(bot)
