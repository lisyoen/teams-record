"""1.4.7: 설정 창(동작 구조·폴더, 통계) — 경로 목록·통계 집계·열기 화이트리스트."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

SERVER_PATH = Path(__file__).parents[1] / 'viewer' / 'server.py'


def load_server(name, db):
    spec = importlib.util.spec_from_file_location(name, SERVER_PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.DB = str(db)
    m._ARCHIVE = str(db)
    m._KM_MY_CACHE['key'] = None
    return m


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv('TEAMS_RECORD_MY_ID', 'ME')
    db = tmp_path / 'teams-archive.db'
    con = sqlite3.connect(db)
    con.executescript(
        'CREATE TABLE TB_Chatroom(ChatroomID TEXT,Title TEXT,ParticipantInfos TEXT,LastMsgBody TEXT,LastMsgTime INTEGER);'
        'CREATE TABLE TB_KmMessage(MessageId TEXT,ChatroomId TEXT,Content TEXT,MessageType INTEGER,SentTime INTEGER,Sender TEXT,Recalled INTEGER DEFAULT 0,DeleteRequesterId TEXT,ReactionInfo TEXT,FileName TEXT);'
        'CREATE TABLE TB_KmContact(UserID TEXT,LocalName TEXT,Department TEXT,CompanyName TEXT,Position TEXT);'
        'CREATE TABLE TB_Workspace(WorkspaceID TEXT,Title TEXT,WorkspaceColor TEXT,DisplayIndex INTEGER);'
        'CREATE TABLE TB_Channel(ChannelID TEXT,WorkspaceID TEXT,ChannelType INTEGER DEFAULT 0,Title TEXT,ParticipantInfos TEXT,IsDefault INTEGER DEFAULT 0,LastMsgTime INTEGER);'
        'CREATE TABLE TB_KtMessage(MessageId TEXT,ChannelID TEXT,Content TEXT,MessageType INTEGER,SentTime INTEGER,Sender TEXT,Recalled INTEGER DEFAULT 0,Deleted INTEGER DEFAULT 0,ReactionInfo TEXT,ParentMsgId TEXT,ReplyTotalCount INTEGER DEFAULT 0);'
    )
    con.execute("INSERT INTO TB_KmContact VALUES('ME','나','','','')")
    con.execute("INSERT INTO TB_KmContact VALUES('A','홍길동','그룹','회사','')")
    con.execute("INSERT INTO TB_Channel VALUES('c1','w1',0,'공지','',1,0)")
    con.execute("INSERT INTO TB_Chatroom VALUES('r1','','[]','',0)")
    for i in range(10):
        con.execute("INSERT INTO TB_KtMessage VALUES(?,?,?,?,?,?,0,0,NULL,NULL,0)",
                    ('k%d' % i, 'c1', 'm', 0 if i % 2 else 13, 1000 + i, 'ME' if i % 2 else 'A'))
    for i in range(4):
        con.execute("INSERT INTO TB_KmMessage(MessageId,ChatroomId,Content,MessageType,SentTime,Sender) VALUES(?,?,?,?,?,?)",
                    ('m%d' % i, 'r1', 'x', 0, 2000 + i, 'ME'))
    con.commit(); con.close()
    return load_server('trset_%s' % tmp_path.name, db)


def test_collect_paths_has_known_entries(server):
    d = server.collect_paths()
    labels = [it['label'] for it in d['items']]
    assert '누적 대화 아카이브(DB)' in labels
    assert 'Teams Record 설치 폴더' in labels
    for it in d['items']:
        assert 'path' in it and 'kind' in it and 'exists' in it and 'desc' in it


def test_stats_counts_and_talkers(server):
    st = server.api_stats()
    assert st['summary']['kt_total'] == 10 and st['summary']['km_total'] == 4
    assert st['summary']['channels'] == 1 and st['summary']['rooms'] == 1
    names = {t['name']: t['count'] for t in st['top_talkers']}
    assert names.get('나') == 5 + 4 and names.get('홍길동') == 5   # kt+km 합산, 이름 매핑
    assert st['top_channels'][0]['name'] == '공지' and st['top_channels'][0]['count'] == 10
    tmap = {t['name']: t['count'] for t in st['types']}
    assert tmap.get('텍스트') and tmap.get('파일·이미지')


def test_open_path_rejects_unlisted(server):
    ok, err = server.open_path('/etc/passwd' if server.os.name != 'nt' else 'C:\\Windows')
    assert ok is False and err


def test_page_has_settings_ui(server):
    page = server.PAGE
    for needle in ('id="btnSettings"', 'id="settings"', 'id="stPaths"', 'id="stStats"',
                   'function openSettings', 'function loadStats', 'function openFolder',
                   "fetch('/api/open'", "fetch('/api/paths')", "fetch('/api/stats')"):
        assert needle in page, needle


def test_paths_have_rules_and_stats_have_cards_data(server):
    for it in server.collect_paths()['items']:
        assert it.get('rule'), it['label']          # 환경별 경로 규칙 설명
    st = server.api_stats()
    assert st['summary']['talkers'] == 2
    assert sum(m['count'] for m in st['monthly']) == 14 and all(len(m['name']) == 7 for m in st['monthly'])
    page = server.PAGE
    for needle in ("STAT_SEL", "statdetail", "el.onclick=()=>{STAT_SEL=c.k;show();}", "'경로 규칙: '+it.rule"):
        assert needle in page, needle


def test_channel_stats_have_workspace_full_name_and_wider_box(server):
    con = server.sqlite3.connect(server.DB)
    con.execute('CREATE TABLE IF NOT EXISTS TB_Workspace(WorkspaceID TEXT,Title TEXT,WorkspaceColor TEXT,DisplayIndex INTEGER)')
    con.execute("INSERT INTO TB_Workspace VALUES('w1','영업팀','',0)")
    con.commit(); con.close()
    st = server.api_stats()
    assert st['top_channels'][0]['full'] == '영업팀-공지'
    assert 'bn.title=x.full||x.name' in server.PAGE
    assert '.setbox{background:#fff;width:1080px;' in server.PAGE
