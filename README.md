<h1 align="center">VPMU Manager (Ltek)</h1>

<p align="center">
  <img src="screenshots/logo.png" alt="VPMU Manager" width="128">
</p>

<p align="center">
  <strong>Get VPMU and your VPMU tables installed, up to date and ready to play in VPX 10.9</strong><br>
  VPMU itself, installed and turned on for you. Every table it supports, with your ROM version, VPMU's and the maker's
  latest. A new table set up from the files you downloaded: ROM set, screen files and PinUP Popper entry. In your
  browser. NO ini editing required.
</p>

<p align="center">
  <a href="https://github.com/Ltek/vpmu-manager/raw/release-files/vpmu-manager-latest.zip"><strong>⬇️ Download the Windows portable ZIP</strong></a>
  · no Python needed · <a href="https://github.com/Ltek/vpmu-manager/tree/release-files">all files</a>
</p>

A companion to [VPMU](https://github.com/VPMUnleashed/vpmu), the
[VPX Migration Wizard](https://github.com/Ltek/vpx-migration-wizard) and
[VPX Screen Manager](https://github.com/Ltek/vpx-screen-manager).

---

### ✨ Highlights

- 🧩 **VPMU installed for you**: the latest release, turned on in every VPX 10.9 settings folder found on your drives
- 📋 **Every table at a glance**: your ROM version, VPMU's and the maker's latest, filtered by maker and status
- 📦 **Install a new table** from what you downloaded, or point to one folder and let the app find the files
- ⬇️ **Maker downloads** fetched for you where the maker gives a direct link
- 🩹 **Table patches** (`.dif`) applied, and ZIPs cut into parts joined
- 📰 **What's new**: what changed for your tables and which games VPMU added
- 📂 **Workspace folder**: drop files in it, and each is matched to its game and marked new, installed or waiting
- ⏫ **Update all** outdated tables in one go
- 🏆 **Score backups**: each game's scores and settings, saved before an install or update, and put back on request
- 💽 **Disk space**: what the ROM sets take, with duplicates shared and old unused versions removed
- 🖥️ **Screen files** (`.nix`, `.ini`) written so the game's screen shows on the DMD screen
- 🕹️ **PinUP Popper**: the VPX 10.9 emulator added or repaired, and new tables added to it
- 🔧 **Fix script** for a table that still starts VPMU the old way, with Undo
- ▶️ **Play** any installed table in VPX 10.9 from the page
- 🛡️ **Safe**: your files are copied, never moved or written over, and what is replaced is backed up first
- 💾 **Remembers** your filters, choices and folders
- 🔄 **One-press update** from the page

---

## 📚 Table of Contents

- [Screenshots](#-screenshots)
- [Quick install](#-quick-install-5-minutes)
- [What's new](#-whats-new)
- [Tables](#-tables)
- [Install a new table](#-install-a-new-table)
- [Setup & Maintenance](#%EF%B8%8F-setup--maintenance)
- [Safe by default](#%EF%B8%8F-safe-by-default)
- [What you need](#-what-you-need)
- [Command line](#%EF%B8%8F-command-line)
- [Notes](#-notes)
- [Credits](#credits)

---

## 📸 Screenshots

The screenshots show a made-up vPin.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="screenshots/tables.png"><img src="screenshots/tables.png" width="100%" alt="Tables: versions and status, with filters"></a><br><sub>Tables: versions and status, with filters</sub>
    </td>
    <td width="50%" valign="top">
      <a href="screenshots/table-row.png"><img src="screenshots/table-row.png" width="100%" alt="One table opened: what it needs and what to do about it"></a><br><sub>One table opened: what it needs and what to do about it</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="screenshots/install.png"><img src="screenshots/install.png" width="100%" alt="Install a new table: the files found, and the steps"></a><br><sub>Install a new table: the files found, and the steps</sub>
    </td>
    <td width="50%" valign="top">
      <a href="screenshots/setup.png"><img src="screenshots/setup.png" width="100%" alt="Setup and Maintenance: each part with its state, the Workspace open"></a><br><sub>Setup &amp; Maintenance: each part with its state, the Workspace open</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="screenshots/whats-new.png"><img src="screenshots/whats-new.png" width="100%" alt="What's new: changes to tick off, and updates"></a><br><sub>What's new: changes to tick off, and updates</sub>
    </td>
    <td width="50%" valign="top"></td>
  </tr>
</table>

---

## 🚀 Quick install (5 minutes)

1. Start **Visual Pinball X 10.9** once and quit it, if you never have.
2. [Download the ZIP](https://github.com/Ltek/vpmu-manager/raw/release-files/vpmu-manager-latest.zip) and unzip it
   anywhere on the vPin.
3. Double-click **`run_manager.bat`**. A page opens in your browser.

That is all. The app searches every drive for VPX 10.9 (default and Unified layouts, `-PrefPath` and `-Ini` settings),
installs the latest VPMU for each settings folder and turns it on in every settings file. The first search of large
drives takes a few minutes. An old copy of VPX 10.9 with its own settings folder gets VPMU too.

---

## 📰 What's new

The app opens on this page.

After **Refresh All**, this tab lists what changed since you last marked it read, each item with a tick box:

- tables that stopped working, for example after a VPMU update
- your games with a newer version in VPMU, or newer software from the maker
- games and versions VPMU added or dropped, and the new release's notes that mention your games
- a game you do not have yet, newly found on VPUniverse

A game you already have is marked with a **You have it** chip.
- the VPUniverse file for a table you already matched was updated, whether you have it or not

**Refresh What's New** at the top reads VPMU, the makers' pages and VPUniverse again (the same as **Refresh All**),
and says when that was last done. Each part (Your tables, New in VPMU, Workspace files, ...) starts closed and opens
from its heading, which says how many items it holds; the app remembers the ones you opened. Tick the items you are done with and press **Mark Read**: those stay hidden until something newer replaces them (a
newer version of the same game, for example), and the rest stay. **Tick All** and **Tick None** tick or clear every
item.

**Update all**: **List the tables to update** lists every installed table with a newer set in VPMU. Each uses a file from your workspace folder,
else the maker's direct download; a game that has neither says why. A table whose script asks for the old version is
changed to use the new one (with Undo).

**Workspace files**, a part of this page, lists what is in your workspace: a folder you choose for table files, maker
downloads and ROM files. Set it under **Setup & Maintenance** (the default under **Folders and options**; a different
folder saved in the Workspace section is used until you press **Reset to default**). The app looks there
each time it starts, and when you press **Refresh**. Every file is matched to its game and marked:

- **New**: not seen before, until you press **Mark as seen**
- **Not installed**, **Update** or **Table installed**: what the file can do for you. Its button fills in the installer
  with every file you have for that game
- **Installed** or **Already have**: nothing to do

Files are only read, never moved or deleted. **Update all** looks in the workspace first.

---

## 📋 Tables

Every table VPMU supports, and makers' titles it does not, with your ROM version, VPMU's and the maker's latest.

- **Filters**: by maker (Stern split into SPIKE 1, 2 and 3) and by status, plus a search box. Stern SPIKE 1 games are
  listed too: PinMAME plays them, and VPMU's app builds their sets.
- **Quick filters**, above Makers: **Available to Install** (not installed, VPMU supports it, the maker's download is
  there, and there is a real matched table on VPUniverse), **Ready now** (nothing left to fetch), **Needs attention**
  (a problem, an outdated script, or the maker has newer code than VPMU's set), **No key needed** (not installed and
  its update is not encrypted). Picking one clears the search box and replaces Makers and Status for
  as long as it is on (both go dim, saying so); click it again, click a maker or status pill, or type a search to
  go back to them.
- **Install**, **Update**, **Repair**, **Add the ROM set** or **Add the table** is on each row, beside its status.
  When the app already found the game's table, the installer opens with its folder filled in as the **Existing
  Table Folder** (and its .vpx as the Table File), saying it was found there.
- **Open a row** to see what the table needs and the rest of its buttons.
- **Installed** marks a table that is set up. **Ready** appears beside **Update available** when the app has what the
  update needs: the maker's download, or the file in your workspace.
- **ROM built, not in place**: the table needs its ROM set, and the set was already built but never reached the
  table's folder. It may be left in the download folder's `ready` folder, or kept in the app's roms folder (built
  before there was a table). Only a set that looks whole counts (a ZIP that opens, with files in it). Such a table
  is listed under **Needs attention**. **Put in place** (**Put the built ROM set in place** in the open row) copies
  it into the table's `pinmame\roms`; a copy left in `ready` is then removed. **Rebuild the ROM set** downloads and
  builds it again instead. Adding a ROM set otherwise uses a set built before, and a maker's file already downloaded
  is used without downloading it again.
- **Play** starts an installed table in VPX 10.9.
- **NIX** / **INI** in the **Features** column mark a table that has those files. **Needs NIX** / **Needs INI** show when the game's screen would
  not appear on the DMD screen without one.
- **Do Not Track**, **Hide** and your own notes.
- **Fix script**: a table that loads `spike2.vbs` or `cgc.vbs` itself still runs, but VPMU will drop that way of
  starting. The app writes `<table>.vbs` beside the table with that one line replaced; VPX runs it instead of the script
  in the `.vpx`, which stays as it is. **Undo script fix** removes it. Play a game afterwards to check the table, and
  undo the fix before you replace the table with a newer version.
- **The table on VPUniverse**: the **VPUniverse** column links each VPMU game to its table file's own page there,
  with that file's version and the day it was last updated (its title, and where that newest version was found, are
  in the link's tooltip, so you can check it is really the right one). A file whose VPUniverse page names the ROM set
  it runs (King Kong's "Premium" file runs `kkong_101h`, VPMU's LE set) goes on the row that owns that set; otherwise
  a file goes only on its own edition's row
  (LE, Pro, Premium, Home Edition, as its title, link or the spreadsheet says): a Pro table shows no link when only the
  LE is on VPUniverse. **Edition?** marks a file that does not say which edition it is; **Premium**, a Premium file
  shown on the LE (Stern's Premium and LE run the same software) when VPMU lists no Premium. Four sources are read, and the newest release
  of each file wins, by version first and by date when one has none: VPUniverse's own page of files tagged `vpmu` in
  VPX - Pinball Tables, VPUniverse's RSS feed, the [Virtual Pinball Spreadsheet](https://virtualpinballspreadsheet.github.io/)
  (what VPin Studio's update notices use) and a list bundled with each release. VPUniverse refuses its pages to some
  computers (a Cloudflare challenge); the others still work there, and the line above the table says which were read
  and when. **Open VPUniverse (vpmu tables)** opens that page in your browser; **Import a saved VPUniverse page...**
  reads one you saved there (Ctrl+S), as if it had been downloaded. **What's new** says when that file's version or
  post date changes since you last looked, whether you have the table yet or not. Open the
  row for a search instead (not a guaranteed find, and it may show another result alongside the real one) when no
  table there is matched to the game.

---

## 📦 Install a new table

Choosing an **Existing Table Folder** fills in **Table File** with its `.vpx`.

**Folder to look in** starts as your workspace folder. Choose a game, or set another folder, and the app finds the table, the maker file and a ready ROM set there and fills them in. With
several games in the folder, choose the game. Or tick what you have and point to it:

| Choice | What it is |
|---|---|
| **Table File** | A `.vpx`, or a ZIP, 7z or RAR holding it. For one cut into parts, choose the `.001` |
| **Maker File** | The game software you downloaded from the maker. **Browse** lists only the kind of file that maker gives out (Barrels of Fun's `.fun` or its `BOF_<game>_<date>.zip`, American Pinball's `.pkg`, Stern's `.spk`, `.img`, `.iso` or ZIP, ...); tick **Show all files** in the picker to see everything |
| **Premade ROM file** | A `<set>.zip` VPMU can already use |
| **Existing Table Folder** | The table's folder under Tables |

When it finishes, each step has its own line that starts with **SUCCESS** or **FAILED**, so a table that was copied but could not be added to Popper shows both.

Paths can be on a network share: in the picker, type or paste `\\nas\share\folder`. The app lists the steps, and
anything in the way, before you press **Start**. There you can change the **Table name**, the table folder and switch
off adding to Popper. The table name is filled in from the table file and names the folder, the files and the Popper
entry. A table folder outside every Tables folder VPX uses is refused, so a network path or a folder picked by hand
cannot install a table where Popper or VPX would never see it. It then:

- uses your table folder, or makes `<Tables>\<table name>` and copies the table into it
- applies a table patch (`.dif`, as the VPURemix System publishes) found beside the `.vpx` or in the same ZIP. The
  patched table is a new file named after the patch. A patch fits only the exact table version it was made for, so play
  a game afterwards
- copies the files that come with the table (`.nix`, `.ini`, `.vbs`, `.directb2s`). A `.nix` or `.ini` with another name
  is offered and renamed. A different one already in the folder is kept unless you choose the new one
- takes your ROM set, builds it with VPMU from your maker file, or downloads from the maker first
- for the games that also need Unity, Python or Godot, names the download and its size and asks before VPMU fetches it
- puts the set in that folder's `pinmame\roms`, where VPMU looks for it
- for a table that used the shared roms folder until now, copies that game's saved scores and settings along, since
  VPMU reads them from the table's folder from then on
- when another roms folder on the same drive already has the set, links it, so it takes no extra space
- writes the `.nix` / `.ini` the game's screen needs on the DMD screen
- adds the table to PinUP Popper and has VPMU check it

Games whose update is encrypted are marked **Needs key** on **Tables** before you start. You get the key yourself; a
ready ROM file needs none.

**Install even if the version differs** takes another version than the table asks for, and changes the table's script
(in a `.vbs` beside it, with Undo) to use yours.

The app installs VPMU tables only: the table's script has to name a ROM set VPMU supports.

---

## ⚙️ Setup & Maintenance

Each section shows its state while closed.

- **VPMU**: version, release notes and repair.
- **Visual Pinball X 10.9**: every install found, with its settings folders and files.
- **PinUP Popper**: adds or repairs the "Visual Pinball X 10.9" emulator and launch scripts, after a database backup.
  **Not in Popper** lists every table in that emulator's games folder that Popper does not have yet (one under another
  emulator, or with a name already used, is shown but not offered); tick which ones to add.
- **VPMU's checks**, with fixes.
- **Disk space**: each VPMU ROM set with its size. A second copy of a set on the same drive can share one copy, and an
  old version that no table asks for can be deleted.
- **Workspace**: the workspace folder. It is flagged only when the folder itself cannot be reached or read; its files
  are listed on [What's new](#-whats-new).
- **Score backups**: back up every game at once. A game's backups are restored from its row on **Tables**. The app also
  backs up an installed game before it installs or updates it.
- **Folders and options**: where downloads go, where new table folders are made, and more folders to look for tables
  in. A table on a network path to this same cabinet is matched to its local folder by itself; if it is not,
  "This computer's own network name" says what to match. **Before building a ROM set, use one already built or
  downloaded** (on by default) is the switch for **ROM built, not in place** above.
- **Running from another computer**: fill in the cabinet's folder as the cabinet has it (`C:\vPinball`) and the same
  folder over the network (`\\ARCADE-PIN\vPinball`). When the app is started from its folder through the network,
  it sees that its own folder is under the network one, and then:
  - looks at the cabinet through the network folder, not the other PC's own drives;
  - writes the cabinet's own paths into VPX, Popper and VPMU's settings, since those run on the cabinet;
  - keeps what it finds apart from the cabinet's own runs;
  - turns **Play** off, because it would start VPX on the PC you are sitting at.

  The top of the page says when it is running over the network.
- **Report and history**, for troubleshooting.

**Updates**: later starts do not go online. **Refresh All** installs a newer VPMU and reads the makers' versions.
**Check for app update** installs a newer VPMU Manager and restarts it, running a **Refresh All** by itself once it
is back. To do both at every start, tick "Check for updates when the app starts" (off by default).

The check at start waits 3 seconds first, so the page is up before it begins; change the wait next to that tick
(0 to 60 seconds). **Cancel** in the bar at the top stops a check at its next step and keeps what the last check
found; pressed during the wait, it skips the check.

---

## 🛡️ Safe by default

- Your files are copied, never moved or written over.
- A file that is replaced, and Popper's database, are backed up first.
- Script fixes go in a `.vbs` beside the table and can be undone. The `.vpx` is not edited.
- No download starts without room for it: the drive needs the download plus what is unpacked and built from it,
  with at least 10% to spare, and a ROM set is only copied to another drive that has its size and 10% free. It says
  how much is needed and free, and to point **Maker downloads** at a drive with room.
- A download the app made is deleted once its set is built, unless you choose to keep it.
- A key for an encrypted update is used once and not saved.

| Folder | Holds | Delete it? |
|---|---|---|
| `downloads` | Maker software and VPMU's setup (you can point maker downloads elsewhere) | Yes, any time |
| `roms` | ROM sets built before you had the table | Only once they are in a table folder |
| `score-backups` | Backups of scores and settings | No |
| `data` | Settings, Do Not Track, notes, history, logs | No |

---

## 🧩 What you need

- Windows with **Visual Pinball X 10.9**
- Your own tables and game software. No ROMs, game software, keys or tables come with VPMU or this app
- The maker's software: downloaded for you for Stern, Spooky, Chicago Gaming, Dutch Pinball and Barrels of Fun
  (Labyrinth, Dune, Winchester Mystery House) where the maker links it. The others give a link only
- The Big Lebowski also needs a ZIP of the machine's game folder, and Alien the maker's disc image
- **PinUP Popper** is optional

---

## ⌨️ Command line

```
run_manager.bat                    the page
run_manager.bat --no-browser       start without opening the browser
run_manager.bat --port 8080        a fixed port
run_manager_console.bat            with a console window that shows what the app prints
```

---

## 📝 Notes

- Media (wheels, videos) is not handled.
- To troubleshoot, run `run_manager_console.bat`, or use **Save report** under Setup & Maintenance. History and logs are
  in the `data` folder.
- What changed in each version: [CHANGELOG.md](CHANGELOG.md).

---

## Credits

[VPMU](https://github.com/VPMUnleashed/vpmu) by VPMUnleashed does the emulation, its own setup does the install and its
app builds the ROM sets. The `.vpx` reader is from [sharkusk/vpx109-migrator](https://github.com/sharkusk/vpx109-migrator)
(MIT); the Popper and layout code is the VPX Migration Wizard's. The patch format is
[JojoDiff](https://jojodiff.sourceforge.net/). Made by [LTek](https://github.com/Ltek). Not affiliated with
VPMUnleashed or any pinball maker.
