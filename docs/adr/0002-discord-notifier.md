# 0002. 알림 채널로 Slack 대신 Discord, `Notifier` 인터페이스 뒤에 둠

- 상태: 채택 (M3, #28, #29)

## 맥락

설계 초안은 Slack이었지만 개인 프로젝트에서 데모용 워크스페이스와 앱 승인을 준비하기 번거롭다. Discord는 웹후크와 봇을 바로 만들 수 있다. 다만 실제 회사 환경은 Slack일 가능성이 높다.

## 결정

- 알림은 `common/notifier.py`의 `Notifier` 프로토콜(`send(Notification)`)로 추상화한다.
- 구현은 `DiscordWebhookNotifier`, 설정이 없으면 `NullNotifier`.
- 승인 버튼과 슬래시 명령은 선택 설치(`--extra discord`)인 봇(`bots/discord_bot.py`)이 맡고, 서버 API(`/agents/compliance/runs/{id}/approve`)만 호출한다.
- 알림 실패는 실행 결과를 바꾸지 않는다(`notify_safely`, `channel='notify'`로 기록).

## 결과

- Slack으로 바꿀 때는 `SlackWebhookNotifier` 하나와 `notifier_from_env` 분기만 추가하면 된다.
- 봇이 API만 호출하므로 승인 로직이 웹 UI와 같다.
