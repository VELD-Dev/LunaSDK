// Compile check for the SDK headers (CTest host.headers_compile): every public
// header, generated or not, must build with -std=c++17 -Wall -Wextra -Werror on
// the host compiler and on ppu-g++ (ppu preset).
#include <luna/decl.h>
#include <luna/types.h>
#include <luna/games/acit/classes.h>
#include <luna/games/acit/types.h>
#include <luna/games/acit/functions.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/unsafe.h>
#include <luna/luna.h>
#include <luna/games/acit/game.h>
#include <luna/games/acit/lua.h>
#include <luna/games/acit/re.h>

#include <type_traits>

namespace {
using namespace Luna::Games::ACIT;
static_assert(NPCBaseSettings::kClassNumber == 0x187, "class number");
static_assert(static_cast<std::uint32_t>(ClassNumber::NPCBase) == 0x187, "ClassNumber");
static_assert(sizeof(Luna::Handle<Luna::Ref::Volume>) == 4, "handle");
// Verified descriptors are usable without LUNA_ALLOW_NAMED.
static_assert(Functions::Class_SizeOf::kStatus == Luna::Status::Verified, "status");
static_assert(std::is_same<Functions::Class_SizeOf::Signature, std::uint32_t(std::uint32_t)>::value,
              "signature");
static_assert(sizeof(Globals::ClassTable_Sizes::Type) == 0x8BF * 4, "global type");
// Parents are base classes: a child pointer converts to a parent pointer, as in C++,
// and only that way.
static_assert(std::is_base_of<HEROHeroCharacterSettings, RatchetSettings>::value, "inheritance");
static_assert(std::is_convertible<Luna::Ptr32<RatchetSettings>, Luna::Ptr32<HEROHeroCharacterSettings>>::value,
              "child to parent");
static_assert(!std::is_convertible<Luna::Ptr32<HEROHeroCharacterSettings>, Luna::Ptr32<RatchetSettings>>::value,
              "not parent to child");
static_assert(!std::is_convertible<Luna::Ptr32<RatchetSettings>, Luna::Ptr32<NPCBaseSettings>>::value,
              "not to an unrelated class");

}  // namespace

int main() { return 0; }
