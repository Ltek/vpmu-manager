# Changelog

## v2027.01.01.91

- **The look of VPX Screen Manager**: each part is a card with an accent edge, with plain headings (no capitals) and
  the same type, on every page.
- **What's new**:
  - the parts start closed; the app remembers the ones you open;
  - **Refresh What's New** at the top reads VPMU, the makers' pages and VPUniverse again (the same as Refresh All),
    with when that was last done;
  - **Find updates** under Update all is **List the tables to update**, with a line saying what it lists.
- **ROM built, not in place**:
  - such a table is under **Needs attention** and counts on the Tables card;
  - the row shows one chip (no **Needs ROM** beside it) and one button, **Put in place**;
  - in the open row, **Put the built ROM set in place** comes first, and **Add the ROM set** is now **Rebuild the ROM
    set**, which builds it again instead of using the built one;
  - a set counts as built only when it looks whole (a ZIP that opens, with files in it), so a build that stopped
    half way is not offered.

## v2027.01.01.90

- **What's new**: each item's **Show** button is a magnifying glass, at the left after its tick box, so the texts line
  up. It still opens the game on Tables.

## v2027.01.01.89

- **What's new**: each part (Your tables, New in VPMU, VPMU, ...) folds open or closed from its heading, which shows
  how many items it holds. The app remembers the ones you closed.
- **Workspace files are on What's new again**, as a part of their own ("Workspace files", with how many are new), and
  the What's new card says how many new files the workspace has.
- **Setup's Workspace section holds only the folder.** It is flagged only when the folder itself cannot be reached or
  read, not for a file whose game is not fully installed (that is a table matter).

## v2027.01.01.88

- **A pause before the check at start**: 3 seconds by default, so the page is up first. Change it under Setup &
  Maintenance, next to "Check for updates when the app starts" (0 to 60 seconds).
- **Cancel works during a check.** Before, only the VPUniverse read and an install looked at it, so the check at
  start ran on. Now every step of a check does: it stops at the next one and keeps what the last check found (an
  install of VPMU itself is not stopped half way). Pressed during the pause at start, it skips the check. The bar is
  also no longer rebuilt every second, which could swallow the click on its Cancel button.
- **What's new**: "(you have this game)" is a **You have it** chip instead of text.

## v2027.01.01.87

- **Running from another computer.** Two settings under Folders and options: the cabinet's folder as the cabinet has
  it (`C:\vPinball`) and the same folder over the network (`\\ARCADE-PIN\vPinball`). When the app's own folder
  is under the network one, it runs "over the network":
  - it searches the cabinet through that folder, not the other PC's drives or `%APPDATA%`;
  - `C:\vPinball\VPinballX` and `\\ARCADE-PIN\vPinball\VPinballX` are one install, not two;
  - Popper's launch scripts are checked and repaired with the cabinet's own paths, so a correct script is no longer
    called wrong;
  - the drive search, the last check and the table cache are kept apart (`-network.json`) from the cabinet's runs;
  - **Play** is off, and the top of the page says where it runs.
- **Fixed**: switching off **Before building a ROM set, use one already built or downloaded** (new in .86) answered
  "Unknown setting" and stayed on.
- **Fixed**: the example under "More folders to look for tables in" lost its backslashes.

## v2027.01.01.86

- **A ROM set built before is found.** When a table needs its ROM set and the set was already built (left in the
  download folder's `ready` folder, where a build whose last step did not run leaves it, or kept in the app's roms
  folder), the row says **ROM built, not in place** and **Put the built ROM set in place** copies it into the table's
  folder. A copy left in `ready` is then removed. **Add the ROM set** uses such a set too, instead of downloading and
  building again, and says when the maker's file is already downloaded. It can be switched off under Folders and
  options.
- **Tests**: two tests no longer assume the VPUniverse list bundled before 2027.01.01.85's refresh. The .85 package
  was built before that refresh, so it still carries the older list; this release has the new one.

