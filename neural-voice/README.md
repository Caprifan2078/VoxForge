# Experimental neural voice studio (OpenVoice V2)
This is actual audio-to-audio tone conversion using the Moonbox int8 ONNX export of MyShell OpenVoice V2, not pitch shift or TTS. Separate from LIVE. No cloud inference.
1. Python 3.12: `python -m pip install -r requirements.txt`.
2. Run `python install_models.py models/openvoice` once. The installer downloads only the model graphs and license, validates published SHA256 and size, and records the exact repository revision. Model graphs are about 34 MB total. No downloaded Python is executed.
3. Run `python studio.py`, choose model folder, source WAV, consented reference WAV and output WAV. Use PCM16 mono/stereo recordings, 1–20 s each. Output 22.05 kHz mono. CLI: `python voice_converter.py source.wav reference.wav output.wav --models models/openvoice`.
4. CI uses two synthetic speech samples and actual model weights, tests output length, finite signal, deterministic seed and reference-dependent waveform. This is not a subjective quality test or proof of voice similarity, Russian accuracy or real-time processing.
Model source: https://huggingface.co/moonbox-dev/OpenVoiceV2-ONNX ; upstream https://github.com/myshell-ai/OpenVoice (MIT). This integration uses the published int8 graph contract; incompatible weights are rejected. Only use reference voices with consent. No voice files leave the computer.
