# VPMU Manager

Install, update and keep track of [VPMU](https://github.com/VPMUnleashed/vpmu) for Visual Pinball X 10.9 on Windows,
in your browser.

**[Download the Windows portable ZIP](https://github.com/Ltek/vpmu-manager/raw/release-files/vpmu-manager-latest.zip)**
(no Python needed)

## Use

1. Start Visual Pinball X 10.9 once and quit it, if you never have.
2. Unzip anywhere and double-click **`run_manager.bat`**.

That is all. The app installs the latest VPMU and turns it on, and at every later start it updates VPMU and itself. It
stops to ask only when Visual Pinball X is running, was never started, or there is more than one 10.9 install.

## Tabs

- **Install**: the VPX 10.9 in use, its settings files and folders, and PinUP Popper's database.
- **Updates & Maintenance**: installed and latest VPMU, release notes, VPMU's own checks with fixes, repair, history.
- **Tables**: every table VPMU supports and the makers' titles it does not, with your ROM version, VPMU's and the
  maker's latest. Filter chips show and hide them by status. Click a row to download the maker's software, add the ROM
  set, add the table to Popper, mark it Do Not Track or Hide it.

## What you supply

No ROMs, game software, keys or tables come with VPMU or this app. Maker software is downloaded only for a table you
choose, and the app itself downloads it only when its version is one VPMU supports. Encrypted updates need your key,
which is used for that build and not saved. Get `.vpx` tables yourself.

## Troubleshooting

Run `run_manager_console.bat`. History and logs are in the `data` folder.

## Credits

[VPMU](https://github.com/VPMUnleashed/vpmu) by VPMUnleashed does the emulation, its own setup does the install and its
app builds the ROM sets. The `.vpx` reader is from [sharkusk/vpx109-migrator](https://github.com/sharkusk/vpx109-migrator)
(MIT). Not affiliated with VPMUnleashed or any pinball maker.
