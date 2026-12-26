# VPMU Manager

Install, update and keep track of [VPMU](https://github.com/VPMUnleashed/vpmu) for Visual Pinball X 10.9 on Windows,
in your browser.

**[Download the Windows portable ZIP](https://github.com/Ltek/vpmu-manager/raw/release-files/vpmu-manager-latest.zip)**
(no Python needed)

## Use

1. Start Visual Pinball X 10.9 once and quit it, if you never have.
2. Unzip anywhere and double-click **`run_manager.bat`**.

That is all. The app searches every drive for VPX 10.9 (default and Unified layouts, `-PrefPath` and `-Ini` settings),
installs the latest VPMU for each settings folder and turns it on in every settings file. At every later start it updates
VPMU and itself. It stops only when Visual Pinball X is running or was never started. The first search of large drives
takes a few minutes. An old copy of VPX 10.9 that has its own settings folder gets VPMU too.

## Pages

- **Setup & Maintenance**, in sections that show their state when closed: VPMU (version, release notes, new games,
  repair); every VPX 10.9 found, with its settings folders and files; PinUP Popper, where it adds or repairs the
  "Visual Pinball X 10.9" emulator and launch scripts as the
  [VPX Migration Wizard](https://github.com/Ltek/vpx-migration-wizard) does, after a database backup; VPMU's own checks
  with fixes; folders; a troubleshooting report and history.
- **Tables**: every table VPMU supports and makers' titles it does not, with your ROM version, VPMU's and the maker's
  latest. Filter chips show and hide them by status. **Add this table** (or **Add selected**) downloads the maker's
  software, builds the ROM set and adds the table to Popper. Mark tables Do Not Track or Hide them, and keep notes.

Versions and direct downloads come from the makers' own pages where they give them. American Pinball, Pedretti's
FunHouse and Whirlwind kits, and some others give a link only. The "No VPMU support" list covers Stern, Spooky, Dutch,
Pinball Brothers and Barrels of Fun; it does not list American Pinball's or Chicago Gaming's other titles.

## What you supply

No ROMs, game software, keys or tables come with VPMU or this app. The Big Lebowski also needs a zip of the machine's
game folder, and Alien the maker's disc image. Maker software is downloaded only for a table you
choose, and the app itself downloads it only when its version is one VPMU supports. Encrypted updates need your key,
which is used for that build and not saved. Get `.vpx` tables yourself.

## Troubleshooting

Run `run_manager_console.bat`. History and logs are in the `data` folder.

## Credits

[VPMU](https://github.com/VPMUnleashed/vpmu) by VPMUnleashed does the emulation, its own setup does the install and its
app builds the ROM sets. The `.vpx` reader is from [sharkusk/vpx109-migrator](https://github.com/sharkusk/vpx109-migrator)
(MIT); the Popper and layout code is the VPX Migration Wizard's. Not affiliated with VPMUnleashed or any pinball maker.
