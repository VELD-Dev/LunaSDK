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
// What a setting accepts, and what one press changes in the in-game Mods menu:
//
//   cfg.Bind("speed", 1.0f, "Walk speed", Luna::ConfigRange(0.5, 3, 0.1));
//   cfg.Bind("max_bolts", 5000, "Bolts at most", Luna::ConfigStep(500));
//   cfg.Bind("mode", Mode::Normal, "Difficulty", Luna::ConfigNames("Easy", "Normal", "Hard"));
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

constexpr std::size_t kConfigNamesMax = 16;

/// The smallest and largest value of a number, and what one press in the Mods
/// menu adds. Without a step: 1 for an integer, a twentieth of the range for
/// a float. A value out of the range is brought back into it.
struct ConfigRange {
    constexpr ConfigRange(double min_value, double max_value, double step_value = 0)
        : min(min_value), max(max_value), step(step_value) {}
    double min, max, step;
};

/// What one press adds to a number without limits. Without it: 1 for an
/// integer, 0.1 for a float.
struct ConfigStep {
    constexpr explicit ConfigStep(double value) : step(value) {}
    double step;
};

/// The names of an enum's values, in order: the first is value 0, the next 1...
/// At most 16, string literals. The file has the name, not the number.
struct ConfigNames {
    template <class... S>
    constexpr explicit ConfigNames(const char* first, S... others)
        : names{first, others...}, count(1 + sizeof...(S)) {
        static_assert(1 + sizeof...(S) <= kConfigNamesMax, "ConfigNames: at most 16 names");
    }
    const char* names[kConfigNamesMax];
    std::uint32_t count;
};

namespace detail {

enum class ConfigType : std::uint8_t { Bool, Int, Float, String, Enum };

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
    bool has_range;
    double min, max, step;     // step 0: the type's own
    const char* names[kConfigNamesMax];   // Enum
    std::uint32_t name_count;
};

/// What Bind was given beside the default; null pointers: nothing.
struct ConfigLimits {
    const ConfigRange* range = nullptr;
    const ConfigStep* step = nullptr;
    const ConfigNames* names = nullptr;
};

ConfigSlot* config_bind(const char* key, ConfigType type, const char* description, bool b, std::int64_t i, double f,
                        const char* s, const ConfigLimits& limits = {});
/// Brings the slot's value back into its range or names; true if it was out.
bool config_limit(ConfigSlot& slot);

template <class T> constexpr bool kConfigInt = std::is_integral_v<T> && !std::is_same_v<T, bool>;

}  // namespace detail

/// A typed handle to one key of the mod's config. T: bool, an integer type,
/// float or double, an enum, or const char* (at most 127 characters).
template <class T>
class ConfigEntry {
    static_assert(std::is_same_v<T, bool> || detail::kConfigInt<T> || std::is_floating_point_v<T> ||
                      std::is_same_v<T, const char*> || std::is_enum_v<T>,
                  "ConfigEntry<T>: T must be bool, an integer type, float, double, an enum or const char*");

public:
    ConfigEntry() = default;
    explicit ConfigEntry(detail::ConfigSlot* slot) : slot_(slot) {}

    /// The current value (the default before Bind, or if Bind failed).
    T Value() const {
        if (!slot_) return T{};
        if constexpr (std::is_same_v<T, bool>) return slot_->b;
        else if constexpr (detail::kConfigInt<T> || std::is_enum_v<T>) return static_cast<T>(slot_->i);
        else if constexpr (std::is_floating_point_v<T>) return static_cast<T>(slot_->f);
        else return slot_->s;
    }
    operator T() const { return Value(); }

    /// Changes the value in memory, within the setting's range; Save() writes
    /// it to the file.
    void Set(T v) {
        if (!slot_) return;
        if constexpr (std::is_same_v<T, bool>) slot_->b = v;
        else if constexpr (detail::kConfigInt<T> || std::is_enum_v<T>) slot_->i = static_cast<std::int64_t>(v);
        else if constexpr (std::is_floating_point_v<T>) slot_->f = static_cast<double>(v);
        else {
            std::size_t k = 0;
            for (; v && v[k] && k + 1 < detail::kConfigStringMax; ++k) slot_->s[k] = v[k];
            slot_->s[k] = '\0';
        }
        detail::config_limit(*slot_);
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
        static_assert(!std::is_enum_v<T>, "Bind: give an enum's names, Luna::ConfigNames(\"Easy\", \"Hard\")");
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
    /// A number between two limits.
    template <class T>
    ConfigEntry<T> Bind(const char* key, T default_value, const char* description, const ConfigRange& range) {
        detail::ConfigLimits limits;
        limits.range = &range;
        return bind_number(key, default_value, description, limits);
    }
    /// A number without limits that the Mods menu changes by `step`.
    template <class T>
    ConfigEntry<T> Bind(const char* key, T default_value, const char* description, const ConfigStep& step) {
        detail::ConfigLimits limits;
        limits.step = &step;
        return bind_number(key, default_value, description, limits);
    }
    /// An enum whose values are 0, 1, 2...
    template <class E>
    ConfigEntry<E> Bind(const char* key, E default_value, const char* description, const ConfigNames& names) {
        static_assert(std::is_enum_v<E>, "Bind: ConfigNames is for an enum");
        detail::ConfigLimits limits;
        limits.names = &names;
        return ConfigEntry<E>(detail::config_bind(key, detail::ConfigType::Enum, description, false,
                                                  static_cast<std::int64_t>(default_value), 0, nullptr, limits));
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

private:
    template <class T>
    static ConfigEntry<T> bind_number(const char* key, T default_value, const char* description,
                                      const detail::ConfigLimits& limits) {
        using namespace detail;
        static_assert(kConfigInt<T> || std::is_floating_point_v<T>, "Bind: a range or a step is for a number");
        if constexpr (kConfigInt<T>)
            return ConfigEntry<T>(config_bind(key, ConfigType::Int, description, false,
                                              static_cast<std::int64_t>(default_value), 0, nullptr, limits));
        else
            return ConfigEntry<T>(config_bind(key, ConfigType::Float, description, false, 0,
                                              static_cast<double>(default_value), nullptr, limits));
    }
};

namespace ConfigManager {
/// The mod's config file, USRDIR/modconfigs/<guid>.json, read once.
ConfigFile& InitConfig();
}  // namespace ConfigManager

}  // namespace Luna

#endif  // LUNA_CONFIG_H
