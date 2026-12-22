# luna.ui: the built-in UI mod (docs/ui-patches.md). Built with the loader and
# installed with it (tools/luna/luna.py install-loader). One implementation per
# game; A Crack in Time (Scaleform GFx 2.x) is the only one so far.
luna_add_mod(luna_ui
    GUID luna.ui
    VERSION 1.0.0
    NAME "Luna UI"
    DESCRIPTION "Loads the mods' movies, texts and icons into the game's screens."
    AUTHOR "LunaSDK"
    PRIORITY -1000
    GAMES "NPUA80966:[01.20,01.20]"
    SOURCES src/acit.cpp src/logic.h)
