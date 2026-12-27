"""Optional workstation settings. Environment variables take precedence."""
import json
import os
from pathlib import Path

CONFIG = Path(__file__).with_name('recorder.local.json')
LOCAL = json.loads(CONFIG.read_text(encoding='utf-8-sig')) if CONFIG.exists() else {}


def option(name):
    return os.environ.get(name, LOCAL.get(name))


def ui(english, russian):
    return russian if option('RECORDER_UI') == 'ru' else english
