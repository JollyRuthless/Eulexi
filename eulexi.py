"""Eulexi - hold a key, talk, and your words land on the clipboard ready for game chat."""
import threading
import queue
import time
import re
import os
import json
import shutil
import site
import difflib
import ctypes
import traceback
import winsound
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox
import numpy as np
import sounddevice as sd
import keyboard
import pyperclip
import customtkinter as ctk
import sys

# When built into Eulexi.exe, keep data next to the .exe and send messages to a log file,
# because a windowed .exe has nowhere to print and some downloads crash without it.
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).parent
if FROZEN:
    _log = open(APP_DIR / "eulexi_log.txt", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log


# ---- let Windows find the NVIDIA libraries installed by pip ----
def add_nvidia_dll_paths():
    bases = []
    if getattr(sys, "_MEIPASS", None):  # inside Eulexi.exe the libraries are bundled here
        bases.append(sys._MEIPASS)
    try:
        bases += site.getsitepackages() + [site.getusersitepackages()]
    except Exception:
        pass
    for base in bases:
        for sub in ("cublas", "cudnn"):
            folder = Path(base) / "nvidia" / sub / "bin"
            if folder.exists():
                try:
                    os.add_dll_directory(str(folder))
                except (OSError, AttributeError):
                    pass
                os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")


add_nvidia_dll_paths()

import ctranslate2
from faster_whisper import WhisperModel

# ---- settings you might change ----
HOTKEY = "f9"          # hold to talk, release to transcribe. Settings can change it.
CYCLE_HOTKEY = "f10"   # press to switch to the next channel
CHAT_LIMIT = 255       # game's chat limit, counting the channel prefix
SAMPLE_RATE = 16000
MAX_PROMPT_WORDS = 150 # Whisper only reads roughly this much of the word list
MAX_CARDS = 150        # how many history lines to show
MAX_RECORD_SECONDS = 30  # stop listening after this long, in case the key release got lost
DICTATE_RECORD_SECONDS = 120  # the same, but for dictating with None selected
MACRO_WORD = "macro"   # say this first, then a macro name, to run a macro
EMOTE_WORD = "emote"   # say this first, then one word, to send it as a slash command: "emote dance" sends /dance
# Other things Whisper writes when you say the emote word. These are only the starting list:
# each game's own list is edited in the app, under Settings, Edit emotes.
EMOTE_MISHEARD = [
    "remote",
    "a moat",
    "e-mote",
    "he mote",
    "emoat",
]
CHAT_WORD = "chat"     # say this first, then a channel, to switch channel ("slash" still works too)
CHAT_MISHEARD = ["chad"]  # other spellings Whisper writes when you say the chat word

DEVICE_CHOICES = ["Auto", "GPU", "CPU"]
MODEL_CHOICES = ["tiny.en", "base.en", "small.en", "large-v3-turbo"]

# ---- look ----
FONT = "Segoe UI"
BG = "#161b26"          # window
PANEL = "#1f2636"       # text box and side panel
PANEL_HI = "#2a3346"    # cards and quiet buttons
HOVER = "#36415a"
TEXT = "#e8ecf3"
MUTED = "#8b95a8"
TOO_LONG_FILL = "#3b2127"
STATE_COLORS = {
    "idle": "#3a4458",
    "loading": "#6b7a99",
    "listening": "#e5484d",
    "working": "#e9a23b",
    "ready": "#3fb96b",
    "error": "#e5484d",
}
# channel pills borrow the idea of MMO chat colours: each channel gets its own
NONE_COLOR = "#4a5468"
CHANNEL_COLORS = ["#2f9e44", "#3b6fd8", "#c2419a", "#b7791f", "#7c4dcc", "#d9622b"]

# each sound is a list of (pitch in Hz, length in milliseconds); pitch 0 = a pause
SOUND_TONES = {
    "start": [(880, 60)],
    "ready": [(660, 70), (990, 90)],
    "error": [(300, 180)],
    "too_long": [(300, 120), (0, 80), (300, 120)],
    "switch": [(990, 50), (0, 40), (990, 50)],     # two quick blips: channel switched by voice
}

# Icon files ship with the program. Inside Eulexi.exe they are unpacked to a different folder.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
APP_ICON = RESOURCE_DIR / "eulexi.ico"         # the full logo: window, taskbar and the .exe
TRAY_ICON = RESOURCE_DIR / "eulexi_tray.ico"   # just the microphone, which stays clear when tiny

HISTORY_DIR = APP_DIR / "chat_history"
GAMES_DIR = APP_DIR / "games"
SETTINGS_FILE = APP_DIR / "settings.json"
OLD_CHANNELS_FILE = APP_DIR / "channels.json"  # from an earlier version
HISTORY_DIR.mkdir(exist_ok=True)
GAMES_DIR.mkdir(exist_ok=True)

WOW_STARTER_WORDS = """# One word or name per line. Lines starting with # are ignored.
# Keep this to words you actually say. Friends' names and guild name matter most.
LFG
LFM
WTS
WTB
DPS
tank
healer
aggro
AoE
respec
pally
warlock
Orgrimmar
Stormwind
Ironforge
Undercity
Thunder Bluff
Darnassus
Auction House
"""

# The first emotes.txt the app wrote. A file that still matches it is replaced by the fuller one below.
OLD_EMOTES_STARTER = """# Emotes. Say "emote" and then the emote.
#
# A single word needs no line here: "emote dance" sends /dance.
# Add a line when you say it as more than one word, or the game spells it differently.
# Format:  what you say = what the game needs
golf clap = /golfclap

# Other things the speech engine writes when you say "emote". Add more, with commas between.
sounds like = """ + ", ".join(EMOTE_MISHEARD) + """
"""

EMOTES_STARTER = """# Emotes. Say "emote" and then the emote.
#
# Any single word works, even one that isn't in this list: "emote dance" sends /dance.
# A line with = is for an emote you say differently from how the game spells it.
# Format:  what you say = what the game needs

# Other things the speech engine writes when you say "emote". Add more, with commas between.
sounds like = """ + ", ".join(EMOTE_MISHEARD) + """
"""

# Added to the starter for a game called WoW. The single words are only there to browse.
# From warcraft.wiki.gg, List of emotes.
WOW_EMOTES_STARTER = """
# ---- Emotes you say as more than one word ----
attack target = /attacktarget
bad feeling = /badfeeling
be right back = /brb
cover ears = /coverears
cross arms = /crossarms
eye roll = /eyeroll
face palm = /facepalm
follow me = /followme
for the alliance = /forthealliance
for the horde = /forthehorde
golf clap = /golfclap
heal me = /healme
help me = /helpme
high five = /highfive
hold hand = /holdhand
hold it = /holdit
just kidding = /jk
lay down = /laydown
lie down = /liedown
mount special = /mountspecial
nose pick = /nosepick
open fire = /openfire
out of mana = /oom
roll eyes = /rolleyes
shake fist = /shakefist
thank you = /thank
you're welcome = /yw

# ---- Single-word emotes World of Warcraft knows ----
# You don't need these lines for them to work. They are here so you can see what there is.
# agree amaze angry apologize applaud applause arm
# attacktarget awe backpack bad badfeeling bark bashful
# beckon beg belch bite blame blank bleed blink blood blow
# blush boggle bonk boop boot bored bounce bow brandish
# bravo brb breath brow burp bye cackle calm cat catty
# challenge charge charm cheer chew chicken chuckle chug
# clap cold comfort commend confused congrats congratulate
# cough coverears cower crack cringe crossarms cry cuddle
# curious curtsey dance ding disagree disappointed doh doom
# doubt drink drool duck eat embarrass encourage enemy
# excited eye eyebrow eyeroll facepalm faint farewell fart
# fear feast fidget fist flap flee flex flirt flop followme
# food forthealliance forthehorde frown gasp gaze giggle
# glad glare gloat glower go going golfclap goodbye grats
# greet greetings grin groan grovel growl guffaw hail happy
# headache healme hello helpme hi hiccup highfive hiss
# holdhand holdit holler hug hungry hurry huzzah idea
# impatient impressed incoming insult introduce jealous jk
# kiss kneel knuckles laugh lavish lay laydown lean lick lie
# liedown listen lol look lost love luck mad magnificent map
# massage meow mercy moan mock moo moon mountspecial mourn
# mutter nervous no nod nosepick object objection offer oom
# oops openfire pack palm panic pat peer peon pest pet pick
# pinch pity pizza plead point poke ponder pounce pout
# praise pray promise proud pulse punch purr puzzled quack
# question raise rasp rawr rdy read ready rear regret
# retreat revenge roar rofl rolleyes rude ruffle sad salute
# scared scoff scold scowl scratch search sexy shake
# shakefist shifty shimmy shindig shiver shoo shrug shudder
# shush shy sigh signal silence silly sing sit slap sleep
# smack smell smile smirk snap snarl sneak sneeze snicker
# sniff snort snub sob soothe sorry spit spoon squeal stand
# stare stink strong strut surprised surrender suspicious
# sweat talk talkex talkq tap taunt tease thank thanks think
# thirsty threat threaten tickle tired train truce twiddle
# ty veto victory violin volunteer wait warn wave weep
# welcome whine whistle whoa wicked wickedly wince wink woot
# work wrath yawn yay yes yw
"""

CHANNEL_NAMES_STARTER = """# Words you say after "chat" or "slash", and the channel each one means.
# Format:  the word you say = what the game needs
# One word on the left. Lines starting with # are notes.
party = /p
guild = /g
raid = /ra
target = /tt
reply = /r
"""

FIXES_STARTER = """# Fixes for words Whisper gets wrong the same way every time.
# Format:  what it wrote = what you meant
# Example:
# or grim mar = Orgrimmar
"""

WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}

