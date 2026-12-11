#!/usr/bin/env python3
"""Real-time echo test (run from GitHub Actions).

1. Starts the echobot (bounded run) with the same profile/cache as the 24/7 chain.
2. For each test account, sends a unique marker message to the bot and waits
   for the bot's echo in that same chat.

Environment (set by the workflow from GitHub secrets):
  DELTACHAT_EMAIL / DELTACHAT_PASSWORD  bot account credentials
  TEST_1_EMAIL / TEST_1_PASSWORD         test account 1 credentials
  TEST_2_EMAIL / TEST_2_PASSWORD         test account 2 credentials (optional)
  TEST_3_EMAIL / TEST_3_PASSWORD         test account 3 credentials (optional)
  TEST_COUNT                             how many test accounts to use (1-3)
  ECHOBOT_DEADLINE_SECONDS               how long the bot runs (bounded)
  ACCOUNTS_DIR                           bot profile directory (default .dc-accounts)

Exits 0 only if every test account receives its echo in time.
"""

import logging
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from queue import Empty

from deltachat_rpc_client import AttrDict, DeltaChat, EventType, Rpc

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("test_echo")

REPO_ROOT = Path(__file__).resolve().parent.parent
BOT_EMAIL = os.environ.get("DELTACHAT_EMAIL")
BOT_PASSWORD = os.environ.get("DELTACHAT_PASSWORD")
BOT_DIR = os.environ.get("ACCOUNTS_DIR", ".dc-accounts")
DEADLINE = int(os.environ.get("ECHOBOT_DEADLINE_SECONDS", "1500"))
TEST_COUNT = int(os.environ.get("TEST_COUNT", "3"))
WAIT_FOR_LIVE_SECONDS = 180
ECHO_TIMEOUT = 120

TEST_DIRS = Path("test-accounts")


def start_bot():
    log_path = Path("test-bot.log")
    log_file = open(log_path, "w", encoding="utf-8")
    bot_env = {k: v for k, v in os.environ.items() if not k.startswith("TEST_")}
    bot_env["ACCOUNTS_DIR"] = BOT_DIR
    bot_env["ECHOBOT_DEADLINE_SECONDS"] = str(DEADLINE)
    proc = subprocess.Popen(
        [sys.executable, "echobot.py"],
        cwd=REPO_ROOT,
        env=bot_env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    log.info("Echobot started (pid=%d), logs at %s", proc.pid, log_path.resolve())
    return proc, log_path, log_file


def wait_for_live(log_path, timeout):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            if "Echo bot is live" in Path(log_path).read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def wait_for_echo(account, chat, marker, timeout):
    queue = account._rpc.get_queue(account.id)
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            raw = queue.get(timeout=3)
        except Empty:
            continue
        event = AttrDict(raw)
        if event.kind != EventType.INCOMING_MSG:
            continue
        try:
            snapshot = account.get_message_by_id(event.msg_id).get_snapshot()
        except Exception:
            continue
        if snapshot.chat_id != chat.id:
            continue
        if snapshot.text != marker:
            continue
        sender = snapshot.get("sender")
        addr = ""
        try:
            addr = sender.get_snapshot().address
        except Exception:
            pass
        if addr == BOT_EMAIL:
            return snapshot
    return None


def check_test_account(idx):
    email = os.environ.get(f"TEST_{idx}_EMAIL")
    password = os.environ.get(f"TEST_{idx}_PASSWORD")
    if not email or not password:
        log.warning("TEST_%d_EMAIL/PASSWORD not set — skipping", idx)
        return idx, None

    test_dir = TEST_DIRS / str(idx)
    test_dir.mkdir(parents=True, exist_ok=True)
    with Rpc(accounts_dir=str(test_dir)) as rpc:
        dc = DeltaChat(rpc)
        accounts = dc.get_all_accounts()
        account = accounts[0] if accounts else dc.add_account()
        if not account.is_configured():
            log.info("Configuring test account %d (%s)", idx, email)
            account.add_or_update_transport({"addr": email, "password": password})
        account.start_io()

        contact = account.create_contact(BOT_EMAIL)
        chat = contact.create_chat()
        marker = "ECHO-TEST-" + secrets.token_urlsafe(6)
        log.info("Test account %d: sending marker %s to %s", idx, marker, BOT_EMAIL)
        chat.send_text(marker)

        echo = wait_for_echo(account, chat, marker, ECHO_TIMEOUT)
        if echo is not None:
            log.info("Test account %d: ECHO OK (from %s)", idx, echo.sender.get_snapshot().address)
            return idx, True
        log.error("Test account %d: NO ECHO received within %ds", idx, ECHO_TIMEOUT)
        return idx, False


def main():
    if not BOT_EMAIL:
        log.error("DELTACHAT_EMAIL is not set (missing bot credentials)")
        return 1
    if not BOT_PASSWORD:
        log.error("DELTACHAT_PASSWORD is not set (missing bot credentials)")
        return 1

    proc, log_path, log_file = start_bot()
    exit_code = 0
    try:
        live = wait_for_live(log_path, WAIT_FOR_LIVE_SECONDS)
        if not live:
            log.error("Echobot did not come live within %ds — aborting", WAIT_FOR_LIVE_SECONDS)
            return 1
        log.info("Echobot is live")

        results = {}
        for idx in range(1, TEST_COUNT + 1):
            idx, status = check_test_account(idx)
            if status is None:
                log.warning("Test account %d skipped or missing credentials", idx)
                continue
            results[idx] = status

        for idx, status in results.items():
            log.info("RESULT test %-2d: %s", idx, "PASS" if status else "FAIL")
        if any(not status for status in results.values()):
            exit_code = 1
        if not results:
            log.error("No test accounts were configured (check TEST_* secrets)")
            exit_code = 1
        return exit_code
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
        log_file.close()
        log.info("Echobot stopped")


if __name__ == "__main__":
    sys.exit(main())
