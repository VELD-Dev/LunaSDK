// LunaSDK: versions of the loader and of its API.
//
// Hand-written on purpose: SDK constants, not game declarations (rule 9).
// A mod's manifest gives the API version it needs ("api" in mod.json,
// docs/mod-manifest.md); the loader skips mods that need a newer one.

#ifndef LUNA_VERSION_H
#define LUNA_VERSION_H

/// Raised whenever the loader API gains something a mod may depend on.
#define LUNA_API_VERSION 1

/// The loader's own version, for the log.
#define LUNA_LOADER_VERSION "0.1.0"

#endif  // LUNA_VERSION_H