## v2027.01.01.85

- **What's new: tick off items one at a time.** Each item has a tick box. **Mark Read** hides the ticked items until
  something newer replaces them, and leaves the rest. **Tick All** and **Tick None** tick or clear every item.
- **Workspace moved to Setup & Maintenance.** The workspace folder and its files are a section there, with its own
  **Mark as seen**; What's new no longer shows them.

## v2027.01.01.84

- **A crash's details are kept.** When a step fails with an error the app did not expect, where it happened is now
  written to the history, so **Save report** holds it. The app runs without a console window, so these details
  were lost (installing Scooby-Doo stopped with only "MemoryError").
- **Needs INI no longer blames MediaLoop** for a VPMU game with its own `.nix`: MediaLoop 2027.01.01.9 leaves such a
  DMD screen to the `.nix` whatever its priority, and its priority above Nixie is what puts a FullDMD video behind an
  ordinary table's DMD, so it stays. A PuP pack or the B2S backglass is still reported.
- **The note says what to set and why**: "Nixie's priority is too low: it is 30, and the PuP pack (40) would draw on
  the DMD screen instead. Set Priority.Nixie = 50 under [ScoreView] in <table>.ini so the game's own screen fills the
  DMD screen (Write the screen files does it)."

## v2027.01.01.83

- **A VPMU game's own screen wins the DMD screen over MediaLoop and a PuP priority.** Batman 66 SLE's screen was drawn
  small, in MediaLoop's DMD box over a video: MediaLoop (switched on, priority 35) and the table's own
  `Priority.PUP = 40` outranked Nixie (30), which draws the game's screen from the `.nix`. The check only counted
  MediaLoop with a video in the table's own `medias` folder, and a PuP pack only by the game's set names. Now
  MediaLoop counts whenever it is on, and a PuP priority in the table's `.ini` counts too, so the table shows
  **Needs INI**, and **Write the screen files (NIX / INI)** gives Nixie `Priority.Nixie = 50`, as the tables that
  already work have.

## v2027.01.01.82

