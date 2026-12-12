// hook::platform on the PPU: the running game's memory, the asm entries.
#include <cstdint>

#include "hook.h"

extern "C" const std::uint32_t luna_code_hook_entry[];    // hook_entry.S: code, not descriptors
extern "C" const std::uint32_t luna_table_hook_entry[];
extern "C" void luna_call_original(LunaHookContext* ctx);

namespace luna::hook::platform {

std::uint32_t read32(std::uint32_t address) {
    return *reinterpret_cast<const volatile std::uint32_t*>(static_cast<std::uintptr_t>(address));
}

// Slots of the patch's hook table and vtable entries are data, read by the
// game's own loads: a plain aligned store is atomic, and no instruction
// cache is involved. Code writes (console, deferred) will go here too.
void write32(std::uint32_t address, std::uint32_t value) {
    *reinterpret_cast<volatile std::uint32_t*>(static_cast<std::uintptr_t>(address)) = value;
    __asm__ __volatile__("sync" ::: "memory");
}

void call(LunaHookContext* ctx) { luna_call_original(ctx); }

std::uint32_t code_entry() { return address_of(luna_code_hook_entry); }
std::uint32_t table_entry() { return address_of(luna_table_hook_entry); }

std::uint32_t address_of(const void* p) {
    return static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(p));
}

}  // namespace luna::hook::platform
