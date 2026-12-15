#!/usr/bin/env bash
# Read-only tool checks. Keep the report usable even without Python.
set -eu
cd "$(dirname "$0")/.."
report="${DOCTOR_REPORT:-doctor.json}"
tmp="$(mktemp "$report.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
outcome=ok
separator=
case "$(uname -s)" in
  Darwin) os=mac ;;
  Linux) os=linux ;;
  *) os=other ;;
esac
arch="$(uname -m | tr -cd 'A-Za-z0-9_-')"
printf '{"schema":"backbar.doctor/1","generated_at":"%s","os":"%s","arch":"%s","checks":[\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$os" "$arch" >"$tmp"

# Only fixed messages and numeric versions enter the report.
check() {
  local id="$1" found="$2" wanted="$3" fix="$4" problem= status=ok
  if [[ ! "$wanted" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$wanted" != present ]]; then
    wanted=""
    problem=invalid_pin
    fix="Restore the version pins from the project."
  elif [[ -z "$found" ]]; then
    problem=missing
  elif [[ "$found" != "$wanted" ]]; then
    problem=wrong_version
  fi
  if [[ -n "$problem" ]]; then
    status=fail
    outcome=fail
  else
    fix=
  fi
  printf '%-4s  %-10s %s\n' "$status" "$id" "${found:-missing}"
  if [[ -n "$fix" ]]; then printf '      %s\n' "$fix"; fi
  printf '%s{"id":"%s","required":true,"status":"%s","problem":"%s","found":"%s","wanted":"%s","fix":"%s"}\n' \
    "$separator" "$id" "$status" "$problem" "$found" "$wanted" "$fix" >>"$tmp"
  separator=,
}

pin() { sed -nE "s/^$1 *= *\"([0-9.]+)\" *$/\\1/p" mise.toml | head -1; }
version() { sed -nE 's/^(hugo v)?([0-9]+\.[0-9]+\.[0-9]+).*/\2/p' | head -1; }

for tool in git perl; do
  found=
  if command -v "$tool" >/dev/null; then found=present; fi
  check "$tool" "$found" present "Install $tool with your system package manager."
done
setup="Run mise run setup, then use mise exec -- make doctor."
check hugo_pins "$(pin hugo-extended)" "$(tr -d '[:space:]' < .hugo-version)" "Set hugo-extended in mise.toml to the version in .hugo-version."
check hugo "$("${HUGO:-hugo}" version 2>/dev/null | version)" "$(pin hugo-extended)" "$setup"
extended=
if "${HUGO:-hugo}" version 2>/dev/null | grep -q extended; then extended=present; fi
check hugo_extended "$extended" present "$setup"
python="${PYTHON:-python3}"
check python "$("$python" -c 'import platform; print(platform.python_version())' 2>/dev/null | version)" "$(pin python)" "$setup"
check pyyaml "$("$python" -c 'import yaml; print(yaml.__version__)' 2>/dev/null | version)" \
  "$(sed -nE 's/^PyYAML==([0-9.]+)$/\1/p' requirements.txt | head -1)" "$setup"

printf '],"outcome":"%s"}\n' "$outcome" >>"$tmp"
mv "$tmp" "$report"
echo "The report is in $report."
[[ "$outcome" == ok ]]
