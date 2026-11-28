# musicxml-standard-v1 전달 직렬화

3단계에서 실제 원본 출력으로 확인한 구체화다. API JSON 필드나 음악적 보정 정책을 변경하지 않는다.

원본 homr 480의 출력에는 pitch의 alter가 octave 뒤, note의 voice가 type 뒤, attributes의 key가 clef 뒤에 있는 경우가 있다. 그대로 두면 W3C MusicXML 4.0 XSD가 거절한다. 원본 Python은 그대로 두고 래퍼의 출력 직렬화에서 **세 종류 요소의 자식 순서만** 표준 순서로 정돈한다.

- pitch: step → alter → octave
- note: grace/cue/chord/pitch/rest/duration/tie → editorial·voice → type/dot/accidental/time-modification → stem/notehead/staff/beam/notations/lyric 등 표준 순서
- attributes: editorial → divisions/key/time/staves → clef 및 기타 표준 속성 순서

원래 자식 요소·속성·값은 보존하고 같은 종류의 여러 요소 사이 순서도 유지한다. 마디 안 note/backup/forward 순서는 바꾸지 않는다. 표준에 없는 요소·속성은 삭제하며 통과시키지 않고 실패로 분류한다. imgpos 주석·DTD·처리명령 제외는 기존 경계 정제 정책이다.

이는 빔·반복·임시표 등의 음악 후처리를 서버로 옮기는 작업이 아니다. 음표 수·음높이·길이·성부·반복·마디 구조의 보존을 raw/전달본 비교로 검증한다. 이 묶음에서 다른 의미 변환이 필요하면 새 프로필과 계약 검토가 필요하다.
