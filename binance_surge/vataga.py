"""Open a coin's order book in Vataga.terminal (local HTTP API, see Vataga integration doc v1.2).

Request: POST http://localhost:{port}/api/open/{partner_id}/{exchange}/{type}/{symbol}
  exchange = binance, type = F (futures) or S (spot), symbol = BTCUSDT.
Vataga.terminal must be running with Settings > General > "Application integration" turned on,
and the window to control must be linked to "Screener" (right-click window title > Link to window).

Vataga.terminal for macOS runs on the same Mac, so the app talks to it directly on localhost.
"""

from __future__ import annotations

import json
from urllib.parse import quote

import requests

from .settings import APP_NAME, Settings, data_dir, load_settings

EXCHANGE = "binance"

# Density exchange id -> (exchange name in the Vataga URL, market type). The names other than "binance" are the lower-case
# names of the exchanges in Vataga.terminal's list and are NOT confirmed by the integration doc: if Vataga rejects one,
# the error text shows the URL that was used.
VATAGA_MARKETS = {
    f"{key}_{kind.lower()}": (key, kind)
    for key in ("binance", "bybit", "okx", "gate", "bitget", "kucoin", "aster", "hyperliquid", "bingx", "kraken")
    for kind in ("F", "S")
}
# Other spellings tried when Vataga answers 404 to the name above (the first one that works is remembered in
# vataga_exchanges.json next to the settings; the file can also be edited by hand: {"bingx": "NameInVataga"}).
ALTERNATIVE_NAMES = {
    "binance": ["Binance"],
    "bybit": ["Bybit", "BYBIT"],
    "okx": ["OKX", "okex"],
    "gate": ["Gate", "gateio", "gate.io", "gate-io", "gate_io"],
    "bitget": ["Bitget", "BITGET"],
    "kucoin": ["KuCoin", "Kucoin", "KUCOIN"],
    "aster": ["Aster", "ASTER"],
    "hyperliquid": ["Hyperliquid", "HyperLiquid", "hyper", "hl"],
    "bingx": ["BingX", "BINGX", "bing", "bing-x", "bing_x", "bingx-swap", "bingxfutures"],
    "kraken": ["Kraken", "KRAKEN"],
    "upbit": ["Upbit", "UPBIT"],
    "coinbase": ["Coinbase", "COINBASE", "cb"],
    "binancealpha": ["alpha", "BinanceAlpha", "binance-alpha", "binance_alpha", "binance-alpha-spot"],
}


# How the exchanges are written in Vataga.terminal's ticker list ("BingX F", "Kucoin S", "Mexc F", ...).
DISPLAY_NAMES = {
    "binance": "Binance", "bybit": "Bybit", "okx": "OKX", "gate": "Gate", "bitget": "Bitget", "kucoin": "Kucoin",
    "aster": "Aster", "hyperliquid": "Hyperliquid", "bingx": "BingX", "kraken": "Kraken", "upbit": "Upbit",
    "coinbase": "Coinbase", "binancealpha": "Binance Alpha",
}


def names_path():
    return data_dir() / "vataga_exchanges.json"


def load_known_names() -> dict:
    try:
        data = json.loads(names_path().read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember_name(key: str, name: str) -> None:
    known = load_known_names()
    if known.get(key) == name:
        return
    known[key] = name
    try:
        names_path().parent.mkdir(parents=True, exist_ok=True)
        names_path().write_text(json.dumps(known, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def name_candidates(key: str, kind: str = "F") -> list[str]:
    """Names to try for an exchange: the one that worked before, the default, the way Vataga's list writes it, then
    other spellings, and finally the display name with the market mark ("BingX F")."""
    shown = DISPLAY_NAMES.get(key, key.capitalize())
    marked = [f"{shown} {kind}", f"{shown}{kind}", f"{shown}_{kind}", f"{shown}-{kind}"]
    out: list[str] = []
    for name in [load_known_names().get(key), key, shown, key.upper(), key.capitalize(),
                 *ALTERNATIVE_NAMES.get(key, []), *marked]:
        if name and name not in out:
            out.append(name)
    return out


VATAGA_MARKETS.update({
    "upbit_s": ("upbit", "S"),
    "coinbase_s": ("coinbase", "S"),
    "alpha_s": ("binancealpha", "S"),
})


def build_api_url(settings: Settings, symbol: str, exchange: str = EXCHANGE, market_type: str | None = None) -> str:
    return (
        f"http://localhost:{settings.vataga_port}/api/open/"
        f"{quote(settings.vataga_partner_id, safe='')}/{quote(exchange, safe='')}/"
        f"{(market_type or settings.vataga_type).upper()}/{quote(symbol, safe='-_')}"
    )


def _unreachable(settings: Settings, exc: Exception) -> tuple[bool, str]:
    return False, (
        f"Vataga.terminal недоступен по адресу localhost:{settings.vataga_port}. "
        f"Запустите терминал и включите Настройки > Общие > Интеграция с приложениями. ({exc.__class__.__name__})"
    )


def open_symbol(symbol: str, settings: Settings | None = None, exchange_id: str | None = None,
                native_symbol: str | None = None) -> tuple[bool, str]:
    """Ask Vataga.terminal to open `symbol`. Returns (ok, message).
    With `exchange_id` (a density exchange) the order book of THAT exchange is opened; Vataga support: the ticker must be
    passed exactly as that exchange returns it, so `native_symbol` (BTC-USDT, BTC_USDT, KRW-BTC ...) replaces the Binance one. Vataga answers 404 to an exchange
    name it does not know, so other spellings of the name are tried and the one that works is remembered."""
    settings = settings or load_settings()
    if exchange_id is None:
        url = build_api_url(settings, symbol)
        try:
            response = requests.post(url, timeout=3)
        except requests.RequestException as exc:
            return _unreachable(settings, exc)
        if response.status_code != 200:
            return False, f"Vataga.terminal ответил HTTP {response.status_code}: {response.text[:200]}\nЗапрос: {url}"
        return True, response.text
    market = VATAGA_MARKETS.get(exchange_id)
    if market is None:
        return False, "В Vataga.terminal нет этой биржи, открыть её стакан нельзя."
    key, kind = market
    symbol = native_symbol or symbol
    tried: list[str] = []
    last = ""
    for name in name_candidates(key, kind):
        url = build_api_url(settings, symbol, name, kind)
        try:
            response = requests.post(url, timeout=3)
        except requests.RequestException as exc:
            return _unreachable(settings, exc)
        if response.status_code == 200:
            remember_name(key, name)
            return True, response.text
        tried.append(name)
        last = f"HTTP {response.status_code}: {response.text[:120]}"
        if response.status_code != 404:       # not "unknown exchange": another name will not help
            return False, f"Vataga.terminal ответил {last}\nЗапрос: {url}"
    return False, (
        f"Vataga.terminal не нашёл {symbol} на бирже «{key}» ({kind}). Пробовал имена: {', '.join(tried)} — везде 404.\n"
        f"Если биржа в терминале называется иначе, впишите имя в файл {names_path()} "
        f'(например {{"{key}": "ИмяВVataga"}}) или сообщите его разработчику. Последний запрос: {url}'
    )
