#include "main.hpp"
#include <luna/luna.h>

void ExampleMod::OnLoad() {
    Luna::Log("loaded");
    Config = Luna::ConfigManager::InitConfig();
    maxFps = Config.Bind<float>("max_framerate", 60.0f, "Maximum framerate.", Luna::ConfigRange(30, 160, 10));
}

void Luna::OnLoad() { ExampleMod::OnLoad(); }