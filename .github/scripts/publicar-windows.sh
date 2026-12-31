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
jq -e '[.jobs[] | select(.conclusion == "success") | .name]
  | contains(["windows", "Reprise de extração com Toxiproxy e OBS Portátil"])' <<< "$jobs" > /dev/null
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
gh run download "$WINDOWS_RUN" --name "kyara-windows-$revision"
read -r expected filename extra < <(tr -d '\r' < SHA512.txt)
[[ "$expected" =~ ^[0-9a-f]{128}$ && "$filename" == Kyara-Studio-3.exe && -z "$extra" ]]
printf '%s  %s\n' "$expected" "$filename" | sha512sum --check --strict
[[ "$(head -c 2 "$filename")" == MZ ]]
export TZ=UTC
touch -t 198001010000 "$filename" SHA512.txt
package=Kyara-Studio-3-Windows.zip
zip -X -q "$package" "$filename" SHA512.txt
digest=sha256:$(sha256sum "$package" | cut -d ' ' -f 1)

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
    '.id == $id and .tag_name == $tag and .target_commitish == $revision
      and .prerelease == false and (.draft | type == "boolean")
      and (.assets | type == "array" and length <= 1)' <<< "$1" > /dev/null
}

conferir_pacote() {
  jq -e --arg name "$package" --arg digest "$digest" \
    '.assets | length == 1 and (.[0].name == $name and .[0].digest == $digest and .[0].state == "uploaded")' \
    <<< "$1" > /dev/null
}

conferir_release "$release"
if jq -e '.draft and (.assets | length == 0)' <<< "$release" > /dev/null; then
  upload_url="https://uploads.github.com/repos/$GH_REPO/releases/$release_id/assets"
  jq -e --arg upload "$upload_url{?name,label}" '.upload_url == $upload' <<< "$release" > /dev/null
  asset=$(gh api "$upload_url?name=$package" --method POST -H 'Content-Type: application/zip' --input "$package")
  release=$(jq --argjson asset "$asset" '.assets = [$asset]' <<< "$release")
fi
conferir_pacote "$release"
if jq -e '.draft' <<< "$release" > /dev/null; then
  release=$(gh api "$release_api" --method PATCH -F draft=false -f make_latest=true)
  conferir_release "$release"
  conferir_pacote "$release"
fi
jq -e '.draft == false' <<< "$release" > /dev/null
[[ "$(gh api "repos/$GH_REPO/commits/$tag" --jq .sha)" == "$revision" ]]
jq -er --arg url "https://github.com/$GH_REPO/releases/tag/$tag" '.html_url | select(. == $url)' <<< "$release"
