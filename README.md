# 말로 시키는 게임 플레이와 QA

한국어로 시키면 AI가 **게임 화면만 보고** 키보드와 마우스로 플레이한다. 게임 코드를 고치거나 게임 내부 정보를 읽지 않는다. 게임이 어디서 도느냐에 따라 두 버전이 있고, 서로 독립적이다.

| | 맥 버전 | 윈도우 버전 |
|---|---|---|
| 게임이 도는 곳 | 이 맥 | AWS의 윈도우 PC (Tesla T4) |
| 화면 받기와 입력 | 직접 만든 코드 | Lumine 2 공식 클라이언트 그대로 |
| 게임을 앞에 띄워야 하나 | 아니요 | 예 (맥은 자유롭게 사용) |
| AI 응답 (왕복 중간값) | 약 0.14초 | 약 0.08초 |
| 한국어로 실시간 지시, 조작법 자동 읽기 | O | O |
| 테스트 목록 실행, 결함 판정, 리포트 | O | 아직 없음 |
| 게임 PC 화면을 직접 보려면 | 맥 화면 그대로 | Amazon DCV → https://localhost:8443 |
| 실행 | `./start.sh` → http://localhost:7788 | `windows/start.sh` → http://localhost:7799 |

**역할은 이렇게 나뉜다.** 실시간 플레이는 [Lumine 2](https://github.com/LumineResearch/Lumine2)(게임 전용 9B 모델, H100에서 실행)가 전부 한다. Claude(Amazon Bedrock)는 시작 전에 조작법을 읽고 한국어 지시를 번역한다. QA 테스트와 턴제 게임은 Claude가 화면을 보고 직접 조작하고 판정한다.

> 온라인 게임은 자동 조작을 약관으로 금지하는 경우가 많고 계정이 정지될 수 있다. 운영사가 허락한 계정과 환경에서만 쓴다.

---

## 맥 버전

![맥 버전 전체 구조](docs/img/mac-1.png)

(그림 원본: [docs/architecture-mac.html](docs/architecture-mac.html))

![맥 버전 화면](docs/img/mac-dashboard.jpg)

*녹화된 와우 판을 실제 대시보드에 다시 재생한 화면. "RestedXP 안내를 따라가"라는 지시로 214야드 밖에서 목표 건물 앞까지 간 장면이다. 채팅과 캐릭터 이름은 가렸다.*

### 어떻게 동작하나

1. **조작법 읽기.** 화면에서 기술 칸을 찾아 하나씩 마우스를 올리고, 뜨는 설명을 읽어 "천벌: Two, 1.7초 서 있어야 함" 같은 조작표를 만든다. 아무 키도 누르지 않는다. 다음부터는 모양이 바뀐 칸만 다시 읽는다. 결과는 `게임 정보`의 조작법 칸에 보이고, 고치면 고친 내용이 우선한다.
2. **지시.** "주변 몬스터 사냥해"를 짧은 영어 목표로 바꾼다. 싸우는 지시에는 조작표에서 고른 주 공격 기술이 들어간다. "평타만 치네" 같은 불평은 반대로 하라는 뜻으로 옮긴다.
3. **플레이.** 게임 창을 H.264 영상(초당 15장)으로 GPU 서버에 보낸다. 모델은 초당 5번, 다음 0.2초 동안의 키와 마우스를 답한다. 맥은 그 입력을 게임 창에만 전달하므로 다른 일을 해도 된다.
4. **바꾸기.** 도는 중에 또 말하면 목표가 바뀌고 모델이 그 자리에서 다시 생각한다. "멈춰"는 번역을 거치지 않는다.
5. **기록.** 1초마다 화면, 지시, 모델의 생각, 누른 키를 `runs/commands/`에 남긴다.

![지시 한 번이 지나가는 순서](docs/img/mac-2.png)

![0.2초 한 주기](docs/img/mac-3.png)

![모델에게 가는 것과 돌아오는 것](docs/img/mac-4.png)

입력창 옆 **지휘관**을 켜면 Claude가 지켜보다가 막혔을 때 지시를 바꾸고 메뉴를 대신 누른다. 기본은 꺼짐이다. 자주 끼어들수록 모델의 최근 기억이 지워져 더 못했다.

### QA 테스트

![QA 테스트 흐름](docs/img/mac-5.png)

![QA 리포트](docs/img/qa-report.jpg)

한 줄에 하나씩 평소 말로 적으면 테스트 설계 → 실행 → 화면으로 판정 → 실패하면 재실행 → 리포트(HTML, `junit.xml`) 순서로 돈다.

- 판정은 `게임 정보`의 기획서(기대 동작)를 기준으로 한다. 확신이 낮으면 결함으로 올리지 않고 보류한다.
- "변화가 없다" 같은 결과는 입력이 닿은 장면이 있어야 인정한다. 게임이 꺼지거나 화면이 5초 넘게 검으면 결함으로 기록한다.

직접 만든 시험용 게임 EMBERFALL에 결함을 5개씩 심은 빌드로 확인했다.

| 빌드 | 테스트 | 결과 |
|---|---|---|
| rc1 (결함 5개) | 4개 | 3개를 결함으로 등록. 1개는 판정 설명에만 적고 등록하지 못함 |
| rc2 (결함 5개) | 2개 | 2개를 결함으로 등록 |
| 정상 빌드 | 5개, 두 번 | 잘못 올린 결함 0건. 한 번은 5개 통과, 한 번은 4개 통과·1개 보류 |

---

## 윈도우 버전

![윈도우 버전 전체 구조](docs/img/win-1.png)

(그림 원본: [docs/architecture-windows.html](docs/architecture-windows.html))

![윈도우 버전 화면](docs/img/windows-dashboard.jpg)

*녹화된 와우 판을 실제 대시보드에 다시 재생한 화면. 채팅과 캐릭터 이름은 가렸다.*

### 어떻게 동작하나

1. **연결.** 윈도우 PC의 `pc_agent.py`가 게임 옆에서 돈다. 맥 대시보드와는 SSM 터널로만 이어지고, 인터넷에 열린 곳은 없다.
2. **고르기.** 윈도우에서 켜져 있는 창 목록에서 게임을 고른다.
3. **조작법 읽기와 지시.** 맥 버전과 같다. 읽은 설명 창은 사진으로 저장해 나중에 대조할 수 있다. 칸이 하나라도 바뀌면 전부 다시 읽는다.
4. **플레이.** Lumine 2 공식 클라이언트의 반복 구조를 수정하지 않고 쓴다. 바깥에서 지시문만 갈아 끼운다. 실제 게임 커서(공격, 줍기 모양)가 모델에게 보인다.
5. **안전장치.** `AI가 절대 누르지 않을 키`는 모델이 눌러도 게임에 전달하지 않는다. 기본값은 채팅 키와 가방 키다. 시험 중에 모델이 가방을 열고 아이템을 버린 적이 있다. "가방 열어"처럼 직접 말하면 그 지시 동안만 풀리고, 채팅 키는 풀리지 않는다. 마우스로 단추를 누르는 것까지는 막지 못한다. 대시보드와 연결이 끊기면 키를 놓고 멈춘다.

![지시 한 번이 지나가는 순서](docs/img/win-2.png)

![조작법을 스스로 읽는 과정](docs/img/win-3.png)

![열려 있는 통로](docs/img/win-4.png)

![맥 버전과 다른 점](docs/img/win-5.png)

### 원격 화면: Amazon DCV

윈도우 PC에는 모니터가 없으므로, 사람은 [Amazon DCV](https://aws.amazon.com/hpc/dcv/)로 그 화면을 보고 만진다. EC2에서는 DCV 요금이 따로 없다.

```
맥 브라우저 https://localhost:8443 ── SSM 터널 ── 윈도우 PC의 DCV 서버 ── 윈도우 바탕화면
```

- **쓰는 때**: 윈도우 로그인, 게임 설치와 로그인, 게임 설정, 캐릭터를 시작할 곳에 세우기. 평소 지시와 구경은 대시보드(7799)로 한다.
- **AI와는 관계없다.** Lumine 2는 DCV가 보내는 화면이 아니라 PC 안에서 직접 캡처한 화면을 본다. DCV 화질이나 끊김은 AI의 플레이에 영향을 주지 않는다.
- **화면은 1920×1080으로 맞춘다.** 모델이 그 크기로 배웠다. 브라우저 창 크기에 따라 해상도가 바뀌지 않게 설정하지만, 처음 접속했을 때 1280×800으로 뜬 적이 있다. 그러면 PC에서 `dcv set-display-layout --session console 1920x1080+0+0`을 실행한다.
- **플레이 중에는 DCV에서 마우스와 키보드를 만지지 않는다.** AI와 같은 커서를 쓴다.
- 인증서를 PC가 스스로 만들어서 브라우저가 경고를 띄운다. 비밀번호는 `windows.py password`로 꺼낸다. DCV 포트는 인터넷에 열려 있지 않다.

---

## 설치

**공통**: macOS 14+, Xcode 명령줄 도구, [uv](https://docs.astral.sh/uv/), Bedrock의 Claude에 접근할 수 있는 AWS 자격 증명, [session-manager-plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html).

```sh
cd platform
uv run python ../infra/lumine.py up        # GPU 서버. 설치에 30분쯤. log 로 확인
uv run python ../infra/lumine.py tunnel    # 맥 버전이 쓰는 터널. 켜 둔다
../start.sh                                # http://localhost:7788
```

맥 버전은 터미널 앱에 '화면 및 시스템 오디오 녹음'과 '손쉬운 사용' 권한이 필요하다. GPU 서버가 없으면 Claude가 대신 조작한다(느리다).

```sh
uv run python ../infra/windows.py up       # 윈도우 PC. GPU 서버와 같은 네트워크에 만든다
uv run python ../infra/windows.py password # Administrator 비밀번호
uv run python ../infra/windows.py tunnel   # DCV 원격 화면. https://localhost:8443 에서 로그인하고 게임 설치
../windows/start.sh                        # http://localhost:7799
```

아직 자동화하지 못한 것: 윈도우 PC에서 GPU 서버로 가는 8001번 연결과, `pc_agent.py`를 PC에 올려 시작하는 일은 손으로 해야 한다(`windows/remote.py`의 `put`, `on_screen`).

**비용** (도쿄, 켜져 있는 동안): H100 `p5.4xlarge` 시간당 $8.60, 윈도우 `g4dn.2xlarge` 약 $1.38, 여기에 NAT와 디스크. GPU 서버는 부팅 8시간 뒤 저절로 꺼지고, **윈도우 PC는 꺼지지 않는다.** `stop`으로 끄고 `destroy`로 지운다. H100은 자리가 없어 다시 못 켤 수도 있다.

## 한계

- **시킨 일을 자주 벗어난다.** Lumine 2는 메인 퀘스트를 따라가는 플레이로 배워서, 사냥을 시켜도 퀘스트 목록이나 지도를 연다. 공식 클라이언트와 윈도우에서도 같았다.
- **배운 것과 다르면 약하다.** 와우는 드워프 사냥꾼으로만 배워서, 드루이드로 하면 없는 사냥꾼 기술을 쓰려고 한다. 시전하는 동안 서 있어야 하는 기술을 잘 쓰지 않는다.
- 층이 있는 건물, 동굴, 메뉴 조작, 글자 읽기에 약하다. 몇 분 전 일은 잊는다.
- Claude가 조작하는 QA 테스트는 한 번에 1~3초가 걸려 빠른 전투에는 맞지 않는다.
- 소리, 프레임 속도, 화면에 나오지 않는 값은 확인하지 못한다. 결함은 첨부된 화면으로 사람이 한 번 확인한다.
- 게임 화면이 Bedrock과 GPU 서버로 전송된다. GPU 서버는 동시에 한 곳만 쓸 수 있다.
- 맥의 백그라운드 입력은 비공개 기능을 써서 macOS 업데이트로 막힐 수 있다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `platform/emberqa/` | 맥 버전. `lumine`(모델 연결과 입력), `live`(실시간 지시), `study`(조작법 읽기), `agent`·`design`·`runner`(QA 테스트), `body`·`quiet`(창 화면과 입력) |
| `platform/bridge/` | 창 화면을 받아 영상으로 만드는 Swift 프로그램 |
| `platform/profiles/` | 게임별 정보: 조작법, 기획서, 테스트 묶음 |
| `windows/` | 윈도우 버전. `app`(대시보드), `brain`(Claude에게 묻는 부분), `pc_agent`(PC에서 도는 부분) |
| `infra/` | AWS 서버를 만들고 지우는 스크립트 |
| `game/`, `assets/` | 시험용 게임 EMBERFALL (Three.js, Blender). `game/build-mac.sh`로 빌드. `-build rc`, `rc2`에 결함이 들어 있다 |

## 쓴 오픈소스

[Lumine 2](https://github.com/LumineResearch/Lumine2) (Apache-2.0, 모델과 클라이언트, 지시문 형식) · [Freefall](https://github.com/walidboulanouar/freefall) (MIT, 명령 문법과 맥 입력) · [Cua Driver](https://github.com/trycua/cua) (MIT, 백그라운드 입력 방식). World of Warcraft는 Blizzard Entertainment의 상표이며 이 저장소와 관계가 없다.
