#!/usr/bin/env bash
set -euo pipefail
sign=true
if [[ ${1:-} == --sem-assinar ]]; then
  sign=false
  shift
fi
case "$#" in
  1) original=""; output="$(realpath -m -- "$1")" ;;
  2) original="$(realpath -- "$1")"; output="$(realpath -m -- "$2")" ;;
  *)
    echo 'Uso: bash android/build.sh [--sem-assinar] [APK-ORIGINAL] CAMINHO-DE-SAIDA.apk' >&2
    exit 2
    ;;
esac
cd "$(dirname "$0")"
: "${KYARA_ANDROID_JAR:?Informe o android.jar da plataforma Android 35}"
: "${KYARA_ANDROID_TOOLS:?Informe o diretório dos Build Tools 35}"
if "$sign"; then
  : "${KYARA_ANDROID_KEYSTORE:?Informe o arquivo do certificado de assinatura}"
  : "${KYARA_ANDROID_KEY_PASS:?Defina a senha de assinatura no ambiente}"
fi
version="$(sed -n 's/^const version = "\([^"]*\)"$/\1/p' ../studio.go)"
: "${version:?Versão da Kyara indisponível}"
mkdir -p build
build="$(mktemp -d "$PWD/build/apk.XXXXXX")"
trap 'rm -rf -- "$build"' EXIT
mkdir -p "$build"/{classes,dex,generated,assets} "$(dirname "$output")"
if [[ -n "$original" ]]; then
  python3 importar_midias.py "$original" "$build/assets"
fi
"$KYARA_ANDROID_TOOLS/aapt2" compile --dir app/src/main/res -o "$build/resources.zip"
"$KYARA_ANDROID_TOOLS/aapt2" link -I "$KYARA_ANDROID_JAR" -A "$build/assets" \
  --manifest app/src/main/AndroidManifest.xml --java "$build/generated" -0 mp4 \
  --min-sdk-version 26 --target-sdk-version 35 --version-code 1 --version-name "$version" \
  -o "$build/resources.apk" "$build/resources.zip"
mapfile -t sources < <(find app/src/main/java "$build/generated" -type f -name '*.java' | sort)
if command -v javac >/dev/null; then
  javac -source 8 -target 8 -bootclasspath "$KYARA_ANDROID_JAR:$KYARA_ANDROID_TOOLS/core-lambda-stubs.jar" -d "$build/classes" "${sources[@]}"
else
  : "${KYARA_ANDROID_ECJ:?Instale um JDK ou informe o arquivo ecj.jar}"
  java -jar "$KYARA_ANDROID_ECJ" -source 8 -target 8 -proc:none -bootclasspath "$KYARA_ANDROID_JAR:$KYARA_ANDROID_TOOLS/core-lambda-stubs.jar" -d "$build/classes" "${sources[@]}"
fi
(cd "$build/classes" && zip -q -r ../app.jar .)
"$KYARA_ANDROID_TOOLS/d8" --release --min-api 26 --lib "$KYARA_ANDROID_JAR" --output "$build/dex" "$build/app.jar"
cp "$build/resources.apk" "$build/unsigned.apk"
zip -q -j "$build/unsigned.apk" "$build/dex/classes.dex"
"$KYARA_ANDROID_TOOLS/zipalign" -f 4 "$build/unsigned.apk" "$build/aligned.apk"
if "$sign"; then
  "$KYARA_ANDROID_TOOLS/apksigner" sign --v4-signing-enabled false --ks "$KYARA_ANDROID_KEYSTORE" \
    --ks-key-alias kyara-studio-3 --ks-pass env:KYARA_ANDROID_KEY_PASS --out "$output" "$build/aligned.apk"
  "$KYARA_ANDROID_TOOLS/apksigner" verify --verbose "$output"
else
  cp -- "$build/aligned.apk" "$output"
fi
"$KYARA_ANDROID_TOOLS/zipalign" -c 4 "$output"
