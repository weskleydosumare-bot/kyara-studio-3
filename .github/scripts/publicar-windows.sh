#!/usr/bin/env bash
set -euo pipefail
[[ "$WINDOWS_RUN" =~ ^[1-9][0-9]*$ ]]
run_info=$(gh api "repos/$GH_REPO/actions/runs/$WINDOWS_RUN")
revision=$(jq -er --arg repo "$GH_REPO" '
  select(.path == ".github/workflows/homologacao.yml"
    and .head_repository.full_name == $repo and .head_branch == "main"
    and .status == "completed" and .conclusion == "success")
  | .head_sha | select(test("^[0-9a-f]{40}$"))' <<< "$run_info")
jobs=$(gh api "repos/$GH_REPO/actions/runs/$WINDOWS_RUN/jobs")
if ! jq -e '
  def aprovou($tarefa; $etapa):
    any(.jobs[]; .name == $tarefa and .conclusion == "success"
      and any(.steps[]?; .name == $etapa and .conclusion == "success"));
  aprovou("Atualização direta no Windows"; "Atualizar a 3.0.10 no mesmo perfil e conferir a revisão em teste")
  and aprovou("windows"; "Validar mídias, PaddleOCR nos seis canais e captura sem áudio")
  and aprovou("windows"; "Conferir mesa e transmissão no Chromium")
  and aprovou("Reprise de extração com Toxiproxy e OBS Portátil";
    "Verificar publicação única e imagem do Programa após a queda")
' <<< "$jobs" > /dev/null; then
  printf '%s\n' 'A publicação exige a aprovação do OCR, do Programa do OBS Portátil e da atualização direta.' >&2
  exit 1
fi
ancestry=$(gh api "repos/$GH_REPO/compare/$revision...main" --jq .status)
[[ "$ancestry" == ahead || "$ancestry" == identical ]]
version=$(gh api -H 'Accept: application/vnd.github.raw+json' "repos/$GH_REPO/contents/studio.go?ref=$revision" \
  | sed -n 's/^const version = "\([0-9]*\.[0-9]*\.[0-9]*\)"$/\1/p')
[[ "$version" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
tag=v$version
releases=$(gh api --paginate "repos/$GH_REPO/releases?per_page=100" --jq '.[]' | jq -sc '.')
latest=$(jq -r '.[] | select(.draft == false and .prerelease == false)
  | .tag_name | select(test("^v[0-9]+\\.[0-9]+\\.[0-9]+$"))' <<< "$releases" | sort -V | tail -n 1)
if [[ -n "$latest" && "$latest" != "$tag" && "$(printf '%s\n' "$latest" "$tag" | sort -V | tail -n 1)" == "$latest" ]]; then
  echo "Já existe uma atualização do Windows superior a $tag." >&2
  exit 1
fi
tag_refs=$(gh api "repos/$GH_REPO/git/matching-refs/tags/$tag")
if jq -e --arg ref "refs/tags/$tag" 'any(.[]; .ref == $ref)' <<< "$tag_refs" > /dev/null; then
  [[ "$(gh api "repos/$GH_REPO/commits/$tag" --jq .sha)" == "$revision" ]]
fi

stage=$(mktemp -d)
cd "$stage"
files=(Kyara-Studio-3.exe SHA512.txt)
artifacts=$(gh api --paginate "repos/$GH_REPO/actions/runs/$WINDOWS_RUN/artifacts?per_page=100" --jq '.artifacts[]' | jq -sc '.')
for file in "${files[@]}"; do
  artifact=$(jq -ce --arg name "$file" '
    [.[] | select(.name == $name and .expired == false)] | select(length == 1) | .[0]
  ' <<< "$artifacts")
  id=$(jq -er '.id | select(type == "number")' <<< "$artifact")
  [[ "$id" =~ ^[1-9][0-9]*$ ]]
  digest=$(jq -er '.digest | select(test("^sha256:[0-9a-f]{64}$"))' <<< "$artifact")
  # Este endpoint devolve os bytes do arquivo quando o artefato foi enviado com archive: false.
  gh api "repos/$GH_REPO/actions/artifacts/$id/zip" > "$file"
  printf '%s  %s\n' "${digest#sha256:}" "$file" | sha256sum --check --strict
done
read -r expected filename extra < <(tr -d '\r' < SHA512.txt)
[[ "$expected" =~ ^[0-9a-f]{128}$ && "$filename" == Kyara-Studio-3.exe && -z "$extra" ]]
printf '%s  %s\n' "$expected" "$filename" | sha512sum --check --strict
[[ "$(head -c 2 "$filename")" == MZ ]]
[[ "$(stat -c %s "$filename")" -le $((96 * 1024 * 1024)) ]]
expected_assets=$(jq -cn \
  --arg exe "sha256:$(sha256sum "$filename" | cut -d ' ' -f 1)" \
  --arg manifest "sha256:$(sha256sum SHA512.txt | cut -d ' ' -f 1)" \
  '{"Kyara-Studio-3.exe": $exe, "SHA512.txt": $manifest}')

releases_api="repos/$GH_REPO/releases"
release_id=$(jq -r --arg tag "$tag" '.[] | select(.tag_name == $tag) | .id' <<< "$releases")
if [[ -z "$release_id" ]]; then
  # A resposta da criação já traz o ID, mesmo enquanto a tag é invisível.
  release=$(gh api "$releases_api" --method POST \
    -f tag_name="$tag" -f target_commitish="$revision" -f name="Kyara Studio $version" \
    -f body="Atualização para Windows. [Homologação do executável](https://github.com/$GH_REPO/actions/runs/$WINDOWS_RUN)." \
    -F draft=true -F prerelease=false)
  release_id=$(jq -er '.id | select(type == "number")' <<< "$release")
else
  [[ "$release_id" =~ ^[1-9][0-9]*$ ]]
  release=$(gh api "$releases_api/$release_id")
fi
[[ "$release_id" =~ ^[1-9][0-9]*$ ]]
release_api="$releases_api/$release_id"

conferir_release() {
  jq -e --argjson id "$release_id" --arg tag "$tag" --arg revision "$revision" \
    --argjson expected "$expected_assets" \
    '.id == $id and .tag_name == $tag and .target_commitish == $revision
      and .prerelease == false and (.draft | type == "boolean")
      and (.assets | type == "array" and length <= 2
        and length == (unique_by(.name) | length)
        and all($expected[.name] != null and .digest == $expected[.name] and .state == "uploaded"))' \
    <<< "$1" > /dev/null
}

conferir_release "$release"
if jq -e '.draft' <<< "$release" > /dev/null; then
  upload_url="https://uploads.github.com/repos/$GH_REPO/releases/$release_id/assets"
  jq -e --arg upload "$upload_url{?name,label}" '.upload_url == $upload' <<< "$release" > /dev/null
  for file in "${files[@]}"; do
    if jq -e --arg name "$file" 'all(.assets[]; .name != $name)' <<< "$release" > /dev/null; then
      asset=$(gh api "$upload_url?name=$file" --method POST -H 'Content-Type: application/octet-stream' --input "$file")
      jq -e --arg name "$file" '.name == $name' <<< "$asset" > /dev/null
      release=$(jq --argjson asset "$asset" '.assets += [$asset]' <<< "$release")
      conferir_release "$release"
    fi
  done
  jq -e '.assets | length == 2' <<< "$release" > /dev/null
  release=$(gh api "$release_api" --method PATCH -F draft=false -f make_latest=true)
  conferir_release "$release"
fi
jq -e '.draft == false and (.assets | length == 2)' <<< "$release" > /dev/null
[[ "$(gh api "repos/$GH_REPO/commits/$tag" --jq .sha)" == "$revision" ]]
jq -er --arg url "https://github.com/$GH_REPO/releases/tag/$tag" '.html_url | select(. == $url)' <<< "$release"