frames = []
recording = False
record_started = 0.0
record_lock = threading.Lock()
last_complaint = 0.0
stream = None            # the microphone; stays None if there isn't one
DEFAULT_MIC = "Windows default"
hotkey_hook = None       # switches the listen key off again when it changes
capturing_key = False    # True while Settings is waiting for you to press a new listen key
capture_hook = None
send_lock = threading.Lock()  # only one thing types into the game at a time
results = queue.Queue()

# speech engine state
model = None
model_lock = threading.Lock()
engine_ready = False
engine_loading = False
loaded_choice = (None, None)

# screen state
current_state = "loading"
state_token = 0
too_long = False
no_limit = True          # True when the text has no channel, so the chat limit doesn't apply
last_spoken = ""         # last thing you said, without prefix
last_message_shown = ""  # what the app last put in the box and on the clipboard
history_cards = []
TOP_HISTORY_ROW = 2000  # kept small: the window toolkit refuses large row numbers
next_history_row = TOP_HISTORY_ROW  # counts down, so each new card sits above the one before
empty_label = None
side_mode = "settings"


def gpu_count():
    try:
        return ctranslate2.get_cuda_device_count()
    except Exception:
        return 0


def safe_name(text, fallback):
    name = re.sub(r'[<>:"/\\|?*\n\r\t]', "", text)
    name = name.strip().rstrip(".")
    if not name or name.lower() in WINDOWS_RESERVED:
        name = fallback
    return name


# ---- saved settings ----
def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


saved = load_settings()
start_device = saved.get("device", "Auto")
if start_device not in DEVICE_CHOICES:
    start_device = "Auto"
start_model = saved.get("model", "large-v3-turbo" if gpu_count() > 0 else "base.en")
if start_model not in MODEL_CHOICES:
    start_model = "base.en"
SOUNDS = bool(saved.get("sounds", True))
AUTO_PASTE = bool(saved.get("auto_paste", False))
KEEP_HISTORY = bool(saved.get("keep_history", True))
start_mic = str(saved.get("mic", DEFAULT_MIC))
saved_key = str(saved.get("hotkey", HOTKEY)).strip().lower()
try:
    keyboard.key_to_scan_codes(saved_key)  # is it a key this keyboard has?
    if saved_key != CYCLE_HOTKEY:
        HOTKEY = saved_key
except Exception:
    pass


def save_settings():
    data = {
        "last_game": current_game,
        "device": device_menu.get(),
        "model": model_menu.get(),
        "sounds": SOUNDS,
        "auto_paste": AUTO_PASTE,
        "keep_history": KEEP_HISTORY,
        "hotkey": HOTKEY,
        "mic": mic_menu.get(),
    }
    SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ---- icons ----
def set_window_icon(window):
    """Put the Eulexi logo in a window's title bar."""
    try:
        if APP_ICON.exists():
            window.iconbitmap(str(APP_ICON))
            # the window toolkit sets its own icon a moment after a window opens, so set ours again after that
            window.after(300, lambda: window.winfo_exists() and window.iconbitmap(str(APP_ICON)))
    except Exception as error:
        print("Could not set the window icon:", error)


def start_tray_icon():
    """Show Eulexi in the tray by the clock. Returns the icon, or None if that isn't possible."""
    try:
        import pystray
        from PIL import Image
    except ImportError:
        print("No tray icon: pystray or Pillow is not installed.")
        return None
    try:
        picture = Image.open(TRAY_ICON if TRAY_ICON.exists() else APP_ICON)
        menu = pystray.Menu(
            pystray.MenuItem("Show Eulexi", lambda: results.put(("show", None)), default=True),
            pystray.MenuItem("Quit", lambda: results.put(("quit", None))),
        )
        icon = pystray.Icon("Eulexi", picture, "Eulexi", menu)
        icon.run_detached()
        return icon
    except Exception as error:
        print("Could not start the tray icon:", error)
        return None


# ---- sounds ----
def play_sound(name):
    if not SOUNDS:
        return

    def run():
        for pitch, length in SOUND_TONES[name]:
            if pitch == 0:
                time.sleep(length / 1000)
                continue
            try:
                winsound.Beep(pitch, length)
            except RuntimeError:
                pass

    threading.Thread(target=run, daemon=True).start()


# ---- games ----
def game_dir(game):
    return GAMES_DIR / game


def ensure_game(game, starter_words=""):
    folder = game_dir(game)
    folder.mkdir(exist_ok=True)
    words = folder / "words.txt"
    fixes = folder / "fixes.txt"
    channels_file = folder / "channels.json"
    if not words.exists():
        words.write_text(starter_words or "# One word or name per line.\n", encoding="utf-8")
    if not fixes.exists():
        fixes.write_text(FIXES_STARTER, encoding="utf-8")
    if not channels_file.exists():
        channels_file.write_text("[]", encoding="utf-8")
    emotes = folder / "emotes.txt"
    emotes_starter = EMOTES_STARTER + (WOW_EMOTES_STARTER if game.strip().lower() == "wow" else "")
    try:
        untouched = emotes.read_text(encoding="utf-8").strip() == OLD_EMOTES_STARTER.strip()
    except (OSError, ValueError):
        untouched = False
    if not emotes.exists() or untouched:
        emotes.write_text(emotes_starter, encoding="utf-8")
    names = folder / "channel_names.txt"
    if not names.exists():
        names.write_text(CHANNEL_NAMES_STARTER, encoding="utf-8")


def list_games():
    return sorted(p.name for p in GAMES_DIR.iterdir() if p.is_dir())


