import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tempfile import TemporaryDirectory

import nonebot

try:
    nonebot.get_driver()
except ValueError:
    nonebot.init(driver="~fastapi")
if not (nonebot.get_plugin("nonebot_plugin_disaster_warning") or nonebot.load_plugin("nonebot_plugin_disaster_warning")):
    raise RuntimeError("NoneBot failed to load the disaster warning plugin")

from nonebot_plugin_disaster_warning.nb2.host import Settings, StarTools
from nonebot_plugin_disaster_warning.nb2.session import decode_session, session_key


class HostTests(unittest.TestCase):
    def test_session_roundtrip(self):
        for private in (False, True):
            for channel in (False, True):
                target = SimpleNamespace(private=private, channel=channel, parent_id="a:b", id="id/100@%")
                encoded = session_key("OneBot V12", "a@bot", target)
                adapter, bot_id, data = decode_session(encoded)
                self.assertEqual((adapter, bot_id), ("OneBot V12", "a@bot"))
                self.assertEqual(data, dict(private=private, channel=channel, id=target.id,
                                            parent_id=target.parent_id if channel else ""))

    def test_defaults_and_persistence(self):
        with TemporaryDirectory() as directory, patch.object(StarTools, "get_data_dir", return_value=Path(directory)):
            settings = Settings.load()
            self.assertEqual(settings["target_sessions"], [])
            self.assertIsInstance(settings["data_sources"], dict)
            settings["target_sessions"].append("OneBot%20V11@bot:GroupMessage:100")
            settings.save_config()
            self.assertEqual(Settings.load()["target_sessions"], settings["target_sessions"])
