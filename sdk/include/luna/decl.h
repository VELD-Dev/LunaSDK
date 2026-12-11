// LunaSDK: what the generated function and global descriptors are made of
// (functions.h, globals.h, unsafe.h of each game; docs/decls-format.md).
//
// Hand-written on purpose: these are SDK types, not game declarations (rule 9).

#ifndef LUNA_DECL_H
#define LUNA_DECL_H

#include <cstdint>

namespace Luna {

/// How far a declaration (name, signature, meaning) has been checked.
enum class Status : std::uint8_t {
    Unknown,   ///< not understood; reachable only through Luna::Unsafe
    Named,     ///< from static analysis, not checked in game
    Verified,  ///< checked in game
};

/// Signature of an `unknown` function: up to eight integer arguments
/// (r3-r10) and thirteen float arguments (f1-f13), returning r3. The
/// Luna::Unsafe API passes them as registers (phase 6).
struct RawSignature;

}  // namespace Luna

/// Marks a `named` descriptor: using it warns, because it has not been checked
/// in game. Define LUNA_ALLOW_NAMED before including the game headers to
/// accept named declarations without a warning.
#if defined(LUNA_ALLOW_NAMED)
#define LUNA_NAMED
#else
#define LUNA_NAMED [[deprecated("named: not verified in game (define LUNA_ALLOW_NAMED to accept)")]]
#endif

#endif  // LUNA_DECL_H
