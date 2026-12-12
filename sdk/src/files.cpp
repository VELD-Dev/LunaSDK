// Luna::Files (sdk/include/luna/files.h): the loader's file functions.
#include <luna/files.h>
#include <luna/luna.h>

namespace Luna::Files {

const char* ErrorText(std::int32_t r) {
    switch (r) {
        case LUNA_OK: return "ok";
        case LUNA_E_ARGS: return "invalid argument";
        case LUNA_E_PATH: return "invalid path (names of [A-Za-z0-9_.-] joined by '/', no '..')";
        case LUNA_E_IO: return "cannot open, read or write the file";
        case LUNA_E_TOO_LARGE: return "the file is larger than the buffer";
        default: return "error";
    }
}

std::int32_t Read(const char* path, void* buffer, std::uint32_t capacity, std::uint32_t& size, Root root) {
    size = 0;
    return Api().file_read(Self(), static_cast<std::int32_t>(root), path, buffer, capacity, &size);
}

std::int32_t ReadText(const char* path, char* buffer, std::uint32_t capacity, Root root) {
    if (!buffer || !capacity) return LUNA_E_ARGS;
    std::uint32_t size = 0;
    std::int32_t r = Read(path, buffer, capacity - 1, size, root);
    buffer[size] = '\0';
    return r;
}

std::int32_t Write(const char* path, const void* data, std::uint32_t size, Root root) {
    return Api().file_write(Self(), static_cast<std::int32_t>(root), path, data, size);
}

std::int32_t WriteText(const char* path, const char* text, Root root) {
    std::uint32_t n = 0;
    while (text && text[n]) ++n;
    return Write(path, text, n, root);
}

std::int32_t List(const char* path, void (*fn)(const char*, bool, void*), void* user, Root root) {
    struct Thunk {
        void (*fn)(const char*, bool, void*);
        void* user;
    } t{fn, user};
    return Api().file_list(
        Self(), static_cast<std::int32_t>(root), path,
        [](const char* name, std::int32_t is_folder, void* u) {
            auto* th = static_cast<Thunk*>(u);
            th->fn(name, is_folder != 0, th->user);
        },
        &t);
}

}  // namespace Luna::Files
