// LunaSDK: mod configuration, BepInEx-style (docs/sdk.md, "Configuration").
// Included by <luna/luna.h>.
//
//   Luna::ConfigEntry<int> lives;
//
//   void Luna::OnLoad() {
//       auto& cfg = Luna::ConfigManager::InitConfig();
//       lives = cfg.Bind("lives", 3, "Extra lives at start");
//   }
//   ... lives.Value() ... lives.Set(5); cfg.Save();
//
// The file is USRDIR/modconfigs/<guid>.json. Bind takes the file's value if
// the key is there with a usable type, else the default. After OnLoad, the
// file is written if a key was missing or invalid: it ends up created or
// completed with every bound key, its description and default as comments.
//
// Hand-written on purpose: SDK API, not game declarations (rule 9).

#ifndef LUNA_CONFIG_H
#define LUNA_CONFIG_H

#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace Luna {

namespace detail {

enum class ConfigType : std::uint8_t { Bool, Int, Float, String };

constexpr std::size_t kConfigKeyMax = 48;      // with the NUL
constexpr std::size_t kConfigStringMax = 128;  // with the NUL
constexpr std::size_t kConfigEntriesMax = 64;

struct ConfigSlot {
    char key[kConfigKeyMax];
    const char* description;   // the mod's string (a literal)
    ConfigType type;
    bool b, default_b;
    std::int64_t i, default_i;
    double f, default_f;
    char s[kConfigStringMax];
    char default_s[kConfigStringMax];
};

ConfigSlot* config_bind(const char* key, ConfigType type, const char* description, bool b, std::int64_t i, double f,
                        const char* s);

template <class T> constexpr bool kConfigInt = std::is_integral_v<T> && !std::is_same_v<T, bool>;

}  // namespace detail

/// A typed handle to one key of the mod's config. T: bool, an integer type,
/// float or double, or const char* (at most 127 characters).
template <class T>
class ConfigEntry {
    static_assert(std::is_same_v<T, bool> || detail::kConfigInt<T> || std::is_floating_point_v<T> ||
                      std::is_same_v<T, const char*>,
                  "ConfigEntry<T>: T must be bool, an integer type, float, double or const char*");

public:
    ConfigEntry() = default;
    explicit ConfigEntry(detail::ConfigSlot* slot) : slot_(slot) {}

    /// The current value (the default before Bind, or if Bind failed).
    T Value() const {
        if (!slot_) return T{};
        if constexpr (std::is_same_v<T, bool>) return slot_->b;
        else if constexpr (detail::kConfigInt<T>) return static_cast<T>(slot_->i);
        else if constexpr (std::is_floating_point_v<T>) return static_cast<T>(slot_->f);
        else return slot_->s;
    }
    operator T() const { return Value(); }

    /// Changes the value in memory; Save() writes it to the file.
    void Set(T v) {
        if (!slot_) return;
        if constexpr (std::is_same_v<T, bool>) slot_->b = v;
        else if constexpr (detail::kConfigInt<T>) slot_->i = static_cast<std::int64_t>(v);
        else if constexpr (std::is_floating_point_v<T>) slot_->f = static_cast<double>(v);
        else {
            std::size_t k = 0;
            for (; v && v[k] && k + 1 < detail::kConfigStringMax; ++k) slot_->s[k] = v[k];
            slot_->s[k] = '\0';
        }
    }

    const char* Key() const { return slot_ ? slot_->key : ""; }
    /// false if Bind refused the key (logged): Value() is then T{}.
    bool IsBound() const { return slot_ != nullptr; }

private:
    detail::ConfigSlot* slot_ = nullptr;
};

class ConfigFile {
public:
    /// Declares a key with its default and a description (written as a
    /// comment above it). Binding the same key twice returns the same entry;
    /// with another type, an empty entry (logged). Keys: at most 47 characters.
    template <class T>
    ConfigEntry<T> Bind(const char* key, T default_value, const char* description = nullptr) {
        using namespace detail;
        if constexpr (std::is_same_v<T, bool>)
            return ConfigEntry<T>(config_bind(key, ConfigType::Bool, description, default_value, 0, 0, nullptr));
        else if constexpr (kConfigInt<T>)
            return ConfigEntry<T>(config_bind(key, ConfigType::Int, description, false,
                                              static_cast<std::int64_t>(default_value), 0, nullptr));
        else if constexpr (std::is_floating_point_v<T>)
            return ConfigEntry<T>(config_bind(key, ConfigType::Float, description, false, 0,
                                              static_cast<double>(default_value), nullptr));
        else
            return ConfigEntry<const char*>(
                config_bind(key, ConfigType::String, description, false, 0, 0, default_value));
    }
    /// String literals bind as const char*.
    template <std::size_t N>
    ConfigEntry<const char*> Bind(const char* key, const char (&default_value)[N], const char* description = nullptr) {
        return Bind<const char*>(key, default_value, description);
    }

    /// Writes every bound key to the file now; false (logged) on failure.
    bool Save();
    /// Rereads the file: bound entries take its values (missing keys keep theirs).
    bool Reload();
};

namespace ConfigManager {
/// The mod's config file, USRDIR/modconfigs/<guid>.json, read once.
ConfigFile& InitConfig();
}  // namespace ConfigManager

}  // namespace Luna

#endif  // LUNA_CONFIG_H
