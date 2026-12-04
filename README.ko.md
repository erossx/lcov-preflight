# LCOV Preflight

[English](README.md)

LCOV Preflight는 커버리지 스캐너를 실행하기 전에 LCOV 보고서의 소스 경로가 현재 존재하는 Git 추적 파일과 일치하는지 확인합니다. Python 3.11 이상과 Git을 사용하며, CLI를 영구 설치하지 않고 로컬에서 실행합니다.

## 실행

[v0.1.0 릴리스](https://github.com/erossx/lcov-preflight/releases/tag/v0.1.0)에서 `lcov_preflight.py`를 내려받아 프로젝트에서 실행합니다.

```sh
python lcov_preflight.py
python lcov_preflight.py --root /path/to/project --report coverage/lcov.info
python lcov_preflight.py --report coverage/unit.info --report coverage/integration.info
python lcov_preflight.py --format json
python lcov_preflight.py --version
```

`--root`의 기본값은 현재 디렉터리이며 Git 작업 트리 내부의 디렉터리를 지정할 수 있습니다. `--report`에는 해당 루트 기준 상대 경로나 절대 경로를 지정합니다. 여러 보고서를 검사하려면 이 옵션을 반복합니다. 생략하면 `coverage/lcov.info`를 검사합니다. `--format`은 `table` 또는 `json`을 받으며 기본값은 `table`입니다.

## 검사 결과의 의미

LCOV의 `SF` 항목은 지정한 루트 아래에 실제로 존재하는 Git 추적 파일의 경로와 정확히 일치해야 통과합니다. 같은 조건을 만족하는 로컬 절대 경로도 통과할 수 있습니다. 작업 트리의 하위 디렉터리를 루트로 선택하면 그 밖의 파일은 검사 대상에서 제외됩니다.

보고서 누락, 비어 있거나 유효하지 않은 `SF` 항목, 파일을 찾을 수 없는 경로, 경로 끝부분이 일치하는 후보가 여러 개인 경우에는 검사를 통과하지 못합니다. 경로 끝부분이 일치하는 후보는 진단용 제안일 뿐이며, 후보가 있어도 해당 경로는 통과하지 않습니다. 보고서나 소스 경로를 자동으로 수정하지 않습니다.

이 도구는 스캐너 실행 전 단계에서 사용합니다. 스캐너와 같은 작업 디렉터리, 생성된 커버리지 파일, 스캐너에 설정한 보고서 경로를 사용하세요. 통과는 검사한 소스 경로를 이 도구의 규칙에 따라 로컬에서 찾았다는 뜻입니다. 스캐너나 원격 서비스의 보고서 수락 여부를 보장하지 않습니다.

LCOV Preflight는 커버리지 비율을 계산하거나 서버에 접속하지 않습니다. 원격 Sonar 설정, 프로젝트 설정, 제외 규칙, 커버리지 게시 결과도 재현하지 않습니다. 실제 보고서 반영 여부는 스캐너의 실행 결과에서 확인하세요.

## GitHub Actions

체크아웃, Python 설정, 커버리지 생성 단계 뒤에 다음 단계를 추가합니다. 내려받은 릴리스 스크립트가 먼저 작업 공간에 준비되어 있어야 합니다. 루트와 보고서 경로는 스캐너 설정에 맞게 조정합니다.

```yaml
- name: Check LCOV source paths
  run: python lcov_preflight.py --root . --report coverage/lcov.info
```

검사에서 문제가 발견되거나 실행 오류가 발생하면 0이 아닌 종료 코드를 반환하므로 스캔 전에 워크플로를 중단할 수 있습니다.

## 출력과 종료 코드

표 출력은 터미널에서 확인하기 위한 형식입니다. JSON 출력의 최상위 필드는 값이 `1`인 `schema_version`, `status`, `reports`입니다. 각 보고서는 `path`, `status`, `detail`, `sources`를 포함합니다. 각 소스는 `line`, `path`, `status`, `candidates`를 포함합니다. 검사 루트를 사용할 수 없으면 최상위에 `error`가 표시됩니다.

| 종료 코드 | 의미 |
| --- | --- |
| `0` | 검사한 모든 소스 경로가 정확히 일치함 |
| `1` | 커버리지 입력에서 문제 발견 |
| `2` | 사용법, 검사 루트 또는 입출력 오류 |

## 개발

저장소 루트에서 테스트를 실행합니다.

```sh
python -m unittest discover -s tests -v
python scripts/test_generated_lcov.py  # Node.js 24 이상 필요
```
