#pragma once
#ifndef VOX_CHANNELS
#error Define the plugin channel count
#endif
#define DISTRHO_PLUGIN_BRAND "VoxForge"
#if VOX_CHANNELS == 1
#define DISTRHO_PLUGIN_NAME "VoxForge Voice Mono"
#define DISTRHO_PLUGIN_URI "https://github.com/Caprifan2078/VoxForge#voice-mono"
#else
#define DISTRHO_PLUGIN_NAME "VoxForge Voice Stereo"
#define DISTRHO_PLUGIN_URI "https://github.com/Caprifan2078/VoxForge#voice-stereo"
#endif
#define DISTRHO_PLUGIN_HAS_UI 0
#define DISTRHO_PLUGIN_IS_RT_SAFE 0
#define DISTRHO_PLUGIN_NUM_INPUTS VOX_CHANNELS
#define DISTRHO_PLUGIN_NUM_OUTPUTS VOX_CHANNELS
#define DISTRHO_PLUGIN_WANT_LATENCY 1
