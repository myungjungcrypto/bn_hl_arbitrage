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
            for chat_id, settings in data.items():
                self.users[chat_id] = UserSettings(
                    chat_id=chat_id,
                    thresholds=settings.get("thresholds", dict(SPREAD_THRESHOLDS)),
                    cooldowns=settings.get("cooldowns", {p: ALERT_COOLDOWN for p in PAIRS}),
                    muted=settings.get("muted", {p: False for p in PAIRS}),
                )
            logger.info("Loaded %d users from %s", len(self.users), USERS_FILE)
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
