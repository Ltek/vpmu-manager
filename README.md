# VPMU Manager

Install, update and keep track of [VPMU](https://github.com/VPMUnleashed/vpmu) for Visual Pinball X 10.9 on Windows,
in your browser.

**[Download the Windows portable ZIP](https://github.com/Ltek/vpmu-manager/raw/release-files/vpmu-manager-latest.zip)**
(no Python needed)

## Use

1. Start Visual Pinball X 10.9 once and quit it, if you never have.
2. Unzip anywhere and double-click **`run_manager.bat`**.

That is all. The app searches every drive for VPX 10.9 (default and Unified layouts, `-PrefPath` and `-Ini` settings),
installs the latest VPMU for each settings folder and turns it on in every settings file.

Later starts do not go online. **Check again** installs a newer VPMU and reads the makers' versions, **Check for app
update** updates this app, and both happen at every start if you tick "Check for updates when the app starts" (off by
default). It stops only when Visual Pinball X is running or was never started. The first search of large drives
takes a few minutes. An old copy of VPX 10.9 that has its own settings folder gets VPMU too.

## Pages

- **Setup & Maintenance**, in sections that show their state when closed: VPMU (version, release notes, new games,
  repair); every VPX 10.9 found, with its settings folders and files; PinUP Popper, where it adds or repairs the
  "Visual Pinball X 10.9" emulator and launch scripts as the
  [VPX Migration Wizard](https://github.com/Ltek/vpx-migration-wizard) does, after a database backup; VPMU's own checks
  with fixes; folders; a troubleshooting report and history.
- **Tables**: every table VPMU supports and makers' titles it does not, with your ROM version, VPMU's and the maker's
  latest. Filter chips show and hide them by status. Mark tables Do Not Track or Hide them, and keep notes. A
  Ready table has a **Play** button that starts it in VPX 10.9.

  Chips filter by maker (Stern split into SPIKE 1, 2 and 3) and by status. Stern SPIKE 1 games are listed too: PinMAME
  plays them, and VPMU's app builds their sets. Each table is marked when it has a `.nix` (screen layout) or `.ini`, and
  **Needs NIX** / **Needs INI** show when the game's screen would not appear on the DMD screen without one.

**Check for app update** at the top installs a newer VPMU Manager and restarts it. By default the app is updated only then.

## Tables with an outdated script

A table that loads `spike2.vbs` or `cgc.vbs` itself still runs, but VPMU will drop that way of starting. Open its row and
press **Fix script**. The app writes `<table>.vbs` beside the table with that one line replaced; VPX runs it instead of
the script in the `.vpx`, which stays as it is. **Undo script fix** removes it. Play a game afterwards to check it, and
undo the fix before you replace the table with a newer version.

## Install a new table

Set **Folder to look in** and the app finds the table, the maker file and a ready ROM set there and fills them in. Or
tick what you already have and point to it: **Table File** (`.vpx`, or a ZIP, 7z or RAR holding it), **Maker File**,
**Premade ROM file** or **Existing Table Folder**. A ZIP or 7z cut into parts can be chosen by its `.001`. A table patch (`.dif`, as the VPURemix System publishes) beside the `.vpx`, or in the same ZIP, is applied: the patched
table is a new file named after the patch, and your original stays as it is. A patch fits only the exact table version it
was made for, so play a game afterwards. Paths can be on a network share: in the picker, type or paste `\\nas\share\folder`. The app lists the steps, and anything in the way, before you press Start. There you can change the table folder and switch off adding to Popper. It:

- uses your table folder, or makes `<Tables>\<name of the .vpx>` and copies the table into it;
- copies the files that come with the table (`.nix`, `.ini`, `.vbs`, `.directb2s`) from the same folder or archive. A
  `.nix` or `.ini` with another name is offered and renamed. A different one already in the folder is kept unless you
  choose the new one;
- can install a version other than the one the table asks for (**Install even if the version differs**): it then
  changes the table's script, in a `.vbs` beside it, to use yours;
- takes your ROM set, or builds it with VPMU from your maker download, or downloads from the maker first. With
  **Install even if the version differs** it takes another version and changes the table's script to use it (a `.vbs`
  beside the table, with Undo);
- puts the set in that folder's `pinmame\roms`, where VPMU looks for it;
- writes the `.nix` / `.ini` the game's screen needs on the DMD screen (existing files are backed up);
- adds the table to PinUP Popper and has VPMU check it.

Your files are copied, never moved or written over. A download the app made is deleted once its set is built, unless you
choose to keep it. Media (wheels, videos) is not handled.

## What you supply

No ROMs, game software, keys or tables come with VPMU or this app. The Big Lebowski also needs a zip of the machine's
game folder, and Alien the maker's disc image. Versions and direct downloads come from the makers' own pages where they
give them; American Pinball, Pedretti's FunHouse and Whirlwind kits and some others give a link only.

## Folders

| Folder | Holds | Delete it? |
|---|---|---|
| `downloads` | Maker software and VPMU's setup (you can point maker downloads elsewhere) | Yes, any time |
| `roms` | ROM sets built before you had the table | Only once they are in a table folder |
| `data` | Settings, Do Not Track, notes, history, logs | No |

## Troubleshooting

Run `run_manager_console.bat`. History and logs are in the `data` folder.

## Credits

[VPMU](https://github.com/VPMUnleashed/vpmu) by VPMUnleashed does the emulation, its own setup does the install and its
app builds the ROM sets. The `.vpx` reader is from [sharkusk/vpx109-migrator](https://github.com/sharkusk/vpx109-migrator)
(MIT); the Popper and layout code is the VPX Migration Wizard's. Not affiliated with VPMUnleashed or any pinball maker.
