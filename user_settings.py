from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field, asdict

from config import PAIRS, SPREAD_THRESHOLDS, ALERT_COOLDOWN

logger = logging.getLogger(__name__)

USERS_FILE = "users.json"


@dataclass
class UserSettings:
    chat_id: str
    thresholds: dict[str, float] = field(default_factory=lambda: dict(SPREAD_THRESHOLDS))
    cooldowns: dict[str, int] = field(default_factory=lambda: {p: ALERT_COOLDOWN for p in PAIRS})
    muted: dict[str, bool] = field(default_factory=lambda: {p: False for p in PAIRS})
    # Per-user alert state tracking
    last_alert_time: dict[str, float] = field(default_factory=lambda: {p: 0.0 for p in PAIRS})
    active_entry: dict[str, str] = field(default_factory=dict)


def _migrate_keys(old_dict: dict, default_factory) -> dict:
    """Migrate old 'WTI'/'BRENT' keys to new 'BN:WTI'/'BB:WTI' format."""
    defaults = default_factory()
    result = dict(defaults)
    for key, value in old_dict.items():
        if ":" not in key:
            # Old format: apply value to all CEX prefixes for this commodity
            for pair_key in defaults:
                if pair_key.endswith(f":{key}"):
                    result[pair_key] = value
        else:
            result[key] = value
    return result


class UserManager:
    def __init__(self):
        self.users: dict[str, UserSettings] = {}
        self._load()

    def _load(self):
        if not os.path.exists(USERS_FILE):
            return
        try:
            with open(USERS_FILE) as f:
                data = json.load(f)
            migrated = False
            for chat_id, settings in data.items():
                raw_thresholds = settings.get("thresholds", {})
                raw_cooldowns = settings.get("cooldowns", {})
                raw_muted = settings.get("muted", {})

                # Check if migration is needed (old keys without ':')
                needs_migration = any(":" not in k for k in raw_thresholds)

                if needs_migration:
                    migrated = True
                    thresholds = _migrate_keys(raw_thresholds, lambda: dict(SPREAD_THRESHOLDS))
                    cooldowns = _migrate_keys(raw_cooldowns, lambda: {p: ALERT_COOLDOWN for p in PAIRS})
                    muted = _migrate_keys(raw_muted, lambda: {p: False for p in PAIRS})
                else:
                    thresholds = raw_thresholds
                    cooldowns = raw_cooldowns
                    muted = raw_muted

                self.users[chat_id] = UserSettings(
                    chat_id=chat_id,
                    thresholds=thresholds,
                    cooldowns=cooldowns,
                    muted=muted,
                )
            logger.info("Loaded %d users from %s", len(self.users), USERS_FILE)
            if migrated:
                self._save()
                logger.info("Migrated user settings to new composite key format")
        except Exception as e:
            logger.error("Failed to load users: %s", e)

    def _save(self):
        try:
            data = {}
            for chat_id, user in self.users.items():
                data[chat_id] = {
                    "thresholds": user.thresholds,
                    "cooldowns": user.cooldowns,
                    "muted": user.muted,
                }
            with open(USERS_FILE, "w") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.error("Failed to save users: %s", e)

    def register(self, chat_id: str) -> bool:
        """Register a user. Returns True if new, False if already exists."""
        if chat_id in self.users:
            return False
        self.users[chat_id] = UserSettings(chat_id=chat_id)
        self._save()
        logger.info("New user registered: %s", chat_id)
        return True

    def get(self, chat_id: str) -> UserSettings | None:
        return self.users.get(chat_id)

    def get_all(self) -> list[UserSettings]:
        return list(self.users.values())

    def set_threshold(self, chat_id: str, pair: str, value: float):
        user = self.users.get(chat_id)
        if user:
            user.thresholds[pair] = value
            self._save()

    def set_cooldown(self, chat_id: str, pair: str, seconds: int):
        user = self.users.get(chat_id)
        if user:
            user.cooldowns[pair] = seconds
            self._save()

    def set_mute(self, chat_id: str, pair: str, muted: bool):
        user = self.users.get(chat_id)
        if user:
            user.muted[pair] = muted
            self._save()
