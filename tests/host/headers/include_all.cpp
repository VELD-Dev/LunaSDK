// Compile check for the SDK headers (CTest host.headers_compile): every public
// header, generated or not, must build with -std=c++17 -Wall -Wextra -Werror on
// the host compiler and on ppu-g++ (ppu preset).
#include <luna/types.h>
#include <luna/games/acit/classes.h>

namespace {
using namespace Luna::Games::ACIT;
static_assert(NPCBaseSettings::kClassNumber == 0x187, "class number");
static_assert(static_cast<std::uint32_t>(ClassNumber::NPCBase) == 0x187, "ClassNumber");
static_assert(sizeof(Luna::Handle<Luna::Ref::Volume>) == 4, "handle");
}  // namespace

int main() { return 0; }
