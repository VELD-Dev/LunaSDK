// Hook engine (docs/hooks.md): code hooks through the stubs of the Luna
// RPCS3 patch, table hooks through vtable slots, chains of prefixes and
// postfixes ordered by priority, then by installation order.
//
// Portable: everything that touches the running game goes through
// hook::platform (hook_ppu.cpp in the loader, fakes in the host tests).
#ifndef LUNA_LOADER_HOOK_HOOK_H
#define LUNA_LOADER_HOOK_HOOK_H

#include <cstddef>
#include <cstdint>

#include "detect.h"
#include "luna/loader_api.h"

namespace luna::hook {

constexpr std::uint32_t kDirectoryMagic = 0x4C484B31;   // "LHK1", tools/rpcs3patch
constexpr std::uint32_t kDirectoryVersion = 1;
constexpr std::uint32_t kR11ToOriginal = 36;            // stub layout, tools/rpcs3patch
constexpr std::size_t kMaxSites = 256;
constexpr std::size_t kMaxHooks = 512;
constexpr std::uint32_t kMaxSlots = 0x4000;              // the patch's 64 KiB table
constexpr std::uint32_t kMaxTableSlots = 256;            // hook_table: slots of a declared vtable

namespace platform {
std::uint32_t read32(std::uint32_t address);
// The only write to the game's memory (CLAUDE.md rule 4): hook table slots,
// vtable entries, and unsafe mods' writes (write_memory).
void write32(std::uint32_t address, std::uint32_t value);
void call(LunaHookContext* ctx);           // the original, see luna_call_original
std::uint32_t code_entry();                // luna_code_hook_entry
std::uint32_t table_entry();               // luna_table_hook_entry
std::uint32_t address_of(const void* p);   // a loader object's address in the game's memory
}  // namespace platform

// The patch's directory (tools/rpcs3patch: magic, version, table, count,
// code address of each slot's function). Returns the stub count, or -1 if
// `directory` is null or not a directory (no stubs: code hooks fail with
// LUNA_E_NO_STUB).
int init(const GameVersion* game, const std::uint32_t* directory);
void reset();   // host tests

std::int32_t hook_function(LunaMod* mod, const char* name, LunaHookFn prefix, LunaHookFn postfix,
                           void* user, std::int32_t priority, LunaHook** out);
// A code hook on the function whose code starts at `code` (unsafe mods).
std::int32_t hook_code(LunaMod* mod, std::uint32_t code, LunaHookFn prefix, LunaHookFn postfix, void* user,
                       std::int32_t priority, LunaHook** out);
std::int32_t hook_vtable(LunaMod* mod, std::uint32_t class_id, std::uint32_t slot, LunaHookFn prefix,
                         LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out);
// A table hook on entry `slot` of a vtable that decls/ declares as a global
// (engine objects outside the class table). The name must end in "_Vtable".
std::int32_t hook_table(LunaMod* mod, const char* vtable_global, std::uint32_t slot, LunaHookFn prefix,
                        LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out);
std::int32_t unhook(LunaHook* hook);
void call_original(LunaHookContext* ctx);
// The function's descriptor address, 0 if unknown or none.
std::uint32_t resolve(const char* name);
// A global's address, 0 if unknown.
std::uint32_t resolve_global(const char* name);
// Writes size bytes at address, word by word through platform::write32
// (unsafe mods' Luna::Unsafe::Write).
void write_memory(std::uint32_t address, const void* data, std::uint32_t size);

// For the loader's messages: the mod that owns a hook.
LunaMod* owner(const LunaHook* hook);

}  // namespace luna::hook

// Called by the entries in hook_entry.S. kind 0: code hook (ctx->_site = the
// slot's address, _orig_code = stub + 8, _orig_toc = the game's TOC); kind
// 1: table hook (ctx->_site = site number).
extern "C" void luna_hook_dispatch(LunaHookContext* ctx, std::uint32_t kind);

#endif  // LUNA_LOADER_HOOK_HOOK_H
