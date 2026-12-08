#!/usr/bin/env python3
"""Narrow reproducible DPF VST2 latency-publication overlay.

DPF is ISC; the original copyright/license header is preserved.
The source is checked out at the pinned revision in CI before this overlay.
"""
import argparse
from pathlib import Path

def patch(path):
    s=path.read_text(encoding="utf-8")
    a="    effect->unique_id    = sPlugin->getUniqueId();"
    b="                fPlugin.activate();"
    if s.count(a)!=1 or s.count(b)!=1:
        raise ValueError("Pinned DPF latency anchors changed")
    s=s.replace(a,a+"\n   #if DISTRHO_PLUGIN_WANT_LATENCY\n    effect->delay = sPlugin->getLatency();\n   #endif")
    s=s.replace(b,b+"\n               #if DISTRHO_PLUGIN_WANT_LATENCY\n                fEffect->delay = fPlugin.getLatency();\n               #endif")
    path.write_text(s,encoding="utf-8")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("dpf",type=Path);a=p.parse_args()
    patch(a.dpf/"distrho/src/DistrhoPluginVST2.cpp")
    print("DPF_LATENCY_OVERLAY_APPLIED")
