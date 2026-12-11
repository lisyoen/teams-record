"""1.4.0: 1:1 대화 탭은 my_id 설정이 없어도 본인 메시지를 오른쪽에 그린다(참가자 목록으로 본인 ID 추정)."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

SERVER_PATH = Path(__file__).parents[1] / 'viewer' / 'server.py'


def load_server(name):
    spec = importlib.util.spec_from_file_location(name, SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_db(path, rooms, reactions=()):
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE TB_Chatroom (ChatroomID TEXT, Title TEXT, ParticipantInfos TEXT, '
                'LastMsgBody TEXT, LastMsgTime INTEGER)')
    con.execute('CREATE TABLE TB_KmMessage (MessageId TEXT, ChatroomId TEXT, Content TEXT, MessageType INTEGER, '
                'SentTime INTEGER, Sender TEXT, Recalled INTEGER DEFAULT 0, DeleteRequesterId TEXT, '
                'ReactionInfo TEXT, FileName TEXT)')
    con.execute('CREATE TABLE TB_KmContact (UserID TEXT, LocalName TEXT, Department TEXT, CompanyName TEXT, Position TEXT)')
    con.execute('CREATE TABLE TB_Workspace (WorkspaceID TEXT, Title TEXT, WorkspaceColor TEXT, DisplayIndex INTEGER)')
    con.execute('CREATE TABLE TB_Channel (ChannelID TEXT, WorkspaceID TEXT, Title TEXT, IsDefault INTEGER, LastMsgTime INTEGER)')
    for rid, uids in rooms:
        pi = json.dumps([[u, {'start': 0, 'end': 150}] for u in uids])
        con.execute('INSERT INTO TB_Chatroom VALUES (?,?,?,?,?)', (rid, '', pi, '', 0))
    for i, ri in enumerate(reactions):
        con.execute('INSERT INTO TB_KmMessage (MessageId,ChatroomId,Content,MessageType,SentTime,Sender,ReactionInfo) '
                    'VALUES (?,?,?,?,?,?,?)', ('r%d' % i, 'room1', 'x', 0, 1, 'x', ri))
    con.commit()
    con.close()


ME, A, B_ = '100000000000001', '200000000000002', '300000000000003'


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.delenv('TEAMS_RECORD_MY_ID', raising=False)
    module = load_server('teams_record_server_km_my_id_%s' % tmp_path.name)
    monkeypatch.setattr(module, 'MY_ID', None)
    module.DB = str(tmp_path / 'a.db')
    return module


def test_detects_me_as_most_common_participant(server):
    make_db(server.DB, [('room1', [ME, A]), ('room2', [B_, ME]), ('room3', [ME, A, B_])])
    assert server.detect_km_my_id() == ME


def test_configured_my_id_wins(server, monkeypatch):
    make_db(server.DB, [('room1', [ME, A]), ('room2', [ME, B_])])
    monkeypatch.setattr(server, 'MY_ID', A)
    assert server.detect_km_my_id() == A


def test_single_room_falls_back_to_my_reaction(server):
    ri = json.dumps([{'emoji': 1, 'count': 1, 'users': ME, 'isMine': True},
                     {'emoji': 2, 'count': 1, 'users': A, 'isMine': False}])
    make_db(server.DB, [('room1', [ME, A])], reactions=[ri])
    assert server.detect_km_my_id() == ME


def test_ambiguous_returns_none(server):
    make_db(server.DB, [('room1', [ME, A])])
    assert server.detect_km_my_id() is None


def test_km_messages_get_read_receipt_and_title_without_config(server):
    make_db(server.DB, [('room1', [ME, A]), ('room2', [ME, B_])])
    con = sqlite3.connect(server.DB)
    con.execute("INSERT INTO TB_KmContact VALUES (?,?,?,?,?)", (A, '상대', '그룹', '회사', ''))
    con.execute("INSERT INTO TB_KmContact VALUES (?,?,?,?,?)", (ME, '나', '그룹', '회사', ''))
    con.execute("INSERT INTO TB_KmMessage (MessageId,ChatroomId,Content,MessageType,SentTime,Sender) VALUES ('m1','room1','hi',0,100,?)", (ME,))
    con.execute("INSERT INTO TB_KmMessage (MessageId,ChatroomId,Content,MessageType,SentTime,Sender) VALUES ('m2','room1','yo',0,110,?)", (A,))
    con.commit()
    con.close()
    server._KM_MY_CACHE['key'] = None
    msgs = server.api_messages('km', 'room1')
    mine = [m for m in msgs if m['s'] == ME][0]
    other = [m for m in msgs if m['s'] == A][0]
    assert mine['rt'] == 1 and mine['rd'] == 1
    assert 'rt' not in other
    boot = server.api_bootstrap()
    assert boot['my'] is None          # 채널 탭은 설정값만 사용(기존 동작 유지)
    assert boot['my_km'] == ME
    assert [r['t'] for r in boot['rooms'] if r['i'] == 'room1'] == ['상대']


def test_page_has_km_style_and_auto_refresh_controls(server):
    page = server.PAGE
    for needle in ('id="autoRef"', 'value="0"', 'value="1"', 'value="5"', 'value="10"', 'value="30"', 'value="60"',
                   'setAutoRefresh', 'doRefresh(true)', 'reloadOpenConv', "box.classList.toggle('km',isKm)",
                   'const me=isKm?MYKM:MY', '#msgBody.km .bubble.me'):
        assert needle in page, needle
