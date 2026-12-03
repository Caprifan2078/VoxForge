#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p vendor app/src/main/assets/licenses
fetch_pin() {
  local name="$1" url="$2" sha="$3"
  if [[ ! -d "vendor/$name/.git" ]]; then
    mkdir -p "vendor/$name"
    git -C "vendor/$name" init -q
    git -C "vendor/$name" remote add origin "$url"
  fi
  if [[ "$(git -C "vendor/$name" remote get-url origin)" != "$url" ]]; then
    echo "Unexpected dependency remote: $name" >&2; exit 1
  fi
  git -C "vendor/$name" fetch --depth 1 origin "$sha"
  git -C "vendor/$name" checkout --detach "$sha"
  [[ "$(git -C "vendor/$name" rev-parse HEAD)" == "$sha" ]]
}
fetch_pin rnnoise https://github.com/xiph/rnnoise.git 6cbfd53eb348a8d394e0757b4025c6ded34eb2b6
fetch_pin stretch https://github.com/Signalsmith-Audio/signalsmith-stretch.git 88061fd4eda56a2353c5d65c74aa3f4ccf76f9da
fetch_pin linear https://github.com/Signalsmith-Audio/linear.git 7bb1c8f36794d6980080ce817c91f8da8fe56a66
fetch_pin oboe https://github.com/google/oboe.git a81bb9f87d4105b84b682685d3bfbb5beca371d1
cp vendor/oboe/LICENSE app/src/main/assets/licenses/Oboe.txt
cp vendor/rnnoise/COPYING app/src/main/assets/licenses/RNNoise.txt
cp vendor/stretch/LICENSE.txt app/src/main/assets/licenses/Signalsmith-Stretch.txt
cp vendor/linear/LICENSE.txt app/src/main/assets/licenses/Signalsmith-Linear.txt

# Silero VAD is bundled, not downloaded by the installed app. Refuse mismatched weights.
mkdir -p app/src/main/assets/models
model=app/src/main/assets/models/silero_vad.onnx
curl --fail --location --retry 3 --max-time 120 -o "$model.tmp" https://raw.githubusercontent.com/snakers4/silero-vad/v6.2/src/silero_vad/data/silero_vad.onnx
echo "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3  $model.tmp" | sha256sum -c -
mv "$model.tmp" "$model"
curl --fail --location --retry 3 --max-time 60 -o app/src/main/assets/licenses/Silero-VAD.txt https://raw.githubusercontent.com/snakers4/silero-vad/v6.2/LICENSE
curl --fail --location --retry 3 --max-time 60 -o app/src/main/assets/licenses/ONNX-Runtime.txt https://raw.githubusercontent.com/microsoft/onnxruntime/v1.27.0/LICENSE
curl --fail --location --retry 3 --max-time 60 -o app/src/main/assets/licenses/ONNX-Runtime-ThirdPartyNotices.txt https://raw.githubusercontent.com/microsoft/onnxruntime/v1.27.0/ThirdPartyNotices.txt
