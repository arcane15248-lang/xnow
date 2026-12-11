#!/usr/bin/env python3
"""Echo bot for ArcaneChat and Delta Chat.

Both apps speak the same chatmail (Delta Chat) protocol over the JSON-RPC
server (deltachat-rpc-server), so a single bot works for both.

The bot reads every incoming text message and replies with the same text.
Designed to run from GitHub Actions: it exits cleanly when a deadline is
reached (default 3h50m, below GitHub's 6h job limit) so the workflow can
re-trigger itself and keep running 24/7.

Environment variables
---------------------
DELTACHAT_EMAIL / DC_EMAIL       Chatmail address of the bot (e.g. name@nine.testrun.org).
DELTACHAT_PASSWORD / DC_PASSWORD Password of the bot (required only on first configure).
ACCOUNTS_DIR                     Where the account profile is stored (default ./.dc-accounts).
ECHOBOT_DEADLINE_SECONDS         How long to run before exiting (default 13800 = 3h50m).
DISPLAY_NAME                     Optional display name for the bot account.
SELF_STATUS                      Optional status/description shown in the UI.
"""

import logging
import os
import signal
import sys
import time
from queue import Empty

from deltachat_rpc_client import AttrDict, DeltaChat, EventType, Rpc, SpecialContactId

DEFAULT_DEADLINE_SECONDS = 3 * 60 * 60 + 50 * 60  # 3h50m, under GitHub's 6h cap

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("echobot")

_stop = False


def _handle_signal(sig, _frame):
    log.info("Received signal %s, shutting down", sig)
    global _stop
    _stop = True


def set_config_safe(account, key, value):
    """Best-effort config set; log instead of crashing on unsupported keys."""
    try:
        account.set_config(key, value)
        log.info("Set config %s=%s", key, value)
    except Exception as ex:
        log.warning("Could not set config %s (%s): %s", key, value, ex)


def main():
    email = os.environ.get("DELTACHAT_EMAIL") or os.environ.get("DC_EMAIL")
    password = os.environ.get("DELTACHAT_PASSWORD") or os.environ.get("DC_PASSWORD")
    accounts_dir = os.environ.get("ACCOUNTS_DIR", ".dc-accounts")
    deadline_seconds = int(os.environ.get("ECHOBOT_DEADLINE_SECONDS", DEFAULT_DEADLINE_SECONDS))
    display_name = os.environ.get("DISPLAY_NAME")
    self_status = os.environ.get("SELF_STATUS")

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    with Rpc(accounts_dir=accounts_dir) as rpc:
        deltachat = DeltaChat(rpc)
        core_version = deltachat.get_system_info().deltachat_core_version
        log.info("Running deltachat core %s", core_version)

        accounts = deltachat.get_all_accounts()
        if accounts:
            account = accounts[0]
            log.info("Reusing existing account (id=%d)", account.id)
        else:
            account = deltachat.add_account()
            log.info("Created new account (id=%d)", account.id)

        # Make the account behave like a bot.
        account.set_config("bot", "1")
        if display_name:
            set_config_safe(account, "selfname", display_name)
        if self_status:
            set_config_safe(account, "selfstatus", self_status)

        if not account.is_configured():
            if not email or not password:
                log.error(
                    "Account is not configured and no credentials were provided. "
                    "Set the DELTACHAT_EMAIL and DELTACHAT_PASSWORD environment variables "
                    "(in GitHub: the DELTACHAT_EMAIL and DELTACHAT_PASSWORD secrets)."
                )
                return 1
            log.info("Configuring account transport: %s", email)
            account.add_or_update_transport({"addr": email, "password": password})
            log.info("Account configured")
        else:
            log.info("Account already configured")

        try:
            addr = account.list_transports()[0]["addr"]
            log.info("Bot address: %s", addr)
        except Exception as ex:
            log.info("Bot address: %s", email or "(unknown)")
        # Start the delivery I/O and let the core sync the inbox.
        account.start_io()

        # Print the invite QR code / securejoin link. Users can scan it in
        # their Delta Chat or ArcaneChat app to get in contact with the bot.
        try:
            qr = account.get_qr_code()
            log.info("Invite link (share this with users to add the bot): %s", qr)
        except Exception as ex:
            log.warning("Could not generate invite QR code: %s", ex)

        log.info("Echo bot is live (deadline in %d seconds)", deadline_seconds)
        start = time.monotonic()
        queue = account._rpc.get_queue(account.id)

        while not _stop:
            remaining = deadline_seconds - (time.monotonic() - start)
            if remaining <= 0:
                break
            # Wait at most a few seconds for the next event, so the deadline is
            # honoured even when the account is quiet (wait_for_event would
            # block indefinitely otherwise).
            try:
                raw = queue.get(timeout=min(remaining, 5.0))
            except Empty:
                continue
            event = AttrDict(raw)

            if event.kind == EventType.INFO:
                log.info("%s", event["msg"])
            elif event.kind == EventType.WARNING:
                log.warning("%s", event["msg"])
            elif event.kind == EventType.ERROR:
                log.error("%s", event["msg"])
            elif event.kind == EventType.INCOMING_MSG:
                try:
                    message = account.get_message_by_id(event.msg_id)
                    snapshot = message.get_snapshot()
                    if (
                        snapshot.from_id != SpecialContactId.SELF
                        and not snapshot.is_bot
                        and not snapshot.is_info
                        and snapshot.text
                    ):
                        log.info("Echoing message from id=%d (%d chars): %s", snapshot.from_id, len(snapshot.text), snapshot.text[:160])
                        snapshot.chat.send_text(snapshot.text)
                    snapshot.message.mark_seen()
                except Exception as ex:
                    log.exception("Failed processing incoming message: %s", ex)

        log.info("Deadline reached or shutdown requested; exiting")
        return 0


if __name__ == "__main__":
    sys.exit(main())
