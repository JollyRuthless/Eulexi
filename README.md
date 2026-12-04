# Eulexi

Hold a key, talk, and your words land on the clipboard ready to paste into game chat. Built for people who want to keep up in MMO chat but type or spell slower than the conversation moves.

Speech is turned into text on your own computer with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Nothing is sent to the internet.

## What it does

Hold F9 and talk. Let go, and the text shows up in the window and on your clipboard. In the game, press Enter, Ctrl+V, Enter. Or turn on "Paste into game for me" in Settings and the app presses those keys for you.

Channels sit as coloured buttons along the top. Add one with the + button and type the game's chat prefix, like `/g`, `/1`, or `/w Name`. Press F10 to switch channels without leaving the game. Right-click a channel to remove it.

The border around the text shows what the app is doing: red while listening, amber while working, green when your text is ready. You also hear a blip when it starts listening and a chime when the text is ready.

Listening stops by itself after 30 seconds, and that recording is thrown away. This is a safety net for when Windows loses track of the key.

If Eulexi's own window has focus, nothing is pasted, so click the game first.

Chat lines over 255 characters turn the text box red and are never auto-pasted, so nothing goes out cut off.

The panel on the right opens on Settings. Press History to see what you've said. Click a line to copy it again on the current channel, or click the × to delete it. Turn off "Keep a history" in Settings and nothing new is saved. Lines saved before that stay until you delete them.

## Emotes

Say "emote" and then one word, and Eulexi sends a slash and that word to the game. "Emote dance" sends `/dance`. Like a macro, it always sends itself. There is no list of emotes: whatever word you say is sent, and the game tells you if it doesn't know it.

It only counts when "emote" is the first word and exactly one word follows. "That emote is funny" and "emote is funny" are normal messages.

Under Settings, Edit emotes opens the game's emote list. For a game called WoW it starts filled in: the emotes World of Warcraft knows, taken from the List of emotes on warcraft.wiki.gg, plus the ones you say as more than one word. A single word never needs a line there. Add a line for an emote you say as more than one word, or that the game spells differently, like `golf clap = /golfclap`. The `sounds like` line in the same list holds the other things the speech engine writes when you say "emote", with commas between. Add to it when you spot a new one.

## Tray icon

While Eulexi runs, its microphone icon sits in the tray by the clock. Click it to bring the window to the front, or right-click it and pick Quit.

## Dictating

Select None and Eulexi becomes a dictation tool. What you say goes on the clipboard and is never pasted for you, so you can press Ctrl+V wherever you want it. The 255 character limit is off, full stops are kept, and you can talk for up to two minutes. Voice commands and macros still work, so "chat two" takes you back to a channel.

## Voice commands

Start with the word "chat" or "slash" to change channel. "Chat two" switches to `/2` and stays there. "Chat party, on my way" sends just that line on `/party`. "Chat" only counts when the next word is a real channel, so "chat is quiet today" is still a normal message. Because a line like that might be a channel command that was misheard, the app never pastes a line starting with "chat" or "macro" into the game by itself. It leaves it on the clipboard and tells you, so you can paste it yourself if you meant it. Other commands like afk and roll still need "slash".

"Slash" works the same way as before. "Slash two" on its own switches to `/2` and stays there. "Slash two, anyone want to group" sends just that line on `/2`. Real chat channels (numbers, guild, party, raid, say, yell, officer, reply, tell target) get a button. "Slash target" means `/tt`, which whispers whoever you have targeted. Other commands, like "slash afk, back in five" or "slash roll", run once and never become a channel. Only the very first word counts, so "slash" later in a sentence is just a word.

## Channel names

Under Settings, Edit channel names sets what each spoken word means, one per line, written as `the word you say = what the game needs`. It starts with `party = /p`, `guild = /g`, `raid = /ra`, `target = /tt` and `reply = /r`. So "chat party" sends on `/p`. Add your own, like `bob = /w Bob`. Each game has its own list.

## Macros

Under Settings, Edit macros lets you save named commands for each game, one command per line. Say "macro" and then the name, like "macro low graphics", and the app types each line into game chat for you. Macros always send themselves, whether or not "Paste into game for me" is on, because the text is fixed and there's nothing to check first.

## Microphone and listen key

Under Settings, Microphone lets you pick which microphone Eulexi listens to. A microphone plugged in after Eulexi started shows up the next time you start it.

Listen key shows the key you hold to talk, F9 to begin with. Click it, then press the key you want. Esc cancels. Mouse buttons can't be used, and F10, Enter, Ctrl and V are taken.

## Teaching it game words

Each game gets its own word list and fixes list, under Settings.

The word list is a hint for the speech engine: names and terms it should expect, like your guild name, friends' characters, and zones. Keep it short. The engine only reads about the first 150 words.

The fixes list catches mistakes the engine makes the same way every time. One per line, written as `what it wrote = what you meant`.

## Requirements

Windows 10 or 11, Python 3.9 or newer, and a microphone.

```
pip install -r requirements.txt
```

### Using an NVIDIA graphics card (optional)

The app runs on the CPU out of the box. With an NVIDIA card it can use the larger, more accurate model and still be fast. Install these as well:

```
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*
```

Then pick GPU or Auto under Settings. If the card doesn't work, the app falls back to the CPU and says so in Settings. The error details print in the console window.

## Running

```
python eulexi.py
```

The first time you pick a model, it downloads. The small models are under 200 MB and the large one is about 1.6 GB.

If your game runs as administrator, run Eulexi as administrator too, or the hotkeys won't work while the game has focus.

## Settings you can change in the code

The top of `eulexi.py` has the channel-switch key (`CYCLE_HOTKEY`) and the chat limit (`CHAT_LIMIT`).

## Your data

The app creates these next to itself, and they are left out of git on purpose because they hold what you've said and the names you play with:

`chat_history/` holds every line you've said, one file each. `games/` holds each game's channels, word list and fixes. `settings.json` holds your choices.
