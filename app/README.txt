Fura3DXPlus Car Converter 1.0.3
===============================

Turns car mods made for Assetto Corsa into car packs (.F3DLC) for Fura3DXPlus.

Windows 10 or 11 (64 bit): start Fura3DXPlus-CarConverter.exe.
   The first start takes a few seconds longer: the program unpacks itself into
   %LOCALAPPDATA%\Fura3DXPlus-CarConverter. To remove it, delete that folder and the .exe.
   The program is not signed, so Windows may say "Windows protected your PC". Press "More info",
   then "Run anyway". A virus scanner may look at it for longer than usual, too.

Linux (64 bit, Ubuntu 22.04, Debian 12, Fedora 36 or newer): allow the file to run, then start it:
      chmod +x Fura3DXPlus-CarConverter-x86_64.AppImage
   If it says that FUSE is missing: start it with --appimage-extract-and-run.

Android 10 or newer (64 bit): copy Fura3DXPlus-CarConverter.apk to the phone and open it.
   Android asks whether apps from this source may be installed: allow it once.
   Choose the mod's folder or .zip with the buttons. The packs go into Downloads.
   Keep the window open while it works, or Android may pause or end it.

How it works
   1. Drop a mod on the window: its folder, or the .zip as you downloaded it. Unpack .7z and .rar yourself first.
   2. Press a car to change its name, its manufacturer, which of the game's cars it drives as, its engine
      sound and its dials. Everything has a suggestion already. "Clear" empties the list, the mods stay.
   3. "Save to": choose the game's folder if the game is on this computer. The cars are there the next time it starts.
      For a phone, copy the .F3DLC files over, then in the game: EXTRAS > DLC MANAGER > IMPORT
      (you can choose many at once). For a Switch, put them into the game's dlc folder.
   4. Press "Convert". A car takes 3 to 30 seconds on a PC, longer on a phone.

Changing a pack you made (not on Android)
   Drop the .F3DLC on the window, or the game's dlc folder to see all packs in it. Press a car, change what you like,
   then "Save". The mod is not needed. Another engine sound of the mod needs the mod: convert it again.

Good to know
   - A car needs up to 1 GB of free memory while it is converted.
   - Mods whose files are locked by their makers cannot be converted.
   - If a car does not work, the page "Log" says why. "Copy all" there copies it for a report.
   - Every mod has an ID, shown when its car is finished and in the game's DLC MANAGER. Friends with the same ID
     see each other's car in a versus, whatever name you gave it.
   - Share only packs of mods whose makers allow it. A pack holds the mod's model, pictures and sound.

Credits
   FuraHan, and kaiffu (github.com/kaiffu207-bit), whose work on Assetto Corsa mods this converter learnt from.
   It holds Python, NumPy, Pillow, FreeType, vgmstream, meshoptimizer, egui, Libre Franklin and Saira. Their licences: folder "licences".
   Assetto Corsa belongs to Kunos Simulazioni, Wangan Midnight Maximum Tune to Bandai Namco Entertainment.
   Neither has anything to do with this program. No car, no game file is in it.