- **Batman 66 SLE tables install.** A table that asks for `bm66_114s` stopped with "The files gave bm66_114h, and this
  table needs bm66_114s". VPMU 1.4.6 plays the SLE from the LE's files (the same card: `#define rom_bm66_114s
  rom_bm66_114h` in its source, and it takes `bm66_114h`'s zip and `bm66_114h_tv` when there is no `bm66_114s` of
  its own), so the LE's set now goes in as VPMU builds it: no renaming, no script change, no tick box. On Tables such
  a table counts as installed with `bm66_114h`.
- The list of VPMU's sets bundled with the app (used offline) is 1.4.6's: 115 sets, with Predator, Alien 4.14,
  Heighway's Alien, Batman 66 SLE, Dune, Winchester Mystery House, Fathom Revisited and a Jurassic Park MOD.

## v2027.01.01.81

- **Free space is checked before any download.** The drive must have room for the download and for unpacking and
  building the ROM set from it (about the download's size again), with at least 10% to spare; otherwise nothing is
  fetched and the message says how much is needed and free, and to point **Maker downloads** at a drive with room.
  Batman 66 LE's 7.5 GB card image used to download onto C: and only then fail ("the set needs 5843 MB; C:\ has
  5307 MB free"). A download already there is checked for the build the same way, and a built set is only copied
  to a table on another drive that has its size and 10% free. VPMU's and the app's own updates are checked too.

## v2027.01.01.80

- **The installer fills in the table the app found.** Opened from a game's row (Add the ROM set, Update, ...), it
  ticks **Existing Table Folder** with that table's folder and its .vpx as the Table File, and says it was found
  there, so you see where it is. With several copies, the first is filled in and the note says so.

## v2027.01.01.79

- **A VPUniverse file that names its ROM set goes on that set's row.** The bundled list now keeps the ROM set each
  file's own page names (9 of the 15 do). King Kong's file is titled "Premium" but runs `kkong_101h`, VPMU's LE set:
  it is matched to the LE by that, never the Pro.
- **Install, Update, Repair, Add the ROM set and Add the table are on the table's own row**, beside its status, not
  only inside the opened row.

## v2027.01.01.78

- **VPUniverse files go only on their own edition's row.** A Pro table used to show the LE file's link and version
  (many Pro tables are not on VPUniverse; their LE is). The edition is read from the file's title, its link, or the
  Virtual Pinball Spreadsheet's edition field. A file that does not say its edition (Deadpool's) is marked
  **Edition?** on each; a Premium file is shown on the LE, marked **Premium**, when VPMU lists no Premium.
- A file goes only to the game whose whole name it carries (James Bond 007 LE's file no longer also lands on James
  Bond 007 60th Anniversary).

## v2027.01.01.77

- **VPUniverse links work on a computer VPUniverse's pages refuse** (a Cloudflare challenge, HTTP 403, as on the
  user's cabinet). Four sources are read and merged, and the newest release of each table file is what the
  VPUniverse column shows: VPUniverse's own vpmu page (when it answers), its RSS feed (files naming VPMU), the
  Virtual Pinball Spreadsheet database (what VPin Studio uses; on GitHub, never challenged) and a list bundled with
  each release. A higher version always wins; the date decides only when one has no version (a later date with the
  same version is an edited listing, not a new file, and no longer shows as an update in What's new).
- **Open VPUniverse (vpmu tables)** and **Import a saved VPUniverse page...** buttons at the top of Tables.
- Better matching: "Scooby-Doo, Where Are You!" finds VPUniverse's "Scooby-Doo", and a file goes only to the game it
  names best (Infinity Quest's file no longer lands on Avengers The Pin too).

## v2027.01.01.76

- **VPUniverse is read again every time the app starts**, not only on Refresh All, so a saved copy is never what
  a fresh start shows. If that read fails (no internet, say), the last good copy is kept, so the links stay.
- **A slow or silent VPUniverse can no longer hold up the start.** The check waits for it at most 25 seconds (10 per
  page), then goes on with the saved links and says on Setup & Maintenance that it was skipped. Cancel stops it too.
  Only the search page is read when it has tables; the tag page is a fallback. Each read's time is in the history.

## v2026.12.31.75

- **VPUniverse links now reach your cabinet.** The app kept its first VPUniverse read, which the older parser had
  read as zero tables, and used it on every start without Refresh All, so no row ever got a link. A read made by
  an older parser is now done again, and a failed read never replaces a good one.
- **One page with every table**: VPUniverse's own search for files tagged vpmu in VPX - Pinball Tables (node 82),
  with no search text, read together with the tag page.
- **VPUniverse column** in the table list: the link to the table file's own page, its version and the day it was
  last updated. The line above the table says how many tables were read and when, or why not.
- **Features column**: the NIX and INI chips are in their own column.

## v2026.12.31.74

- **Fixed VPUniverse matching failing silently for real games**, including Elvira's House of Horrors linking to
  the bare tag page instead of her own file. The app fetches VPUniverse's tag page with no login, which renders
  different, differently-quoted markup than the logged-in copy this was built and tested against; the fetch
  succeeded with no error, so nothing was reported, and every row fell back to "no match". The page is now read
  the same way regardless of quoting or attribute case, confirmed against the real live page. A page that is read
  successfully but still recognises nothing now shows as a problem on Setup & Maintenance, instead of staying silent.

## v2026.12.31.73

- **Catches when a table's VPUniverse file is updated.** The tag page already carries each file's own version
  string and its last-posted date; both are now read and compared to what was seen last time. A matched table's
  row shows them beside its VPUniverse link, and **What's new** gets a new "VPUniverse file updated" section,
  whether you already have the table installed or not.

## v2026.12.31.72

- **Fixed the VPUniverse link not showing**: it used to be a bare link emoji, which rendered as an empty box on a
  font with no emoji glyph; it is now the plain word "VPUniverse", always visible.
- **Removed the word-guessing search-link fallback** for a game with no real VPUniverse match: it searched by a
  single word from the name, which could bring back an unrelated table (confirmed: "Knight" found "Scooby-Doo",
  whose own description happens to mention "Black Knight"). A row with no real match now links to VPUniverse's
  own vpmu-tagged list to look by hand, never a guessed search.
- **Quick filters no longer leave Makers and Status looking like they still apply**: while one is picked, both
  go dim with a note that they are not in effect; clicking a maker, a status chip, or typing a search clears the
  quick filter so they are live again.

## v2026.12.31.71

- **A link to the table's real VPUniverse page now shows right in the table list**, not only after opening the row.
- **Available to Install** now needs a real matched VPUniverse table, not a plain search, and the maker's download.
- **Needs key** / **Needs 2 keys** moved from the table's own name into the Status column.
- **What's new** now also says when a game you do not have yet is newly found on VPUniverse.

## v2026.12.31.70

- **The table's real VPUniverse page, not just a search**: VPUniverse's own "vpmu" tag list (its VPX - Pinball
  Tables) is read and matched to each game by name; its own title is shown, so you can check it is really the right
  one. Falls back to the earlier search only when no table there is matched. Fixed along the way: a plain word
  match wrongly matched Evil Dead to someone else's Deadpool listing ("dead" is inside "deadpool").
- **A quick filter now also clears the search box**, not only Makers and Status.

## v2026.12.31.69

- **Quick filters** on Tables, above Makers: **Available to Install**, **Ready now (nothing to fetch)**, **Needs
  attention**, **No key needed**. Picking one takes over from Makers and Status for as long as it is on.

## v2026.12.31.68

- **Search VPUniverse for the table**: on a VPMU-supported game's row, a link to a search for the table file on
  VPUniverse (its VPX - Pinball Tables category, tagged `vpmu`). Confirmed against the live site: a full name finds
  nothing there; the one word most likely to (the longest) is used instead, which can bring in another result too.

## v2026.12.31.67

- **The real cause of the duplicate table**: a table reached by this same cabinet's own network name
  (`\\ARCADE-PIN\...`), not a mapped drive, is now matched to its local folder by itself. "This computer's own
  network name" under Folders and options is there for when that guess needs help.
- **"More folders to look for tables in"** has a visible label and an example, not only a placeholder.

## v2026.12.31.66

- **Fixed at the real source this time**: `vpx.under()`, which decides whether an installed table's folder is
  already inside a known Tables folder, now recognises the same network-path and mapped-drive spellings 2026.12.31.65
  only taught `find_tables` about. A folder saved under Folders and options that turns out to be a known one under
  another name (confirmed: Galactic Tank Force's network-path entry) is now also removed automatically on the next
  check, not kept forever as a second, separate folder.

## v2026.12.31.65

- **A table is no longer counted twice** when two configured Tables folders are really the same place (a local path
  and the same machine's share over the network, say): the same mapped-drive and network-path matching already used
  for PinUP Popper's games folder now also applies here.

## v2026.12.31.64

- **Fixed the certificate fix for real installs, not just reading a maker's page**: downloading the maker's own
  software (what an install actually does) went through a different, un-fixed path and still failed with
  "certificate verify failed" even after 2026.12.31.61/62. Confirmed against American Pinball's real download.
- **A successful read of the makers' pages is now logged too** (under Report and history), not only a failed one.

## v2026.12.31.63

- **Check for app update** now runs **Refresh All** by itself once it restarts into the newer version, instead of
  showing whatever was last checked before the update.

## v2026.12.31.62

- **A chain missing more than one certificate is now completed fully**, not just the first link (confirmed:
  americanpinball.com's own intermediate also needed one more above it). A "Not read" problem now carries the time
  it was found. A game whose maker page could not be read just now says that, not that the maker has no download.

## v2026.12.31.61

- **A maker's page that does not send its own certificate chain fully** (American Pinball's: confirmed against the
  live site) is now read the same way a browser does: the missing certificate is fetched from the address the site's
  own certificate names for it, and the completed chain is verified properly, not skipped.

## v2026.12.31.60

- **A page or download that fails with a certificate error now says more**: whether the connection and handshake
  themselves work, and that the site most likely is not sending the certificate(s) between its own and a trusted
  root (something a browser can sometimes paper over and this app cannot), instead of only the raw SSL error.

## v2026.12.31.59

- **Fixed the certificate fix itself** (2026.12.31.57 did not work): every certificate in Windows' own CA and ROOT
  stores is now tried, converted the way the rest of Python expects, instead of only the ones the previous build
  wrongly filtered out. Confirmed against a cabinet's own "self-signed certificate in certificate chain" error.

## v2026.12.31.58

- A saved copy of American Pinball's update page is kept as a test, so the Maker File picker's reading of it stays
  checked even when the live page cannot be reached.

## v2026.12.31.57

- **A maker's page or download that failed with "self-signed certificate in certificate chain"** (security software
  that inspects HTTPS, with its own root certificate only in Windows' own store) is now read with that store's
  certificates added, not only the defaults. Affects reading the makers' pages and every maker download.

## v2026.12.31.56

- **Not in Popper** on PinUP Popper (Setup & Maintenance): every table in the VPX 10.9 emulator's games folder that
  Popper does not have, ticked by default, with **Add to Popper** to add them (the ROM from the table's own script,
  when it finds one). A table already in Popper, under another emulator, or with a name already taken, is shown but
  not offered. Adding is one backed-up transaction; the backup is put back if the check afterwards fails.

## v2026.12.31.55

- **A table folder outside every Tables folder VPX uses is blocked**: Start stays off, with the Tables folders it
  checked against, until you choose one of them or add the new one under Folders and options. This catches a folder
  still on a network share, picked by hand or left over from "Put it in another folder...".

## v2026.12.31.54

- **The Maker File picker shows only the files that maker gives out.** For Barrels of Fun that is the `.fun` file or its `BOF_<game>_<date>.zip`; American Pinball `.pkg`; Stern `.spk`, `.img`, `.iso`, ZIP or 7z; Chicago Gaming `.img`, ZIP or 7z; Pedretti `.code` or ZIP; Spooky `.pkg`, ZIP, 7z or the game's own ending (`.ed`, `.scooby`, `.beetlejuice`); Dutch Pinball and HEXA `.zip`; Pinball Brothers, Heighway and Haggis `.iso`, `.upd`, `.img`, `.gz` or ZIP. A maker not on the list shows every file, and **Show all files** in the picker shows everything. Folders are always listed.
- **A file of the wrong kind is caught in the plan.** A picture, a `.vpx` or a text file chosen as the maker's file is refused with the maker's name; another ending only adds a "Check:" line, since the builder says if it cannot use the file.
- **The result of an install lists each item on its own line, starting with SUCCESS or FAILED.** A table that was copied and built but not added to Popper now shows the successes and the failure apart, and the box is yellow instead of green when something failed.
- **Popper's games folder is found when the table is on a network drive.** A games folder written as a mapped drive (`Z:\...`) now matches the same table chosen as `\\nas\...`, and the other way round. When the table really is outside every games folder, the message names the games folders Popper has instead of saying one is missing.

## v2026.12.31.53

- **Save report** and **Copy report** are now on a failed job's own error message too, not only on Setup & Maintenance.

## v2026.12.31.52

- An eye button beside a key or passphrase box shows what you typed, so you can check it before pressing Start.

## v2026.12.31.51

- For Barrels of Fun games the boxes say what goes in them: **Passphrase**, and for Dune and Winchester Mystery House
  also **Game key** (64 characters).

## v2026.12.31.50

- **Check again** is now **Refresh All**, a small button beside **Tables**.
- After a refresh or any other job, an open install works out its steps again, so it no longer shows the old ones.

## v2026.12.31.49

- A key box has a colored border while it is empty and the game you are installing needs it.

## v2026.12.31.48

- **Barrels of Fun**: Dune and Winchester Mystery House software is now downloaded for you, as Labyrinth's already was.
  The app reads each game's update page, unpacks the ZIP and builds from the file inside. A ZIP you downloaded yourself
  works as the Maker File too. Press **Check again** to see the new downloads.

## v2026.12.31.47

- **Table name** when installing a new table: filled in from the table file, and yours to change. It names the table's
  folder, its files and its entry in PinUP Popper. A table already in its folder keeps its file names.
- The app always opens on **What's new**.

## v2026.12.30.46

- **Default workspace folder** under Folders and options. A different folder saved on What's new is used until you press
  **Reset to default**.

## v2026.12.30.45

- The ROM set is found in more tables: under another variable than `cGameName`, or through an `alias.txt`.
- A table whose script names no VPMU set no longer stops the ROM from being built: with the game chosen, tick
  **Build the ROM even though this table does not name it** (no tick needed when the table starts VPMU itself).

## v2026.12.30.43

- **Folder to look in** starts as your workspace folder, and the files for the chosen game are filled in from it.
- A maker file whose name does not hold the game's name (`tank-gamecode_...` for Galactic Tank Force) is matched.

## v2026.12.30.42

- Choosing an **Existing Table Folder** fills in **Table File** with the `.vpx` in it.

## v2026.12.30.41

- When a table is refused because of its script, the message says which ROM set the script asks for and which set the
  game needs.

## v2026.12.30.40

- A table that is set up shows **Installed**. **Ready** now means an update whose files the app has.
- **Setup & Maintenance** moved to the right of the header, with a grey border while nothing needs attention.
  **What's new** has a green border while something is new.

## v2026.12.30.39

- **Workspace folder** on What's new: every table file, maker download and ROM file in it is matched to its game and
  marked New, Not installed, Update, Installed or Already have. It is checked at each start and with **Refresh**, and
  replaces **Ready to add**.

## v2026.12.30.38

- Games with an encrypted update are marked **Needs key** (or **Needs 2 keys**) on Tables, before you try to install.
- Dune and Winchester Mystery House are recognized as encrypted, and can be given their second key.

## v2026.12.30.37

- American Pinball: the latest version and direct download of each game are read from the maker's updates page.

## v2026.12.29.36

- **What's new** tab: what changed for your tables, what VPMU added or dropped, and tables that stopped being Ready,
  until you press **Mark as seen**.
- **Update all** installed tables that have a newer version in VPMU.
- **Ready to add**: games you have not set up whose files are already in your download folder or the last folder looked in.
- **Score backups**: back up and restore each game's scores and settings; done by itself before an install or update.
- **Disk space**: the size of each ROM set, sharing of duplicate copies, and deleting old versions no table uses.

## v2026.12.29.35

- A table with no roms folder of its own no longer shows **Ready** when its ROM set is only in another table's folder.
  The copy button gives it the set.
- When a table gets its own `pinmame\roms` folder, the game's saved scores and settings are copied from the shared
  folder, which VPMU no longer reads for that table.
- A set that another roms folder on the same drive already has is linked instead of copied, so it takes no extra space.

## v2026.12.28.34

- A `.nix` made for another screen size is reported and rewritten for Spooky's games too (1280x720), including one
  that came with the table.

## v2026.12.28.33

- A game that needs an extra download (Unity, Python or Godot) says exactly which and how big, with the tick box right
  in the install steps.

## v2026.12.28.32

- A ZIP or 7z cut into parts (`.zip.001`, `.002`, ...) can be the Table File: choose the `.001`.

## v2026.12.28.31

- **Install a new table** can apply a table patch (`.dif`): put it beside the `.vpx` (or in the same ZIP). The patched
  table is a new file named after the patch; your original is not changed.

## v2026.12.28.30

- **Install a new table** has a **Folder to look in**: the app finds the table, the maker file and a ready ROM set there
  and fills them in. With several games in the folder, choose the game first.
- The choices are now **Table File**, **Maker File**, **Premade ROM file** and **Existing Table Folder**, in that order.

## v2026.12.28.29

- Chicago Gaming software comes from their help article, which has all the games: **Pulp Fiction 1.04** (was 1.02) and
  **Cactus Canyon 1.1.7** (Lyman Sheats), which had no download before. The game pages are used if the article changes.
- **Attack from Mars** and **Pulp Fiction** downloads are offered again: their version was written another way than VPMU's.

## v2026.12.27.28

- **Browse** for a maker download replaces the file; it added a second one, which VPMU's builder refuses. Several files
  are kept only for the games built from several.
- New **Install even if the version differs**: installs your version and changes the table's script to use it (a
  `.vbs` beside the table, with Undo).
- A failed install brings the installer back as you filled it in.
- The log holds what was asked, what was planned and VPMU's full builder output.

## v2026.12.27.27

- A table you already have shows **Reinstall** instead of **Install this table**; the button otherwise says what is missing (update, repair, ROM set or table).

## v2026.12.27.26

- **Fix script** for a table marked "Table script outdated": open its row. The `.vpx` is not changed; the fixed script is written to a `.vbs` beside it, and **Undo script fix** removes it.
- A table replaced after its script was fixed is marked as a problem, since the old script would still run.
- A script that is not the plain case is left alone.

## v2026.12.27.25

- The Status filters have **All** and **None** buttons, like the Makers filters.

## v2026.12.27.24

- The install plan lists the files that come with a table (.nix, .ini, .vbs, .directb2s) and what happens to each.
- A .nix or .ini with another name is offered; tick it and it is copied under the table's name.
- A .nix named after the table's folder is copied too.
- When the folder already has a different .nix or .ini, choose **Keep mine** or **Use the new one** (yours is backed up).
- An archive holding several tables asks which one.
- Table archives can be 7z or RAR as well as ZIP (7z and RAR are unpacked by Windows' tar.exe).

## v2026.12.27.23

- Filters, the search box, open sections and the tab you were on are kept between starts (they were lost every time).
- The table installer's Browse buttons start in the folder you last picked from, and it remembers "Add to PinUP Popper".
- A folder you type under Setup is saved when you leave the box, with or without its button.

## v2026.12.27.22

- The note for a table with the old script style says it works now; it read like an error.

## v2026.12.27.21

- Install a new table: the Game list has a text search.

## v2026.12.26.20

- Install a new table uses the folder a table already has; before, it could make a second folder named after the `.vpx`.
- A game with more than one copy says so, and each copy shows its own NIX and INI marks.

## v2026.12.26.19

- The app writes the `.nix` (and `.ini` when needed) that shows the game's screen on the DMD screen: in Install a new
  table, and with a button on a table's row. Existing files are backed up first.

## v2026.12.26.18

- Stern SPIKE 1 games (played by PinMAME; VPMU's app builds their sets) are listed, with Stern's other titles marked
  SPIKE 1 or SPIKE 3.
- Maker filter chips, with Stern split into SPIKE 1, 2 and 3.
- Each table shows whether it has a `.nix` or `.ini`, and **Needs NIX** / **Needs INI** when the game's screen would not
  show on the DMD screen without one.

## v2026.12.26.17

- Starting the app no longer goes online, unless you tick "Check for updates when the app starts" (off by default).
  The first run still installs VPMU. **Check again** updates VPMU and reads the makers' versions.
- Changing a setting or installing a table no longer re-reads the makers' pages.

## v2026.12.26.16

- A **Play** button on Ready tables starts them in VPX 10.9 (with `-PrefPath` for a Unified install).

## v2026.12.26.15

- Install a new table: "Plan" is now "Steps". The table folder can be changed, and adding to Popper switched off.

## v2026.12.26.14

- Install a new table: the table file decides the edition. Choosing LE for a table that runs the Pro code (or the
  reverse) switches to the right one and says so, instead of stopping.

## v2026.12.26.13

- Premium rows say "Same software as ... LE" again (they never did with Stern's real page order).

## v2026.12.26.12

- Network folders (`\\nas\share\...`): the file and folder pickers have a box to type or paste a path, list a server's
  shares, and keep the network folders you used as shortcuts.
- A Popper database on a network path opens.

## v2026.12.26.11

- A folder path typed in its field is saved on Enter or on leaving the field.
- "Other VPMU copies" is no longer listed when it only reports the app's own copy for each settings folder.

## v2026.12.26.10

- Maker downloads go to the app's `downloads` folder by default (was `data\downloads\software`); what is already there
  is moved. `data` holds only settings, notes, history and logs. ROM sets built before there is a table go to `roms`.
- The folder fields show the folder in use, ready to edit.

## v2026.12.26.9

- The app no longer checks for its own update at start: use "Check for app update". VPMU still updates at start.

## v2026.12.26.8

- PinUP Popper's database is found by itself (the copy Popper is using); the path box shows only when none is found.

## v2026.12.26.7

- "Check for app update" button: installs a newer VPMU Manager and restarts into it (it still updates at every start).

## v2026.12.26.6

- **Install a new table** (replaces "Add this table" and "Add selected"): tick what you already have (table folder,
  table file or ZIP, ROM set, maker download), see the plan and what stands in the way, then Start.
- ROM sets go in the table folder's own `pinmame\roms`, where VPMU looks. A set that is elsewhere shows as a problem,
  with a button that copies it. Before this, a set could be put where the table did not find it.
- Folders and options: maker download folder, folder for new tables, keep downloads, fetch Unity / Python / Godot.
- A folder picker for every path.

## v2026.12.26.5

- Install and Updates & Maintenance are one page, "Setup & Maintenance", in collapsible sections that show their state
  while closed; only those needing attention open by themselves.
- The VPX Migration Wizard's look: header and logo, tab cards with status, colors, sizes and buttons.
- The installed VPMU version is shown once.
- "Put new ROM sets here" (was "Use for new ROMs") appears only with more than one VPX 10.9.

## v2026.12.26.4

- The drive search skips `Temp` and `tmp` folders. After an update the drives are searched again.

## v2026.12.26.3

- Status messages name the "Add this table" button.

## v2026.12.26.2

Not yet run on a Windows cabinet.

- Searches every fixed drive for VPX 10.9, including Unified installs and `-PrefPath` / `-Ini` settings (batch files,
  shortcuts, Popper launch scripts), and installs VPMU and turns it on for every settings folder found.
- PinUP Popper: adds or repairs the "Visual Pinball X 10.9" emulator and its launch scripts the way the VPX Migration
  Wizard does (with a fix for program paths that have spaces).
- One button, or a selection of tables: download, build the ROM set, add to Popper.
- Maker versions and links for Dutch Pinball, Pinball Brothers and Pedretti; a maker link on every supported row.
- MOD rows open and close; new games are listed after a VPMU release; save or copy a troubleshooting report.

## v2026.12.26.1

First build. Not yet run on a Windows cabinet.

- Installs and updates VPMU silently at every start, and updates itself.
- Install, Updates & Maintenance and Tables tabs.
- Every table VPMU supports and every maker title it does not, with filter chips, Do Not Track, Hide and notes.
- Adds ROM sets with VPMU's builder, and tables to PinUP Popper.
