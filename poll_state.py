"""Runtime state bound to its repository and Telegram destination."""
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Literal, TypedDict

POLL_FILE = Path(__file__).with_name('.runtime') / 'poll_info.json'
PollType = Literal['first', 'tiebreak']


class PollInfo(TypedDict):
    message_id: int
    poll_type: PollType


def identity() -> dict:
    # Never store the token or raw chat ID. Rotating a token for the same bot is safe.
    bot_id = os.environ['BOT_TOKEN'].split(':', 1)[0]
    if not bot_id.isdigit() or ':' not in os.environ['BOT_TOKEN']:
        raise ValueError('BOT_TOKEN mancante o non valido.')
    chat_id = str(int(os.environ['CHAT_ID']))
    return {
        'repository_id': os.environ.get('GITHUB_REPOSITORY_ID', 'local'),
        'target': hashlib.sha256(f'{bot_id}:{chat_id}'.encode()).hexdigest(),
    }


def validate_poll(value: object) -> PollInfo | None:
    if value is None:
        return None
    if (not isinstance(value, dict) or type(value.get('message_id')) is not int
            or value['message_id'] <= 0 or value.get('poll_type') not in ('first', 'tiebreak')):
        raise ValueError('Stato sondaggio non valido: ripristinare una copia corretta prima di continuare.')
    return {'message_id': value['message_id'], 'poll_type': value['poll_type']}


def cycle_id(now: datetime | None = None) -> str:
    """The weekly cycle starts on Sunday in the workflow timezone."""
    now = now or datetime.now(ZoneInfo('Europe/Rome'))
    day = now.astimezone(ZoneInfo('Europe/Rome')).date()
    return (day - timedelta(days=(day.weekday() + 1) % 7)).isoformat()


def envelope(poll: PollInfo | None, last_start_cycle: str | None = None) -> dict:
    if last_start_cycle is not None:
        try:
            datetime.strptime(last_start_cycle, '%Y-%m-%d')
        except (ValueError, TypeError):
            raise ValueError('Ciclo settimanale non valido.')
    return {'version': 1, **identity(), 'poll': validate_poll(poll),
            'last_start_cycle': last_start_cycle}


def read_state(data: object) -> dict:
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('Formato stato sconosciuto: esecuzione interrotta per evitare duplicati.')
    if not isinstance(data.get('repository_id'), str) or not isinstance(data.get('target'), str):
        raise ValueError('Identità dello stato mancante.')
    if any(data.get(key) != value for key, value in identity().items()):
        print('Stato di un altro repository, bot o gruppo ignorato.')
        return envelope(None)
    if 'poll' not in data:
        raise ValueError('Stato incompleto: campo poll mancante.')
    return envelope(validate_poll(data['poll']), data.get('last_start_cycle'))


def read_envelope(data: object) -> PollInfo | None:
    return read_state(data)['poll']


def write_envelope(data: dict) -> None:
    POLL_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = POLL_FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    temporary.replace(POLL_FILE)


def load_state() -> dict:
    if not POLL_FILE.exists():
        return envelope(None)
    return read_state(json.loads(POLL_FILE.read_text(encoding='utf-8')))


def load_poll_info() -> PollInfo | None:
    return load_state()['poll']


def save_poll_info(message_id: int, poll_type: PollType) -> None:
    state = load_state()
    state['poll'] = validate_poll({'message_id': message_id, 'poll_type': poll_type})
    if poll_type == 'first':
        state['last_start_cycle'] = cycle_id()
    write_envelope(state)


def delete_poll_info() -> None:
    # Persist an explicit empty state, so an old active poll cannot be restored.
    state = load_state()
    state['poll'] = None
    write_envelope(state)


def mode_allowed(mode: str, poll: PollInfo | None) -> bool:
    if mode not in ('start', 'force_start', 'close_first', 'close_tiebreak'):
        raise ValueError('Modalità non riconosciuta')
    if mode == 'force_start':
        return True
    if mode == 'start':
        return poll is None
    return poll is not None and poll['poll_type'] == ('first' if mode == 'close_first' else 'tiebreak')

