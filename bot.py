import os
import json
import asyncio
from collections.abc import Sequence
from typing import Literal, TypedDict

from telegram import Bot, InputPollOption, PollOption

PollType = Literal["first", "tiebreak"]


class PollInfo(TypedDict):
    message_id: int
    poll_type: PollType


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

OPTIONS: list[str] = [
    "Non posso",
    "Lunedì sera",
    "Martedì sera",
    "Mercoledì sera",
    "Giovedì sera",
    "Venerdì sera",
    "Sabato pomeriggio",
    "Sabato sera",
    "Domenica pomeriggio",
    "Domenica sera",
]

EXCLUDED_OPTION = "Non posso"
POLL_FILE = "poll_info.json"
MIN_TIEBREAK_VOTES = 3
FIRST_POLL_QUESTION = "Che giorno preferite?"
TIEBREAK_QUESTION = "Ex aequo: quale giorno scegliamo?"
GROUP_NAME = "Ciccini"

def load_poll_info() -> PollInfo | None:
    if not os.path.exists(POLL_FILE):
        return None

    with open(POLL_FILE) as file:
        return json.load(file)

def save_poll_info(message_id: int, poll_type: PollType) -> None:
    with open(POLL_FILE, "w") as file:
        json.dump({"message_id": message_id, "poll_type": poll_type}, file)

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


def delete_poll_info() -> None:
    if os.path.exists(POLL_FILE):
        os.remove(POLL_FILE)
        print("Removed poll info file")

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
    bot = Bot(BOT_TOKEN)

    if MODE == "start":
        await create_poll(
            bot, OPTIONS, FIRST_POLL_QUESTION,
            multiple_answers=True, poll_type="first",
        )
    elif MODE == "close_first":
        await close_first_poll(bot)
    elif MODE == "close_tiebreak":
        await close_tiebreak_poll(bot)
    else:
        raise RuntimeError(f"MODE '{MODE}' non riconosciuto (atteso: start / close_first / close_tiebreak)")


if __name__ == "__main__":
    asyncio.run(main())
