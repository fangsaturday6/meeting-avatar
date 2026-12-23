"""从磁盘上把一场会还原成逐句的样子，重新分完再写回去。"""
from avatar.archive import _epoch, dialogue_of, minutes_of, polished_of
from avatar.resplit import head_of, rebuild, written_back

TEXT = """---
id: 2026-11-12_235950
title: 登录排期
started: 2026-11-12 23:59:50
ended: 2026-11-13 00:01:00
bot: 小克
owner: 老方
speakers: 说话人3、李工
lines: 4
topic:\x20
private: yes
minutes: yes
---

# 会议记录 2026-11-12 23:59

## 纪要

### 结论
- 先做登录

## 整理稿

[23:59:55] 说话人3：旧的整理稿

## 对话

[23:59:52] 小克：我来记录。（被打断）

[23:59:55] 说话人3：我们先做登录，那我做注册。

[00:00:40] 李工：接口文档我来写

## 后台任务

### 查资料：登录方案

[00:00:41] 说话人9：这是任务结果里引用的
"""
T0 = _epoch("2026-11-12 23:59:51")
ROWS = [("mic", {"line_id": 2, "at": 1.0, "seconds": 3.0, "text": "我们先做登录"}),
        ("mic", {"line_id": 3, "at": 4.5, "seconds": 2.0, "text": "那我做注册"}),
        ("mic", {"line_id": None, "at": 8.0, "seconds": 1.0, "text": "回声"})]


def test_heard_lines_come_from_the_recognizer_and_the_rest_from_the_record():
    m = rebuild(TEXT, ROWS, {"mic": T0})
    assert [(l.who, l.speaker, l.text, l.at) for l in m.lines] == [
        ("bot", "小克", "我来记录。", None), ("human", "说话人3", "我们先做登录", 1.0),
        ("human", "说话人3", "那我做注册", 4.5), ("human", "李工", "接口文档我来写", None)]
    assert m.lines[0].cut and m.private and m.lines[-1].t > m.lines[0].t       # 过了零点
    assert m.speakers._new().name == "说话人5"                                 # 新来的不和「说话人3」重名


def test_what_someone_typed_while_others_talked_is_kept():
    text = TEXT.replace("[00:00:40] 李工", "[23:59:56] 李工")
    m = rebuild(text, ROWS, {"mic": T0})
    assert [l.text for l in m.lines if l.speaker == "李工"] == ["接口文档我来写"]
    renamed = TEXT.replace("说话人3：我们先做登录，那我做注册。", "王姐：我们先做登录，那我做注册。")     # 听来的人改过名：不会多出一份
    m = rebuild(renamed, ROWS, {"mic": T0})
    assert [l.text for l in m.lines if l.speaker == "王姐"] == ["我们先做登录", "那我做注册"]


def test_nothing_to_go_by_means_no_rebuild():
    assert rebuild(TEXT, [], {"mic": T0}) is None and rebuild(TEXT, ROWS, {}) is None


def test_writing_back_keeps_everything_but_who_said_it():
    m = rebuild(TEXT, ROWS, {"mic": T0})
    m.people = 2
    m.apply_speakers({3: -1})
    out = written_back(TEXT, m)
    head = head_of(out)
    assert head["people"] == "2" and head["private"] == "yes" and head["title"] == "登录排期" and "说话人5" in head["speakers"]
    assert minutes_of(out) == minutes_of(TEXT) and polished_of(out) == ""
    assert "说话人5：那我做注册" in dialogue_of(out) and out.endswith("说话人9：这是任务结果里引用的\n")


def test_pieces_of_a_cut_line_are_stamped_when_each_was_finished():
    m = rebuild(TEXT, ROWS, {"mic": T0})
    line = next(l for l in m.lines if l.id == 2)
    end = line.t
    m.apply_speakers({}, {2: [(0.0, 1.0, line.speaker_id, "我们"), (1.0, 3.0, -1, "先做登录")]})
    got = [l.t for l in m.lines if l.who == "human"]
    assert got == sorted(got) and got[0] == end - 2 and got[1] == end


def test_new_speakers_are_numbered_one_after_another():
    m = rebuild(TEXT.replace("、李工", "").replace("[00:00:40] 李工：接口文档我来写\n\n", ""),
                ROWS[:2] + [("mic", {"line_id": 5, "at": 9.0, "seconds": 2.0, "text": "测试交给我"})], {"mic": T0})
    m.apply_speakers({2: -1, 3: -1, 5: -2})
    assert [l.speaker for l in m.lines if l.who == "human"] == ["说话人4", "说话人4", "说话人5"]
