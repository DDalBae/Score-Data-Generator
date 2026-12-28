# Score Data Generator

[English](README.md) · **한국어**

**한 곡에서 악보 이미지, MIDI, 음표별 정답 데이터를 함께 만듭니다.**

Score Data Generator는 편성, 박자, 길이 같은 조건을 JSON으로 받아 규칙에 따라 음악을 만드는 Python 도구입니다. 같은 곡을 총보와 파트보, 기타 오선보와 TAB으로 비교할 수 있습니다. 악보 인식(OMR)용 데이터를 만들 때는 인쇄된 음표의 위치에서 원곡의 성부, 음높이, 시작 시각까지 추적할 수 있습니다.

**개발자 프리뷰** · CPython 3.13 · 악보 조판 [Verovio](THIRD_PARTY_NOTICES.md)

[빠른 시작](#빠른-시작) · [한 곡을 두 가지 기보로 비교하기](#한-곡을-두-가지-기보로-비교하기) · [생성 조건](#생성-조건-바꾸기) · [출력 파일](#출력-파일) · [데이터셋](#악보-인식용-데이터) · [현재 한계](#현재-한계)

| 피아노 독주 · 3/4박자 | B♭ 클라리넷 두 대와 첼로 · 4/4박자 |
| :---: | :---: |
| [![피아노 8마디 악보. 화음 반주와 움직이는 내성이 번갈아 나타난다.](docs/images/piano.png)](docs/images/piano.png) | [![트리오 8마디 총보. 세 악기의 리듬과 잇단음표가 서로 다른 위치에서 시작한다.](docs/images/trio.png)](docs/images/trio.png) |
| 첫 마디의 짧은 화음이 2마디에서 풀어지고, 3마디에는 반주가 먼저 들어옵니다. | 2마디의 제2클라리넷 다섯잇단음표와 7마디에서 시차를 두고 시작하는 셋잇단음표를 비교해 보세요. |

이 문서의 악보는 개발 중 생성한 원본입니다. 이미지를 누르면 원래 크기로 볼 수 있습니다. 아래 명령은 예제의 조건으로 새 곡을 만듭니다.

## 빠른 시작

CPython 3.13으로 `pyproject.toml`이 있는 폴더에서 실행하세요. Windows에서는 `python` 대신 `py -3.13`을 사용할 수 있습니다. 실행할 때마다 프로젝트 바깥에 **아직 존재하지 않는 출력 경로**를 지정합니다.

### 1. 피아노 8마디를 만들고 들어보기

음악과 MIDI는 Python 표준 라이브러리만으로 생성할 수 있습니다.

```sh
python -B tools/source_python.py compose --request examples/piano.json --options examples/options/two-pages.json --midi notes --output ../piano-demo
```

`../piano-demo/preview.mid`를 재생하거나 MEI(Music Encoding Initiative) 뷰어로 `score.mei`를 열어 보세요.

> **악보에 적힌 음과 MIDI에서 새로 울리는 음은 왜 개수가 다를까요?**
>
> 이전 피아노 예제에서는 화음 안의 음을 하나씩 세면 **177개**였고, MIDI에서 새로 시작하는 음은 **176개**였습니다. 4마디의 음 하나가 5마디까지 붙임줄로 이어졌기 때문입니다. 악보에는 두 음표의 위치가 모두 필요하고, 재생할 때는 한 번만 소리를 냅니다. 지금은 실행할 때마다 음악이 달라지므로 이 숫자도 달라질 수 있습니다.

### 2. PNG로 인쇄하기

호환되는 패키지를 사용할 수 있는 환경에서 선택 의존성을 한 번 설치한 뒤 같은 Python으로 실행하세요.

```sh
python -m pip install -r requirements-render.txt
python -B tools/source_python.py preview --composition ../piano-demo --output ../piano-print
```

`../piano-print/preview.json`의 `png` 목록에서 각 페이지의 상대 경로를 확인할 수 있습니다.

## 한 곡을 두 가지 기보로 비교하기

| 기타 오선보 · 6/8박자 | 같은 곡의 6선 TAB |
| :---: | :---: |
| [![기타 오선보. 두 성부와 첫 마디의 Bm 코드 다이어그램.](docs/images/guitar.png)](docs/images/guitar.png) | [![같은 기타곡의 타브 악보. 각 음의 현과 프렛 번호를 표시한다.](docs/images/guitar-tab.png)](docs/images/guitar-tab.png) |

3마디의 위쪽 이음줄과 6마디의 아래쪽 이음줄을 따라가 보세요. 오선보에서는 음높이를, TAB에서는 어느 현의 몇 번째 프렛을 짚는지 읽을 수 있습니다. 두 악보는 같은 음과 시간을 공유하며 줄바꿈은 각각 정할 수 있습니다.

```sh
python -B tools/source_python.py compose --request examples/guitar.json --options examples/options/guitar.json --midi ensemble --output ../guitar-demo
```

`../guitar-demo/score.mei`와 `../guitar-demo/views/tab_001/score.mei`를 비교하세요. 이 예제는 기타 한 대의 두 성부를 함께 재생하기 위해 `--midi ensemble`을 사용합니다.

## 생성 조건 바꾸기

`examples/`의 요청 파일을 복사해 조건을 바꾸세요. 현악 사중주, 관악 오중주, 마림바, 밴드, 무가사 성악과 피아노 등도 예제로 살펴볼 수 있습니다.

| 바꾸고 싶은 것 | 관련 필드 | 확인할 점 |
| --- | --- | --- |
| 편성과 파트 | `family`, `instrument`, `parts` | 악기마다 음역, 이조, 기법과 지원하는 악보 형식이 다릅니다. |
| 길이와 박자 | `body_measures`, `meter`, `quarter_bpm` | `[3, 4]`는 3/4박자를 뜻합니다. 템포는 4분음표 기준입니다. |
| 난도와 전개 | `difficulty`, `phrase_form`, `development_scope` | 지원하는 편성에서 악구가 앞선 소재를 변형하거나 성부가 독립적으로 전개되도록 설정할 수 있습니다. |
| 음악을 구성하는 방식 | `composition_strategy`, `selection_mode` | 화성, 선율 또는 음군에서 출발해 조건에 맞는 후보를 선택합니다. |
| 페이지와 파트보 | `primary_pages`, `all_parts` | 총보와 개별 파트에 서로 다른 줄바꿈을 지정할 수 있습니다. |

`context_weighted`는 음악적 선호를 반영합니다. `free`는 해당 선택에서 선호 비용을 빼고, `mixed`는 구간별로 두 방식을 섞습니다. 어느 방식에서도 음역, 마디 길이, 붙임줄 조건을 지킵니다. 완성곡 전체가 같은 확률로 뽑힌다는 뜻은 아닙니다.

`support --explain`으로 작곡 전에 조건 조합을 확인할 수 있습니다. 실제 음표 배정과 인쇄 가능 여부는 뒤 단계에서 검사합니다.

```sh
python -B tools/source_python.py support --explain --request examples/quintet-independent.json
```

## 출력 파일

| 파일 | 확인할 수 있는 내용 |
| --- | --- |
| `source.json` | 마디, 성부, 음표, 쉼표, 시작 시각과 길이, 붙임줄 등 음표 사이의 관계 |
| `engraving.json`, `score.mei` | 기본 악보의 표시 계획과 기보 데이터 |
| `views/<id>/` | 파트보나 TAB 등 추가 악보의 자료 |
| `preview.mid`, `timing.json` | MIDI를 요청했을 때의 재생 파일과 원곡 음표별 실제 시작·종료 시각 |
| `composition.json` | 생성 완료 상태, 악보 목록, 파일 무결성 정보 |

## 악보 인식용 데이터

이미지와 정답을 함께 쓰려면 [데이터 생성 및 검증 안내](docs/RUNNING.md#qualified-run-and-independent-verification)를 따라 `run` → `export` → `verify-package` 순서로 진행합니다. `preview`는 페이지를 눈으로 확인하는 용도입니다.

모든 필수 악보가 검사를 통과하면 원본 페이지와 파생 이미지 사이의 좌표 변환을 기록합니다. 별도 프로세스에서 내보낸 패키지를 열어 원곡과 기호의 연결, 이미지, 마스크를 검사할 수 있습니다. `--metadata-only`는 이미지와 마스크 배열 검사를 생략합니다.

| 마스크 | 용도 |
| --- | --- |
| `amodal_staff_coverage` | 기호 뒤에 가려진 부분까지 포함한 오선의 픽셀별 점유율 |
| `overlap_ignore` | 오선과 다른 기호가 겹치는 영역 |
| `sampling_valid_mask` | 좌표 변환 후 원본에서 유효하게 읽을 수 있는 영역 |

## 현재 한계

- **음악적 다양성** — 서로 다른 곡에도 비슷한 선율 윤곽과 반주가 나타날 수 있습니다. 난도는 생성 조건이며 실제 연주 급수와의 대응은 검증하지 않았습니다.
- **조합과 조판** — 편성마다 지원하는 박자, 기법, 악보 형식이 다릅니다. 작곡에 성공해도 지정한 페이지 안에 배치하지 못할 수 있습니다. 성부와 악보 수가 늘면 탐색과 검증 시간도 길어집니다.
- **재생** — MIDI는 음높이와 시간을 확인하는 데 적합합니다. 장식음, 아티큘레이션, 페달의 공명과 연주 뉘앙스는 제한적으로 반영됩니다.
- **실행 환경** — 공개본의 로컬 확인 환경은 Windows x64와 CPython 3.13.9입니다. 데이터 생성 경로는 실행 파일과 글꼴을 추가로 확인합니다. 다른 PC와 운영체제에서의 동작은 별도 검증이 필요합니다.

## 문서와 라이선스

[실행 안내](docs/RUNNING.md) · [설계](docs/ARCHITECTURE.md) · [검증 범위](docs/PIPELINE_PROGRESS.md) · [기여 안내](CONTRIBUTING.md)

조판에는 별도로 설치하는 Verovio 6.2.1(GNU LGPLv3)을 사용합니다. 프로젝트 자체에는 아직 오픈 소스 라이선스가 지정되지 않았습니다. [프로젝트 권리 안내](LICENSE.md)와 [외부 구성 요소 고지](THIRD_PARTY_NOTICES.md)를 확인하세요.