def load_words(game):
    try:
        lines = (game_dir(game) / "words.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    words = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words.extend(part.strip() for part in line.split(",") if part.strip())
    return words


def load_fixes(game):
    try:
        lines = (game_dir(game) / "fixes.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    fixes = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        wrong, right = line.split("=", 1)
        if wrong.strip():
            fixes.append((wrong.strip(), right.strip()))
    return fixes


def load_channel_names(game):
    """The game's spoken channel words, as {"party": "/p"}."""
    try:
        lines = (game_dir(game) / "channel_names.txt").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return {}
    names = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        said, prefix = line.split("=", 1)
        said = said.strip().lower()
        prefix = prefix.strip()
        if not said or not prefix:
            continue
        if not prefix.startswith("/"):
            prefix = "/" + prefix
        names[said] = prefix
    return names


def apply_fixes(text, fixes):
    for wrong, right in sorted(fixes, key=lambda pair: len(pair[0]), reverse=True):
        pattern = r"(?<!\w)" + re.escape(wrong) + r"(?!\w)"
        text = re.sub(pattern, lambda match, right=right: right, text, flags=re.IGNORECASE)
    return text


if not list_games():
    ensure_game("WoW", WOW_STARTER_WORDS)
    if OLD_CHANNELS_FILE.exists():
        shutil.move(str(OLD_CHANNELS_FILE), str(game_dir("WoW") / "channels.json"))

current_game = saved.get("last_game", "")
if current_game not in list_games():
    current_game = list_games()[0]
ensure_game(current_game)


# ---- channels ----
def load_channels(game):
    try:
        data = json.loads((game_dir(game) / "channels.json").read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [str(p).strip() for p in data if str(p).strip()]
    except (OSError, ValueError):
        return []


def save_channels():
    (game_dir(current_game) / "channels.json").write_text(json.dumps(channels, indent=2), encoding="utf-8")


channels = load_channels(current_game)
current_prefix = ""
selected_index = 0
channel_buttons = []


def build_message(text):
    if current_prefix:
        return f"{current_prefix} {text}"
    return text


def channel_name():
    return current_prefix or "no channel"


# Whisper writes numbers either way, and mishears some of them, so only right after "slash"
# these words count as numbers. "I want to go" elsewhere is untouched.
NUMBER_WORDS = {
    "one": "1", "won": "1",
    "two": "2", "to": "2", "too": "2",
    "three": "3",
    "four": "4", "for": "4", "fore": "4",
    "five": "5", "six": "6", "seven": "7",
    "eight": "8", "ate": "8",
    "nine": "9", "ten": "10",
}

SLASH_PATTERN = re.compile(
    r"^\s*(?:slash\b[\s,.:;!?-]*|/\s*)([A-Za-z0-9]+)[\s,.:;!?-]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def parse_slash_command(text):
    """Look at the very first word only.
    "slash two"              -> ("/2", "")             switch channel
    "Slash 2, anyone group?" -> ("/2", "anyone group?") one line on /2
    "I said slash before"    -> (None, text)           normal message
    """
    match = SLASH_PATTERN.match(text)
    if not match:
        return None, text
    word = match.group(1).lower()
    rest = match.group(2).strip()
    return resolve_channel(word), rest


# ---- "chat" as an easier word than "slash" ----
# "chat" is a word you also say in normal sentences, so it is stricter than "slash":
# it only counts when the very next word is a real channel. "Chat is quiet today" stays a message.
CHAT_PATTERN = re.compile(
    r"^\s*(?:" + "|".join(re.escape(w) for w in [CHAT_WORD] + CHAT_MISHEARD) + r")\b"
    r"[\s,.:;!?-]*([A-Za-z0-9]+)[\s,.:;!?-]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
CHAT_ALONE_PATTERN = re.compile(
    r"\W*(?:" + "|".join(re.escape(w) for w in [CHAT_WORD] + CHAT_MISHEARD) + r")\W*",
    re.IGNORECASE,
)

# A line that starts like a command but didn't work as one, like "Chat group" or "Macrogram".
# It is probably a command that was misheard, so it is never pasted into the game by itself.
FAILED_COMMAND_PATTERN = re.compile(
    r"^\W*(?:" + "|".join(re.escape(w) for w in [CHAT_WORD] + CHAT_MISHEARD) + r")s?\b|^\W*"
    + re.escape(MACRO_WORD),
    re.IGNORECASE,
)

# Sound-alikes that are also everyday words. "Chat to" on its own still means channel 2,
# but "chat to you later" is a sentence, so these don't count when more words follow.
LOOSE_NUMBER_WORDS = {"won", "to", "too", "for", "fore", "ate"}


def parse_chat_command(text):
    """Same idea as parse_slash_command, but only for real channels.
    "chat two"               -> ("/2", "")              switch channel
    "Chat party, on my way"  -> ("/party", "on my way") one line on /party
    "Chat G, on my way"      -> ("/g", "on my way")     one line on /g
    "Chat I think so"        -> (None, text)            normal message
    "chat to you later"      -> (None, text)            normal message
    "Chat is quiet today"    -> (None, text)            normal message
    """
    match = CHAT_PATTERN.match(text)
    if not match:
        return None, text
    word = match.group(1).lower()
    rest = match.group(2).strip()
    if rest:
        # More words follow, so be careful: no sound-alikes, and not "I", which starts sentences.
        if word in LOOSE_NUMBER_WORDS or word == "i":
            return None, text
    prefix = resolve_channel(word)
    if not is_channel_prefix(prefix):
        return None, text
    return prefix, rest


# Words that mean a real chat channel. These get a button and can be switched to.
# Anything else after "slash" (afk, dnd, roll, dance...) just runs once and never sticks.
# Based on WoW's usual chat commands.
CHANNEL_WORDS = {
    "g", "guild", "o", "officer",
    "p", "party", "raid", "ra", "rw",
    "i", "instance", "bg",
    "s", "say", "y", "yell",
    "r", "tt",
}

# Easier things to say that turn into the real command.
SLASH_ALIASES = {
    "target": "tt",   # "slash target" = tell target (plain /target would pick a target instead)
    "reply": "r",
}


# The current game's own channel words, like {"party": "/p"}. Edited in Settings and
# read again each time you speak, so a change counts straight away.
channel_names = {}


def resolve_channel(word):
    """Turn the word said after "chat" or "slash" into what the game needs."""
    if word in channel_names:
        return channel_names[word]
    channel = NUMBER_WORDS.get(word, word)
    channel = SLASH_ALIASES.get(channel, channel)
    return "/" + channel


def is_channel_prefix(prefix):
    name = prefix[1:]
    return prefix in channel_names.values() or name.isdigit() or name in CHANNEL_WORDS


# ---- macros ----
MACRO_PATTERN = re.compile(r"^\s*" + re.escape(MACRO_WORD) + r"\b[\s,.:;!?-]*(.*)$", re.IGNORECASE | re.DOTALL)


def normalize_name(text):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())


def load_macros(game):
    try:
        data = json.loads((game_dir(game) / "macros.json").read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [{"name": str(m["name"]).strip(), "text": str(m.get("text", ""))}
                for m in data if isinstance(m, dict) and str(m.get("name", "")).strip()]
    except (OSError, ValueError):
        return []


def save_macros(game, macros):
    (game_dir(game) / "macros.json").write_text(json.dumps(macros, indent=2), encoding="utf-8")


def match_macro(text, game):
    """None if the line doesn't start with the macro word.
    (True, macro) if a macro matched. (False, what_was_heard) if not."""
    match = MACRO_PATTERN.match(text)
    if not match:
        return None
    heard = normalize_name(match.group(1))
    if not heard:
        return (False, "")
    by_name = {normalize_name(m["name"]): m for m in load_macros(game)}
    if heard in by_name:
        return (True, by_name[heard])
    close = difflib.get_close_matches(heard, list(by_name), n=1, cutoff=0.75)
    if close:
        return (True, by_name[close[0]])
    return (False, heard)


def load_emotes(game):
    """The game's emote list from emotes.txt.
    Returns ({"golf clap": "/golfclap"}, ["remote", "a moat", ...])."""
    names = {}
    sounds_like = list(EMOTE_MISHEARD)
    try:
        lines = (game_dir(game) / "emotes.txt").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return names, sounds_like
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        said, means = line.split("=", 1)
        said = normalize_name(said)
        means = means.strip()
        if said == "sounds like":
            sounds_like = [word.strip() for word in means.split(",") if word.strip()]
            continue
        if not said or not means:
            continue
        if not means.startswith("/"):
            means = "/" + means
        names[said] = means
    return names, sounds_like


def parse_emote(text, game):
    """What to send, if the line is the emote word followed by an emote.
    "Emote dance."         -> "/dance"     any single word works
    "A moat, wave"         -> "/wave"      a near-miss from the "sounds like" line
    "Emote golf clap"      -> "/golfclap"  only because emotes.txt lists "golf clap"
    "emote is funny"       -> None         normal message: two words, and not a listed emote
    "that emote is funny"  -> None         normal message: emote isn't first
    "Emote"                -> None         normal message: nothing follows
    """
    names, sounds_like = load_emotes(game)
    words = normalize_name(text).split()
    for trigger in [EMOTE_WORD] + sounds_like:
        trigger_words = normalize_name(trigger).split()
        if not trigger_words or words[:len(trigger_words)] != trigger_words:
            continue
        rest = words[len(trigger_words):]
        if " ".join(rest) in names:
            return names[" ".join(rest)]
        if len(rest) == 1:
            return "/" + rest[0]
    return None


def channel_color(index):
    if index == 0:
        return NONE_COLOR
    return CHANNEL_COLORS[(index - 1) % len(CHANNEL_COLORS)]


# ---- history files ----
def make_file_path(text):
    name = safe_name(text[:10], "note")
    path = HISTORY_DIR / f"{name}.txt"
    number = 2
    while path.exists():
        path = HISTORY_DIR / f"{name} ({number}).txt"
        number += 1
    return path


def save_to_history(text):
    if not KEEP_HISTORY:
        return
    path = make_file_path(text)
    path.write_text(text, encoding="utf-8")
    add_history_card(text, path)


# ---- speech engine ----
def try_load(device, model_name):
    compute = "float16" if device == "cuda" else "int8"
    new_model = WhisperModel(model_name, device=device, compute_type=compute)
    # warm-up on one second of silence: some GPU problems only show up on first use
    segments, _ = new_model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en")
    list(segments)
    return new_model


def load_engine_worker(device_choice, model_name):
    global model, engine_ready, engine_loading, loaded_choice
    results.put(("engine_loading", f"Loading {model_name}. The first time, it downloads."))
    new_model = None
    note = ""
    desc = ""

    if device_choice in ("Auto", "GPU"):
        try:
            if gpu_count() == 0:
                raise RuntimeError("no NVIDIA card found")
            new_model = try_load("cuda", model_name)
            desc = f"Running on GPU with {model_name}"
        except Exception as error:
            print("GPU load failed:", error)
            note = "GPU failed, so "

    if new_model is None:
        try:
            new_model = try_load("cpu", model_name)
            desc = f"{note}running on CPU with {model_name}"
            desc = desc[0].upper() + desc[1:]
            if model_name == "large-v3-turbo":
                desc += ". Expect it to be slow."
        except Exception as error:
            print("CPU load failed:", error)
            engine_loading = False
            engine_ready = model is not None
            play_sound("error")
            results.put(("engine_done", (f"Could not load {model_name}. Pick another model in Settings.", False)))
            return

    with model_lock:
        model = new_model
    loaded_choice = (device_choice, model_name)
    engine_ready = True
    engine_loading = False
    play_sound("ready")
    results.put(("engine_done", (desc, True)))


def start_engine_load(device_choice, model_name):
    global engine_loading, engine_ready
    engine_loading = True
    engine_ready = False
    threading.Thread(target=load_engine_worker, args=(device_choice, model_name), daemon=True).start()


# ---- recording (runs on the keyboard thread, so it only talks to the window through the queue) ----
def audio_callback(indata, frame_count, time_info, status):
    if recording:
        frames.append(indata.copy())


def complain(text):
    """Beep and show an error, but not over and over: a held key repeats many times a second."""
    global last_complaint
    if time.time() - last_complaint < 2:
        return
    last_complaint = time.time()
    play_sound("error")
    results.put(("state", ("error", text)))


def input_devices():
    """The microphones Windows offers, as {name: number}.
    Windows lists every microphone several times, once for each way of talking to it,
    so this keeps only the list that the default microphone is on."""
    found = {}
    try:
        devices = sd.query_devices()
        default_in = sd.default.device[0]
        if default_in is not None and default_in >= 0:
            api = devices[default_in]["hostapi"]
        else:
            api = sd.default.hostapi
        for number, device in enumerate(devices):
            if device["max_input_channels"] > 0 and device["hostapi"] == api:
                found.setdefault(device["name"], number)
    except Exception as error:
        print("Could not list microphones:", error)
    return found


def open_mic(name):
    """Close the microphone in use and open the one called name. Returns True if it opened."""
    global stream, recording
    with record_lock:
        recording = False
    if stream is not None:
        try:
            stream.stop()
            stream.close()
        except Exception as error:
            print("Closing the microphone failed:", error)
        stream = None
    device = None  # None means whatever Windows has as its default
    if name != DEFAULT_MIC:
        device = input_devices().get(name)
        if device is None:
            print("Microphone not found:", name)
            return False
    try:
        new_stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                    device=device, callback=audio_callback)
        new_stream.start()
    except Exception as error:
        print("Microphone failed:", error)
        return False
    stream = new_stream
    return True


def on_listen_key(event):
    if event.event_type == keyboard.KEY_DOWN:
        start_recording()
    else:
        stop_recording()


def bind_hotkey(name):
    """Make name the hold-to-talk key. Raises ValueError if the keyboard has no such key."""
    global HOTKEY, hotkey_hook, recording
    keyboard.key_to_scan_codes(name)  # raises ValueError here, before anything has changed
    if hotkey_hook is not None:
        try:
            hotkey_hook()
        except Exception as error:
            print("Could not let go of the old listen key:", error)
        hotkey_hook = None
    with record_lock:
        recording = False
    hotkey_hook = keyboard.hook_key(name, on_listen_key)
    HOTKEY = name


def start_recording(event=None):
    global recording, frames, record_started
    if capturing_key:
        return
    with record_lock:
        if recording:
            return
        if stream is None:
            complain("No microphone found. Plug one in and restart Eulexi.")
            return
        if not engine_ready:
            complain("The speech model is still loading.")
            return
        frames = []
        record_started = time.time()
        recording = True
    play_sound("start")
    results.put(("state", ("listening", "Listening")))


def stop_recording(event=None):
    global recording
    with record_lock:
        if not recording:
            return
        recording = False
    if frames:
        audio = np.concatenate(frames).flatten()
    else:
        audio = np.zeros(0, dtype=np.float32)
    threading.Thread(target=transcribe, args=(audio, current_game), daemon=True).start()


def check_record_limit():
    """If the key release got lost, recording would never end. Stop it and throw the audio away."""
    global recording
    limit = MAX_RECORD_SECONDS if current_prefix else DICTATE_RECORD_SECONDS
    with record_lock:
        if not recording or time.time() - record_started < limit:
            return
        recording = False
    play_sound("error")
    set_state("error", f"Stopped listening after {limit} seconds. Hold {HOTKEY.upper()} and try again.")


def transcribe(audio, game):
    try:
        run_transcribe(audio, game)
    except Exception as error:
        print("Transcribe failed:", error)
        traceback.print_exc()
        play_sound("error")
        results.put(("state", ("error", "Couldn't turn that into text. Try again.")))


def run_transcribe(audio, game):
    if len(audio) < SAMPLE_RATE * 0.3:
        play_sound("error")
        results.put(("state", ("error", "Too short. Hold the key a little longer.")))
        return
    with model_lock:
        current_model = model
    if current_model is None:
        play_sound("error")
        results.put(("state", ("error", "No speech model loaded. Pick one in Settings.")))
        return
    results.put(("state", ("working", "Working")))
    macro_names = [m["name"] for m in load_macros(game)]
    words = (["slash", CHAT_WORD, MACRO_WORD, EMOTE_WORD] + list(load_channel_names(game)) + macro_names
             + list(load_emotes(game)[0])
             + load_words(game))[:MAX_PROMPT_WORDS]
    prompt = ("Glossary: " + ", ".join(words) + ".") if words else None
    segments, _ = current_model.transcribe(audio, language="en", beam_size=1, vad_filter=True,
                                           initial_prompt=prompt)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    text = apply_fixes(text, load_fixes(game))
    if current_prefix:
        text = text.rstrip(".").strip()  # chat lines read better without the full stop; dictation keeps it
    if not text:
        play_sound("error")
        results.put(("state", ("error", "Didn't catch that. Try again.")))
        return
    results.put(("text", text))


def copy_text(text):
    """Put text on the clipboard. Windows sometimes has it locked for a moment, so try a few times."""
    for attempt in range(5):
        try:
            pyperclip.copy(text)
            return
        except Exception:
            time.sleep(0.05)
    raise RuntimeError("The clipboard is busy. Try again.")


def eulexi_has_focus():
    """True if the window you're typing in right now is one of Eulexi's own."""
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value == os.getpid()
    except Exception:
        return False


def quiet_keyboard():
    """While a line is being pasted, swallow every key press except the ones the paste itself uses.
    If you're holding W to run, the keyboard keeps repeating W, and with the chat box open those
    repeats would be typed into your message as "wwww". Key releases are always let through, so the
    game still hears you let go and your character can't get stuck running.
    Returns a function that switches the keyboard back to normal."""
    allowed = set()
    for key in ("enter", "ctrl", "v"):
        try:
            allowed.update(keyboard.key_to_scan_codes(key))
        except Exception:
            return lambda: None  # can't tell our own keys apart, so don't block anything

    def let_through(event):
        return event.event_type != keyboard.KEY_DOWN or event.scan_code in allowed

    try:
        return keyboard.hook(let_through, suppress=True)
    except Exception as error:
        print("Could not quiet the keyboard:", error)
        return lambda: None


def send_lines(lines):
    """Type each line into the game chat in turn: Enter, paste, Enter."""
    with send_lock:
        restore_keyboard = lambda: None
        try:
            if eulexi_has_focus():
                play_sound("error")
                results.put(("state", ("error", "Not sent: Eulexi's own window has focus. Click the game first.")))
                return
            restore_keyboard = quiet_keyboard()
            for line in lines:
                copy_text(line)
                time.sleep(0.1)
                keyboard.send("enter")
                time.sleep(0.15)
                keyboard.send("ctrl+v")
                time.sleep(0.1)
                keyboard.send("enter")
                time.sleep(0.3)
        except Exception as error:
            print("Sending failed:", error)
            play_sound("error")
            results.put(("state", ("error", f"Not sent: {error}")))
        finally:
            try:
                restore_keyboard()
            except Exception as error:
                print("Could not restore the keyboard:", error)


# ---- window behaviour ----
def border_for(state):
    if state in ("listening", "working", "loading"):
        return STATE_COLORS[state]
    if too_long:
        return STATE_COLORS["error"]
    return STATE_COLORS[state]


def set_state(state, text=None):
    global current_state, state_token
    current_state = state
    state_token += 1
    status_dot.configure(text_color=STATE_COLORS[state])
    if text is not None:
        status_label.configure(text=text)
    text_box.configure(border_color=border_for(state))
    if state in ("ready", "error"):
        token = state_token
        root.after(4000, lambda: fade_to_idle(token))


def fade_to_idle(token):
    global current_state
    if token != state_token:
        return  # something newer happened
    current_state = "idle"
    status_dot.configure(text_color=STATE_COLORS["idle"])
    text_box.configure(border_color=border_for("idle"))


def check_length(message=None):
    """Update the counter and colours. Returns True if the message fits."""
    global too_long
    if message is None:
        message = text_box.get("1.0", "end").strip()
    length = len(message)
    fits = no_limit or length <= CHAT_LIMIT
    too_long = not fits
    text_box.configure(fg_color=PANEL if fits else TOO_LONG_FILL)
    counter_text = f"{length} characters" if no_limit else f"{length} / {CHAT_LIMIT}"
    counter_label.configure(text=counter_text, text_color=MUTED if fits else "#ff7b7b")
    text_box.configure(border_color=border_for(current_state))
    return fits


def show_and_copy(message):
    global last_message_shown
    text_box.delete("1.0", "end")
    text_box.insert("1.0", message)
    copy_text(message)
    last_message_shown = message
    return check_length(message)


def deliver(text, from_history=False, prefix=None, remember=True, hold=False):
    """Put a line on the clipboard and report how it went.
    prefix=None uses the selected channel; a prefix like "/2" sends just this line there.
    remember=False is for one-off commands, so F10 won't try to re-send them.
    hold=True never pastes into the game: for lines that look like a command gone wrong."""
    global last_spoken, no_limit
    last_spoken = text if remember else ""
    use_prefix = current_prefix if prefix is None else prefix
    no_limit = not use_prefix  # no channel means dictation: any length, and you paste it yourself
    message = f"{use_prefix} {text}".strip() if use_prefix else text
    name = use_prefix or "no channel"
    if show_and_copy(message):
        play_sound("ready")
        if not use_prefix:
            set_state("ready", "Copied. Paste it anywhere with Ctrl+V.")
        elif hold and AUTO_PASTE and not from_history:
            set_state("error", "Looked like a command, but no channel or macro matched. Not sent. It's on the clipboard.")
        elif AUTO_PASTE and not from_history:
            set_state("ready", f"Sent to {name}")
            threading.Thread(target=send_lines, args=([message],), daemon=True).start()
        else:
            set_state("ready", f"Ready for {name}. In game: Enter, Ctrl+V, Enter")
    else:
        play_sound("too_long")
        set_state("error", f"Too long by {len(message) - CHAT_LIMIT}. Trim it, then copy.")


def run_macro(macro):
    global last_spoken, last_message_shown, no_limit
    no_limit = False
    lines = [line.strip() for line in macro["text"].splitlines() if line.strip()]
    if not lines:
        play_sound("error")
        set_state("error", f"Macro {macro['name']} is empty")
        return
    longest = max(lines, key=len)
    text_box.delete("1.0", "end")
    text_box.insert("1.0", "\n".join(lines))
    last_spoken = ""
    last_message_shown = text_box.get("1.0", "end").strip()
    if not check_length(longest):
        play_sound("too_long")
        set_state("error", f"Macro {macro['name']} has a line over {CHAT_LIMIT}. Not sent.")
        return
    play_sound("ready")
    set_state("ready", f"Running macro {macro['name']}")
    # macros always send themselves: the text is fixed, so there's nothing to check first
    threading.Thread(target=send_lines, args=(lines,), daemon=True).start()


def run_emote(line):
    """Send an emote like /dance to the game. Like a macro, it always sends itself."""
    global last_spoken, last_message_shown, no_limit
    no_limit = False
    text_box.delete("1.0", "end")
    text_box.insert("1.0", line)
    last_spoken = ""
    last_message_shown = line
    check_length(line)
    play_sound("ready")
    set_state("ready", f"Emote {line}")
    threading.Thread(target=send_lines, args=([line],), daemon=True).start()


def handle_spoken(value):
    global channel_names
    channel_names = load_channel_names(current_game)
    found = match_macro(value, current_game)
    if found is not None:
        ok, item = found
        if ok:
            run_macro(item)
        elif item:
            play_sound("error")
            set_state("error", f'No macro called "{item}"')
        else:
            play_sound("error")
            set_state("error", "Heard macro but no name. Try again.")
        return

    emote = parse_emote(value, current_game)
    if emote:
        run_emote(emote)
        return

    if re.fullmatch(r"\W*slash\W*", value, re.IGNORECASE):
        play_sound("error")
        set_state("error", "Heard slash but no channel. Try again.")
        return

    if CHAT_ALONE_PATTERN.fullmatch(value):
        play_sound("error")
        set_state("error", f"Heard {CHAT_WORD} but no channel. Try again.")
        return

    prefix, rest = parse_chat_command(value)
    if prefix is None:
        prefix, rest = parse_slash_command(value)
    if prefix is None:
        save_to_history(value)
        deliver(value, hold=bool(FAILED_COMMAND_PATTERN.match(value)))
    elif is_channel_prefix(prefix):
        if not rest:
            # "slash two" on its own: switch the selected channel and stay there
            select_channel(ensure_channel(prefix))
            play_sound("switch")
            set_state("ready", f"Switched to {prefix}")
        else:
            # "slash two, hello": just this line on /2, selected channel stays put
            ensure_channel(prefix)
            save_to_history(rest)
            deliver(rest, prefix=prefix)
    else:
        # a command like /afk or /roll: runs once, no button, not saved to history
        deliver(rest, prefix=prefix, remember=False)


def copy_edited():
    global last_message_shown
    edited = text_box.get("1.0", "end").strip()
    copy_text(edited)
    last_message_shown = edited
    if check_length(edited):
        set_state("ready", "Copied your edited text")
    else:
        play_sound("too_long")
        set_state("error", f"Copied, but still {len(edited) - CHAT_LIMIT} too long")


# ---- channels on screen ----
def rebuild_channel_buttons():
    global channel_buttons
    for widget in channel_bar.winfo_children():
        widget.destroy()
    channel_buttons = []
    for i, label in enumerate(["None"] + channels):
        color = channel_color(i)
        button = ctk.CTkButton(
            channel_bar, text=label, font=F_BODY, width=56, height=32, corner_radius=16,
            border_width=2, border_color=color, hover_color=color,
            command=lambda idx=i: select_channel(idx),
        )
        button.pack(side="left", padx=(0, 8))
        if i > 0:
            button.bind("<Button-3>", lambda event, idx=i: remove_channel(idx))
        channel_buttons.append(button)
    ctk.CTkButton(
        channel_bar, text="+", font=F_BODY, width=32, height=32, corner_radius=16,
        fg_color="transparent", border_width=2, border_color=PANEL_HI, hover_color=PANEL_HI,
        text_color=MUTED, command=add_channel,
    ).pack(side="left")
    update_channel_styles()


def update_channel_styles():
    for i, button in enumerate(channel_buttons):
        if i == selected_index:
            button.configure(fg_color=channel_color(i), text_color="#ffffff")
        else:
            button.configure(fg_color="transparent", text_color=MUTED)


def select_channel(index):
    global selected_index, current_prefix, no_limit
    selected_index = index
    current_prefix = "" if index == 0 else channels[index - 1]
    no_limit = index == 0
    update_channel_styles()
    check_length()


def cycle_channel():
    select_channel((selected_index + 1) % (len(channels) + 1))
    # if the box still holds the last line untouched, re-send it on the new channel
    box_text = text_box.get("1.0", "end").strip()
    if last_spoken and box_text == last_message_shown:
        deliver(last_spoken, from_history=True)
    else:
        check_length()
        set_state("idle", f"Channel: {channel_name()}")


def ask_text(title, prompt):
    dialog = ctk.CTkInputDialog(title=title, text=prompt)
    set_window_icon(dialog)
    try:
        dialog.attributes("-topmost", True)  # the main window stays on top, so this has to as well
    except Exception:
        pass
    return dialog.get_input()


def add_channel():
    prefix = ask_text("Add a channel", "Type the chat prefix, like /g or /1 or /w Name")
    if prefix is None:
        return
    prefix = prefix.strip()
    if not prefix:
        return
    select_channel(ensure_channel(prefix))


def ensure_channel(prefix):
    """Add the channel as a button if it's new. Returns its button number."""
    if prefix not in channels:
        channels.append(prefix)
        save_channels()
        rebuild_channel_buttons()
    return channels.index(prefix) + 1


def remove_channel(index):
    global selected_index
    prefix = channels[index - 1]
    if not messagebox.askyesno("Remove channel", f"Remove the channel {prefix}?", parent=root):
        return
    channels.pop(index - 1)
    save_channels()
    if selected_index == index:
        selected_index = 0
    elif selected_index > index:
        selected_index -= 1
    rebuild_channel_buttons()
    select_channel(selected_index)


# ---- history on screen ----
def empty_text():
    if KEEP_HISTORY:
        return f"Hold {HOTKEY.upper()} and talk.\nWhat you say shows up here."
    return "History is off.\nTurn on Keep a history in Settings\nto save what you say."


def show_empty_label():
    global empty_label
    if empty_label is None:
        empty_label = ctk.CTkLabel(history_scroll, text=empty_text(),
                                   font=F_SMALL, text_color=MUTED, justify="left")
        empty_label.grid(row=0, column=0, sticky="w", padx=8, pady=8)


def add_history_card(text, path):
    global empty_label
    if empty_label is not None:
        empty_label.destroy()
        empty_label = None
    shown = text if len(text) <= 32 else text[:32] + "..."

    # a card is a frame holding two buttons: the line itself, and an X to delete it
    card = ctk.CTkFrame(history_scroll, fg_color=PANEL_HI, corner_radius=8)
    ctk.CTkButton(
        card, text=shown, anchor="w", font=F_SMALL, height=34, corner_radius=8,
        fg_color="transparent", hover_color=HOVER, text_color=TEXT,
        command=lambda t=text: deliver(t, from_history=True),
    ).pack(side="left", fill="x", expand=True)
    ctk.CTkButton(
        card, text="×", font=ctk.CTkFont(family=FONT, size=16), width=30, height=34, corner_radius=8,
        fg_color="transparent", hover_color="#4a2a30", text_color=MUTED,
        command=lambda: delete_history_card(card, path),
    ).pack(side="right")

    # Newest on top. Each new card takes the row above the last one. Rows are used, and not
    # "put this before that card", because the app remembers that instruction and repeats it when
    # Windows changes the screen scaling. If "that card" has been deleted by then, it crashes.
    global next_history_row
    if next_history_row < 1:
        # ran out of rows above: move the cards on screen back down to the bottom rows
        next_history_row = TOP_HISTORY_ROW
        for old_card in reversed(history_cards):
            old_card.grid(row=next_history_row, column=0, sticky="ew", padx=4, pady=3)
            next_history_row -= 1
    card.grid(row=next_history_row, column=0, sticky="ew", padx=4, pady=3)
    next_history_row -= 1
    history_cards.insert(0, card)
    if len(history_cards) > MAX_CARDS:
        history_cards.pop().destroy()  # only hides the oldest card; its file stays


def delete_history_card(card, path):
    try:
        path.unlink(missing_ok=True)  # removes the saved file for good
    except OSError as error:
        set_state("error", f"Couldn't delete that file: {error}")
        return
    card.destroy()
    if card in history_cards:
        history_cards.remove(card)
    if not history_cards:
        show_empty_label()


def load_history():
    files = sorted(HISTORY_DIR.glob("*.txt"), key=lambda p: p.stat().st_mtime)
    for f in files[-MAX_CARDS:]:
        try:
            text = f.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            continue
        if text:
            add_history_card(text, f)


def toggle_side():
    global side_mode
    if side_mode == "history":
        history_scroll.grid_forget()
        settings_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=6, pady=(0, 8))
        side_title.configure(text="Settings")
        side_toggle.configure(text="History")
        side_mode = "settings"
    else:
        settings_frame.grid_forget()
        history_scroll.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=6, pady=(0, 8))
        side_title.configure(text="History")
        side_toggle.configure(text="Settings")
        side_mode = "history"


# ---- settings on screen ----
def switch_game(game):
    global current_game, channels
    current_game = game
    ensure_game(game)
    channels = load_channels(game)
    rebuild_channel_buttons()
    select_channel(0)
    game_menu.set(game)
    save_settings()
    set_state("idle", f"Playing {game}")


def add_game():
    name = ask_text("Add a game", "Name of the game")
    if name is None:
        return
    name = safe_name(name, "")
    if not name:
        return
    ensure_game(name)
    game_menu.configure(values=list_games())
    switch_game(name)


LIST_EDITORS = {
    "words.txt": ("Word list", "Names and game words the speech engine should expect. "
                               "One per line. Lines starting with # are notes."),
    "fixes.txt": ("Fixes", "One per line:  what it wrote = what you meant. "
                           "Lines starting with # are notes."),
    "emotes.txt": ("Emotes", "Say emote and then the emote. A single word needs no line here. "
                             "Add one for an emote you say as two words:  golf clap = /golfclap. "
                             "The sounds like line is what else counts as the word emote."),
    "channel_names.txt": ("Channel names", "Words you say after chat or slash. One per line:  "
                                           "the word you say = what the game needs. "
                                           "For example:  party = /p"),
}
list_windows = {}


def open_list(filename):
    """Edit a game's word list or fixes list in a window of the app."""
    old = list_windows.get(filename)
    if old is not None and old.winfo_exists():
        old.lift()
        old.focus()
        return

    game = current_game
    ensure_game(game)
    file_path = game_dir(game) / filename
    title, hint = LIST_EDITORS[filename]
    try:
        saved_text = file_path.read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        play_sound("error")
        set_state("error", f"Couldn't open {filename}: {error}")
        return
    last_saved = {"text": saved_text.strip()}

    win = ctk.CTkToplevel(root, fg_color=BG)
    list_windows[filename] = win
    win.title(f"{title} for {game}")
    set_window_icon(win)
    win.geometry("520x420")
    win.attributes("-topmost", True)
    win.after(200, win.lift)
    win.grid_columnconfigure(0, weight=1)
    win.grid_rowconfigure(1, weight=1)

    ctk.CTkLabel(win, text=hint, font=F_SMALL, text_color=MUTED, wraplength=480, justify="left").grid(
        row=0, column=0, sticky="w", padx=16, pady=(14, 6))
    body = ctk.CTkTextbox(win, font=F_BODY, wrap="none", fg_color=PANEL, text_color=TEXT,
                          border_width=2, border_color=PANEL_HI, corner_radius=8)
    body.grid(row=1, column=0, sticky="nsew", padx=16)
    body.insert("1.0", saved_text)

    bottom = ctk.CTkFrame(win, fg_color="transparent")
    bottom.grid(row=2, column=0, sticky="ew", padx=16, pady=14)
    info = ctk.CTkLabel(bottom, text="", font=F_SMALL, text_color=MUTED, wraplength=300, justify="left")
    info.pack(side="left")

    def save():
        text = body.get("1.0", "end").strip()
        try:
            file_path.write_text(text + "\n", encoding="utf-8")
        except OSError as error:
            info.configure(text=f"Couldn't save: {error}")
            return False
        last_saved["text"] = text
        info.configure(text="Saved. The next thing you say uses it.")
        return True

    def close():
        if body.get("1.0", "end").strip() != last_saved["text"]:
            answer = messagebox.askyesnocancel("Save changes", f"Save your changes to the {title.lower()}?",
                                               parent=win)
            if answer is None:
                return  # Cancel: keep editing
            if answer and not save():
                return
        win.destroy()

    ctk.CTkButton(bottom, text="Close", font=F_SMALL, width=80, height=30, corner_radius=15,
                  fg_color=PANEL_HI, hover_color=HOVER, text_color=TEXT, command=close).pack(side="right", padx=(8, 0))
    ctk.CTkButton(bottom, text="Save", font=F_SMALL, width=80, height=30, corner_radius=15,
                  fg_color=STATE_COLORS["ready"], hover_color="#2f9e5a", text_color="#ffffff",
                  command=save).pack(side="right")
    win.protocol("WM_DELETE_WINDOW", close)
    body.focus()


def on_engine_change(_choice=None):
    if engine_loading:
        device_menu.set(loaded_choice[0] or start_device)
        model_menu.set(loaded_choice[1] or start_model)
        set_state("error", "Still loading. Try again in a moment.")
        return
    if (device_menu.get(), model_menu.get()) == loaded_choice:
        return
    save_settings()
    start_engine_load(device_menu.get(), model_menu.get())


def toggle_sounds():
    global SOUNDS
    SOUNDS = bool(sound_switch.get())
    save_settings()


def on_mic_change(choice):
    if open_mic(choice):
        set_state("idle", f"Microphone: {choice}")
    else:
        play_sound("error")
        if choice != DEFAULT_MIC and open_mic(DEFAULT_MIC):
            mic_menu.set(DEFAULT_MIC)
            set_state("error", "That microphone wouldn't open. Using the Windows default.")
        else:
            set_state("error", "No microphone would open. Plug one in and restart Eulexi.")
    save_settings()


def start_key_capture():
    """Settings: wait for the next key press and make it the listen key."""
    global capturing_key, capture_hook
    if capturing_key:
        return
    capturing_key = True
    hotkey_button.configure(text="Press a key. Esc cancels.")

    def on_key(event):
        if event.event_type == keyboard.KEY_DOWN:
            results.put(("hotkey", event.name))

    capture_hook = keyboard.hook(on_key)


def finish_key_capture(name):
    global capturing_key, capture_hook
    if not capturing_key:
        return  # a second key press that arrived after the first one was taken
    capturing_key = False
    if capture_hook is not None:
        try:
            keyboard.unhook(capture_hook)
        except Exception as error:
            print("Could not stop waiting for a key:", error)
        capture_hook = None
    name = (name or "").strip().lower()
    if name in ("esc", "escape"):
        set_state("idle", f"Listen key is still {HOTKEY.upper()}")
    elif not name:
        play_sound("error")
        set_state("error", "Didn't recognise that key. Try another.")
    elif name == CYCLE_HOTKEY:
        play_sound("error")
        set_state("error", f"{name.upper()} already switches channel. Pick another key.")
    elif name in ("enter", "ctrl", "left ctrl", "right ctrl", "v"):
        play_sound("error")
        set_state("error", f"{name.upper()} is used for pasting. Pick another key.")
    else:
        try:
            bind_hotkey(name)
            save_settings()
            set_state("ready", f"Listen key is now {HOTKEY.upper()}")
        except Exception as error:
            print("Could not use that key:", error)
            play_sound("error")
            set_state("error", f"Can't use {name.upper()}. Listen key is still {HOTKEY.upper()}.")
    hotkey_button.configure(text=f"Listen key: {HOTKEY.upper()}")
    if empty_label is not None:
        empty_label.configure(text=empty_text())


def toggle_history():
    global KEEP_HISTORY
    KEEP_HISTORY = bool(history_switch.get())
    save_settings()
    if empty_label is not None:
        empty_label.configure(text=empty_text())


def toggle_paste():
    global AUTO_PASTE
    AUTO_PASTE = bool(paste_switch.get())
    save_settings()


macro_window = None


def open_macro_editor():
    global macro_window
    if macro_window is not None and macro_window.winfo_exists():
        macro_window.lift()
        macro_window.focus()
        return

    game = current_game
    macros = load_macros(game)
    editing = {"index": None}

    win = ctk.CTkToplevel(root, fg_color=BG)
    macro_window = win
    win.title(f"Macros for {game}")
    set_window_icon(win)
    win.geometry("660x380")
    win.attributes("-topmost", True)
    win.after(200, win.lift)
    win.grid_columnconfigure(1, weight=1)
    win.grid_rowconfigure(0, weight=1)

    # left: list of macros
    left_panel = ctk.CTkFrame(win, fg_color=PANEL, corner_radius=12, width=200)
    left_panel.grid(row=0, column=0, sticky="ns", padx=(16, 8), pady=16)
    left_panel.grid_propagate(False)
    left_panel.grid_columnconfigure(0, weight=1)
    left_panel.grid_rowconfigure(1, weight=1)
    ctk.CTkLabel(left_panel, text=game, font=F_HEAD, text_color=TEXT).grid(
        row=0, column=0, sticky="w", padx=12, pady=(10, 4))
    name_list = ctk.CTkScrollableFrame(left_panel, fg_color="transparent")
    name_list.grid(row=1, column=0, sticky="nsew", padx=4)
    quiet_button(left_panel, "New macro", lambda: start_new(), width=170).grid(row=2, column=0, pady=10)

    # right: the macro being edited
    right_panel = ctk.CTkFrame(win, fg_color="transparent")
    right_panel.grid(row=0, column=1, sticky="nsew", padx=(8, 16), pady=16)
    right_panel.grid_columnconfigure(0, weight=1)
    right_panel.grid_rowconfigure(3, weight=1)
    ctk.CTkLabel(right_panel, text=f"Name. You'll say: {MACRO_WORD} and then this name.",
                 font=F_SMALL, text_color=MUTED).grid(row=0, column=0, sticky="w")
    name_entry = ctk.CTkEntry(right_panel, font=F_BODY, height=34, fg_color=PANEL,
                              border_color=PANEL_HI, text_color=TEXT)
    name_entry.grid(row=1, column=0, sticky="ew", pady=(2, 10))
    ctk.CTkLabel(right_panel, text="What it sends. One command per line.",
                 font=F_SMALL, text_color=MUTED).grid(row=2, column=0, sticky="w")
    body = ctk.CTkTextbox(right_panel, font=F_BODY, wrap="none", fg_color=PANEL, text_color=TEXT,
                          border_width=2, border_color=PANEL_HI, corner_radius=8)
    body.grid(row=3, column=0, sticky="nsew", pady=(2, 10))

    bottom = ctk.CTkFrame(right_panel, fg_color="transparent")
    bottom.grid(row=4, column=0, sticky="ew")
    info = ctk.CTkLabel(bottom, text="", font=F_SMALL, text_color=MUTED, wraplength=260, justify="left")
    info.pack(side="left")
    ctk.CTkButton(bottom, text="Delete", font=F_SMALL, width=80, height=30, corner_radius=15,
                  fg_color="transparent", border_width=2, border_color="#4a2a30",
                  hover_color="#4a2a30", text_color=TEXT, command=lambda: delete()).pack(side="right", padx=(8, 0))
    ctk.CTkButton(bottom, text="Save", font=F_SMALL, width=80, height=30, corner_radius=15,
                  fg_color=STATE_COLORS["ready"], hover_color="#2f9e5a", text_color="#ffffff",
                  command=lambda: save()).pack(side="right")

    def refresh_list():
        for widget in name_list.winfo_children():
            widget.destroy()
        if not macros:
            ctk.CTkLabel(name_list, text="No macros yet.", font=F_SMALL, text_color=MUTED).pack(
                anchor="w", padx=8, pady=6)
        for i, item in enumerate(macros):
            ctk.CTkButton(
                name_list, text=item["name"], anchor="w", font=F_SMALL, height=30, corner_radius=8,
                fg_color=PANEL_HI if i == editing["index"] else "transparent",
                hover_color=HOVER, text_color=TEXT, command=lambda idx=i: load_into(idx),
            ).pack(fill="x", padx=2, pady=2)

    def load_into(index):
        editing["index"] = index
        item = macros[index]
        name_entry.delete(0, "end")
        name_entry.insert(0, item["name"])
        body.delete("1.0", "end")
        body.insert("1.0", item["text"])
        info.configure(text=f"Say: {MACRO_WORD} {item['name']}")
        refresh_list()

    def start_new():
        editing["index"] = None
        name_entry.delete(0, "end")
        body.delete("1.0", "end")
        info.configure(text="New macro")
        refresh_list()
        name_entry.focus()

    def save():
        name = name_entry.get().strip()
        text = body.get("1.0", "end").strip()
        if not name or not text:
            info.configure(text="Give it a name and something to send.")
            return
        key = normalize_name(name)
        if not key:
            info.configure(text="The name needs some letters or numbers.")
            return
        for j, item in enumerate(macros):
            if j != editing["index"] and normalize_name(item["name"]) == key:
                info.configure(text="Another macro already has that name.")
                return
        new_item = {"name": name, "text": text}
        if editing["index"] is None:
            macros.append(new_item)
            editing["index"] = len(macros) - 1
        else:
            macros[editing["index"]] = new_item
        save_macros(game, macros)
        refresh_list()
        note = f"Saved. Say: {MACRO_WORD} {name}"
        if any(len(line.strip()) > CHAT_LIMIT for line in text.splitlines()):
            note += f". Warning: a line is over {CHAT_LIMIT} characters and won't send."
        info.configure(text=note)

    def delete():
        if editing["index"] is None:
            start_new()
            return
        name = macros[editing["index"]]["name"]
        if not messagebox.askyesno("Delete macro", f"Delete the macro {name}?", parent=win):
            return
        macros.pop(editing["index"])
        save_macros(game, macros)
        start_new()

    start_new()


def section_label(parent, text):
    ctk.CTkLabel(parent, text=text, font=F_SMALL, text_color=MUTED).pack(anchor="w", padx=8, pady=(12, 4))


def quiet_button(parent, text, command, width=120):
    return ctk.CTkButton(parent, text=text, font=F_SMALL, width=width, height=30, corner_radius=15,
                         fg_color=PANEL_HI, hover_color=HOVER, text_color=TEXT, command=command)


def handle_result(kind, value):
    if kind == "state":
        set_state(*value)
    elif kind == "engine_loading":
        engine_label.configure(text=value)
        set_state("loading", "Loading speech model")
    elif kind == "engine_done":
        text, ok = value
        engine_label.configure(text=text)
        if ok:
            set_state("ready", f"Ready. Hold {HOTKEY.upper()} and talk.")
        else:
            set_state("error", text)
    elif kind == "hotkey":
        finish_key_capture(value)
    elif kind == "show":
        root.deiconify()
        root.lift()
        root.focus_force()
    elif kind == "quit":
        root.quit()
    elif kind == "cycle":
        cycle_channel()
    elif kind == "text":
        handle_spoken(value)


def poll_results():
    # Whatever goes wrong with one message, the next round must still be booked,
    # or the app would stop hearing anything until it was restarted.
    try:
        check_record_limit()
        while not results.empty():
            kind, value = results.get()
            try:
                handle_result(kind, value)
            except Exception as error:
                print("Problem handling", kind, ":", error)
                traceback.print_exc()
                play_sound("error")
                set_state("error", f"Problem: {error}")
    finally:
        root.after(100, poll_results)


# ================= build the window =================
ctk.set_appearance_mode("dark")
try:
    # tells Windows this is its own app, so the taskbar shows the Eulexi logo and not Python's
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JollyRuthless.Eulexi")
except Exception:
    pass
root = ctk.CTk(fg_color=BG)
root.title("Eulexi")
set_window_icon(root)
root.attributes("-topmost", True)
root.geometry("960x360")
root.minsize(780, 320)
root.grid_columnconfigure(0, weight=1)
root.grid_rowconfigure(0, weight=1)

F_BODY = ctk.CTkFont(family=FONT, size=13)
F_SMALL = ctk.CTkFont(family=FONT, size=12)
F_TEXT = ctk.CTkFont(family=FONT, size=17)
F_HEAD = ctk.CTkFont(family=FONT, size=14, weight="bold")

# main column
main = ctk.CTkFrame(root, fg_color="transparent")
main.grid(row=0, column=0, sticky="nsew", padx=(16, 8), pady=16)
main.grid_columnconfigure(0, weight=1)
main.grid_rowconfigure(1, weight=1)

channel_bar = ctk.CTkFrame(main, fg_color="transparent")
channel_bar.grid(row=0, column=0, sticky="ew", pady=(0, 12))

text_box = ctk.CTkTextbox(main, font=F_TEXT, wrap="word", fg_color=PANEL, text_color=TEXT,
                          border_width=2, border_color=STATE_COLORS["loading"], corner_radius=12)
text_box.grid(row=1, column=0, sticky="nsew")
text_box.bind("<KeyRelease>", lambda event: check_length())

status_row = ctk.CTkFrame(main, fg_color="transparent")
status_row.grid(row=2, column=0, sticky="ew", pady=(12, 0))
status_dot = ctk.CTkLabel(status_row, text="●", width=16, font=ctk.CTkFont(family=FONT, size=16),
                          text_color=STATE_COLORS["loading"])
status_dot.pack(side="left")
status_label = ctk.CTkLabel(status_row, text="Loading speech model", font=F_BODY, text_color=TEXT)
status_label.pack(side="left", padx=(6, 0))
quiet_button(status_row, "Copy edited text", copy_edited, width=130).pack(side="right")
counter_label = ctk.CTkLabel(status_row, text=f"0 / {CHAT_LIMIT}", font=F_SMALL, text_color=MUTED)
counter_label.pack(side="right", padx=12)

# side column
side = ctk.CTkFrame(root, fg_color=PANEL, corner_radius=12, width=300)
side.grid(row=0, column=1, sticky="ns", padx=(8, 16), pady=16)
side.grid_propagate(False)
side.grid_columnconfigure(0, weight=1)
side.grid_rowconfigure(1, weight=1)

side_title = ctk.CTkLabel(side, text="Settings", font=F_HEAD, text_color=TEXT)
side_title.grid(row=0, column=0, sticky="w", padx=14, pady=(10, 6))
side_toggle = ctk.CTkButton(side, text="History", font=F_SMALL, width=80, height=26, corner_radius=13,
                            fg_color=PANEL_HI, hover_color=HOVER, text_color=TEXT, command=toggle_side)
side_toggle.grid(row=0, column=1, sticky="e", padx=10, pady=(10, 6))

history_scroll = ctk.CTkScrollableFrame(side, fg_color="transparent")  # shown when you press History
history_scroll.grid_columnconfigure(0, weight=1)
show_empty_label()

settings_frame = ctk.CTkScrollableFrame(side, fg_color="transparent")
settings_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=6, pady=(0, 8))

section_label(settings_frame, "Game")
game_row = ctk.CTkFrame(settings_frame, fg_color="transparent")
game_row.pack(fill="x", padx=8)
game_menu = ctk.CTkOptionMenu(game_row, values=list_games(), command=switch_game, font=F_SMALL,
                              width=140, height=30, fg_color=PANEL_HI, button_color=PANEL_HI,
                              button_hover_color=HOVER, text_color=TEXT)
game_menu.set(current_game)
game_menu.pack(side="left")
quiet_button(game_row, "Add game", add_game, width=90).pack(side="left", padx=(8, 0))

lists_row = ctk.CTkFrame(settings_frame, fg_color="transparent")
lists_row.pack(fill="x", padx=8, pady=(8, 0))
quiet_button(lists_row, "Edit word list", lambda: open_list("words.txt"), width=115).pack(side="left")
quiet_button(lists_row, "Edit fixes", lambda: open_list("fixes.txt"), width=115).pack(side="left", padx=(8, 0))
quiet_button(settings_frame, "Edit channel names", lambda: open_list("channel_names.txt"), width=238).pack(
    anchor="w", padx=8, pady=(8, 0))
quiet_button(settings_frame, "Edit emotes", lambda: open_list("emotes.txt"), width=238).pack(
    anchor="w", padx=8, pady=(8, 0))

section_label(settings_frame, "Macros")
quiet_button(settings_frame, "Edit macros", lambda: open_macro_editor(), width=238).pack(anchor="w", padx=8)

section_label(settings_frame, "Speech engine")
engine_row = ctk.CTkFrame(settings_frame, fg_color="transparent")
engine_row.pack(fill="x", padx=8)
device_menu = ctk.CTkOptionMenu(engine_row, values=DEVICE_CHOICES, command=on_engine_change, font=F_SMALL,
                                width=80, height=30, fg_color=PANEL_HI, button_color=PANEL_HI,
                                button_hover_color=HOVER, text_color=TEXT)
device_menu.set(start_device)
device_menu.pack(side="left")
model_menu = ctk.CTkOptionMenu(engine_row, values=MODEL_CHOICES, command=on_engine_change, font=F_SMALL,
                               width=150, height=30, fg_color=PANEL_HI, button_color=PANEL_HI,
                               button_hover_color=HOVER, text_color=TEXT)
model_menu.set(start_model)
model_menu.pack(side="left", padx=(8, 0))
engine_label = ctk.CTkLabel(settings_frame, text="Starting", font=F_SMALL, text_color=MUTED,
                            wraplength=250, justify="left")
engine_label.pack(anchor="w", padx=8, pady=(6, 0))

section_label(settings_frame, "Microphone")
mic_names = [DEFAULT_MIC] + list(input_devices())
if start_mic not in mic_names:
    start_mic = DEFAULT_MIC
mic_menu = ctk.CTkOptionMenu(settings_frame, values=mic_names, command=on_mic_change, font=F_SMALL,
                             width=238, height=30, dynamic_resizing=False, fg_color=PANEL_HI,
                             button_color=PANEL_HI, button_hover_color=HOVER, text_color=TEXT)
mic_menu.set(start_mic)
mic_menu.pack(anchor="w", padx=8)

section_label(settings_frame, "Listen key")
hotkey_button = quiet_button(settings_frame, f"Listen key: {HOTKEY.upper()}", start_key_capture, width=238)
hotkey_button.pack(anchor="w", padx=8)

section_label(settings_frame, "While playing")
sound_switch = ctk.CTkSwitch(settings_frame, text="Sounds", font=F_SMALL, text_color=TEXT, command=toggle_sounds)
sound_switch.pack(anchor="w", padx=8, pady=4)
if SOUNDS:
    sound_switch.select()
paste_switch = ctk.CTkSwitch(settings_frame, text="Paste into game for me", font=F_SMALL, text_color=TEXT,
                             command=toggle_paste)
paste_switch.pack(anchor="w", padx=8, pady=4)
if AUTO_PASTE:
    paste_switch.select()
history_switch = ctk.CTkSwitch(settings_frame, text="Keep a history", font=F_SMALL, text_color=TEXT,
                               command=toggle_history)
history_switch.pack(anchor="w", padx=8, pady=4)
if KEEP_HISTORY:
    history_switch.select()

# ================= start up =================
rebuild_channel_buttons()
select_channel(0)
load_history()
check_length("")

if not open_mic(start_mic) and start_mic != DEFAULT_MIC:
    if open_mic(DEFAULT_MIC):
        mic_menu.set(DEFAULT_MIC)

try:
    bind_hotkey(HOTKEY)
except Exception as error:
    print("Listen key failed:", error)
    bind_hotkey("f9")
    hotkey_button.configure(text=f"Listen key: {HOTKEY.upper()}")
keyboard.on_release_key(CYCLE_HOTKEY, lambda event: results.put(("cycle", None)))

start_engine_load(start_device, start_model)

tray_icon = start_tray_icon()

root.after(100, poll_results)
root.mainloop()

if tray_icon is not None:
    try:
        tray_icon.stop()
    except Exception as error:
        print("Could not remove the tray icon:", error)

if stream is not None:
    stream.stop()
keyboard.unhook_all()
