// CTest host.named_warns: using a `named` descriptor without LUNA_ALLOW_NAMED
// must warn (and so fail under -Werror) with the LUNA_NAMED message.
#include <luna/games/acit/functions.h>

using Unchecked = Luna::Games::ACIT::Functions::Class_IsA;

int main() { return Unchecked::kHookable ? 0 : 1; }
