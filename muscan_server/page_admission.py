"""설치별 곡 하나·하위 페이지 세 개. 구버전 요청은 기존 단일 실행을 유지한다."""
from .store import ACTIVE
from .errors import Problem

def admitted(active_rows,song_id,limit=3):
    rows=[r for r in active_rows if r and r['state']in ACTIVE and not r.get('deleted')]
    if rows and (not song_id or any(r.get('client_song_id')!=song_id for r in rows)):
        raise Problem('ACTIVE_JOB_LIMIT',3)
    if len(rows)>=limit:raise Problem('ACTIVE_JOB_LIMIT',3)
    return [r['id']for r in rows]
