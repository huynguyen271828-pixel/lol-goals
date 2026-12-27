# LoL Goals

[Česky](README.cs.md)

A small Windows companion app for League of Legends. It tracks goals you set yourself, shows a live overview of the
game on your second monitor and helps you see why you died. Everything runs on your own computer.

![Live screen with a made-up game](docs/live.png)

- **Live**: score, gold in items for both teams, lane by lane gold difference, dragons, objective timers, your goals
  (CS, deaths, vision) and the most common build for your champion, based on the items you already own.
- **After the game**: what went well, what cost you the most and one thing to do next time.
- **Death review**: a short clip of every death with a suggested reason (outnumbered, gank, no vision, unused Flash and more).
- **Progress**: charts, a death map, champion stats and matchup notes for champ select.

The app speaks English and Czech. It follows the language of Windows, and you can change it in **Settings → Language**.

## Getting started

You need:

- Windows 10 or 11
- [Python 3.12+](https://www.python.org/downloads/), no extra packages
- Microsoft Edge for the app window (without it, your default browser opens)
- [ffmpeg](https://ffmpeg.org/) in `PATH`, only for death clips

Download the repository and run `spustit.bat` ("spustit" is Czech for "run"). The window opens and starts waiting for a game.
Press **Run demo** at the bottom left to try it without League. The demo saves nothing.

In Settings you can also have the window open by itself whenever League starts. This adds a small background program,
`hlidac.py`, to Windows startup. Turning the option off removes it.

## During the game

- The window switches to **Live** on its own and stays on a different monitor than the game.
- **Gold in items** is the total price of the items each player holds. The game only reveals unspent gold for you.
- **Goals** cover CS per minute, deaths before 10 minutes, total deaths and vision per minute. Supports and ARAM have their own.
- **Objectives**: the next dragon and what comes to the Baron pit. The app beeps a minute ahead.
- **Wards**: a reminder when your vision score hasn't grown for three minutes.
- **Unspent gold**: a warning when you hold 1500 or more for over 90 seconds.
- **In-game panel**: optional and off by default. League has to run in Borderless or Windowed mode.

| Shortcut | What it does |
|---|---|
| Ctrl+Shift+F9 | hide or show the in-game panel |
| Ctrl+Shift+F10 | move the panel, press again to save its place |
| Ctrl+Shift+F11 | turn off game tracking |

### Build

- Item popularity comes from OP.GG's public API. Only the champion, game mode and position are sent.
- OP.GG doesn't say how players continue from exactly your items. The app puts the next items together from the
  champion's most common ones (`navrh.py`).
- It doesn't react to the enemy team and always offers several options. The choice is yours.
- ARAM Mayhem has no numbers of its own, so it uses regular ARAM and ignores augments.

## After the game

- The window switches to a summary. Damage of all ten players is added from the League client within a minute.
- For every death the app saves 15 seconds before it and 2 seconds after. The last 20 games are kept.
- Reasons are guesses based on the clip and the game data. You confirm or change them with a click or a number key.
- The place of death is guessed from the camera. Click the minimap to correct it.
- If the review doesn't show the whole minimap, change its size in Settings.

## Privacy

- The pages are served only on `http://127.0.0.1:8377`, on your computer. There is no account and no tracking.
- Live numbers come from the game's official local API (`https://127.0.0.1:2999`), damage from the League client.
  The app doesn't read the game's memory or send it any input.
- Recording captures only the League window. The minimap in clips is read after the game, never during it.
- Online, the app only downloads Riot's public item data and images (Data Dragon) and builds from OP.GG.
- Your games, clips, notes and settings stay in the app's folder and are ignored by git.

## Riot's rules

This is a hobby project and it isn't registered with Riot. Riot wants products for players to be registered at
<https://developer.riotgames.com>.

**The enemy spell timer is off by default. Leave it off unless you accept the risk.** You start it by hand when you see an enemy
use a summoner spell, but the rules for League apps forbid tracking enemy cooldowns, manual timers included. Using it can put your
account at risk.

LoL Goals isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone
officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties
are trademarks or registered trademarks of Riot Games, Inc.

## For developers

Code, comments and logs are in Czech. The texts you see in the app are Czech in the code too, with the English versions in `en.json`.
`test_jazyk.py` fails when a text has no translation.

| File | What it does |
|---|---|
| `app.py` | the window, starts the overlay |
| `overlay.py` | reads the game, in-game panel, shortcuts, sounds |
| `web.py`, `*.html`, `panel.js` | local pages |
| `core.py`, `zive.py` | goals, history, data for the Live screen |
| `recorder.py`, `report.py`, `minimap.py`, `spells.py` | death clips and reading them |
| `reasons.py`, `recap.py` | reasons for deaths, game summary |
| `navrh.py`, `buildy.py`, `ceny.py` | build suggestions, data from OP.GG and Data Dragon |
| `objektivy.py` | objective timers and reminders |

Run the tests with `python -m unittest`.

## License

[MIT](LICENSE). It covers the code. Game images in the screenshot and in `test_ikony.rgb` belong to Riot Games.
