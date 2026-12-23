import numpy as np

from avatar.speakers import SpeakerBook


def _cluster(rng, center, n, noise=0.15):
    return [center + rng.normal(0, noise, center.shape) / np.sqrt(center.size) * 4 for _ in range(n)]


def test_two_voices_become_two_stable_speakers():
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=192), rng.normal(size=192)
    book = SpeakerBook()
    ids = []
    for ea, eb in zip(_cluster(rng, a, 6), _cluster(rng, b, 6)):
        ids.append((book.assign(ea), book.assign(eb)))
    assert len(book.speakers) == 2
    assert len({i for i, _ in ids}) == 1 and len({j for _, j in ids}) == 1
    assert ids[0][0] != ids[0][1]


def test_missing_embedding_reuses_last_speaker():
    rng = np.random.default_rng(1)
    book = SpeakerBook()
    first = book.assign(rng.normal(size=192))
    assert book.assign(None) == first
    assert book.speakers[first].count == 2


def test_missing_embedding_with_no_history_creates_one():
    book = SpeakerBook()
    assert book.assign(None) == 1


def test_rename_and_by_name():
    book = SpeakerBook()
    sid = book.assign(np.ones(8))
    book.rename(sid, "张三")
    assert book.name_of(sid) == "张三"
    assert book.by_name("张三") == sid
    other = book.by_name("李四")
    assert other != sid and book.name_of(other) == "李四"
    assert book.name_of(None) == "有人"


def test_centroid_follows_new_samples():
    book = SpeakerBook()
    v = np.zeros(8); v[0] = 1
    sid = book.assign(v)
    w = np.zeros(8); w[0], w[1] = 1, 0.6
    assert book.assign(w) == sid
    assert book.speakers[sid].centroid[1] > 0


def test_short_unmatched_segment_goes_to_last_speaker_not_a_new_one():
    rng = np.random.default_rng(2)
    book = SpeakerBook()
    first = book.assign(rng.normal(size=192), seconds=5)
    assert book.assign(rng.normal(size=192), seconds=1.2) == first      # 短句、对不上：算刚才那位
    assert len(book.speakers) == 1
    second = book.assign(rng.normal(size=192), seconds=4)                # 长句、对不上：新的人
    assert second != first and len(book.speakers) == 2


def test_short_segment_does_not_move_centroid():
    book = SpeakerBook()
    v = np.zeros(8); v[0] = 1
    sid = book.assign(v, seconds=5)
    w = np.zeros(8); w[0], w[1] = 1, 0.6
    assert book.assign(w, seconds=1.0) == sid
    assert book.speakers[sid].centroid[1] == 0


def test_similar_but_distinct_voices_split_at_threshold():
    book = SpeakerBook()
    a = np.zeros(8); a[0] = 1
    b = np.zeros(8); b[0], b[1] = 0.45, 0.893         # 与 a 的相似度 0.45，低于 0.5
    assert book.assign(a, seconds=5) != book.assign(b, seconds=5)


def test_keeps_the_scores_behind_its_last_decision():
    """认成了谁、和每个人有多像，留给日志：同一个人被分成两位时靠它查。"""
    rng = np.random.default_rng(5)
    a, b = rng.normal(size=192), rng.normal(size=192)
    book = SpeakerBook()
    book.assign(a); book.assign(b)
    assert book.assign(a + rng.normal(0, 0.05, 192)) == 1
    assert book.last_scores["说话人1"] > 0.9 > 0.3 > book.last_scores["说话人2"]
    book.assign(None)
    assert book.last_scores == {}              # 太短、没有声纹：没有可比的


def test_merging_moves_the_voice_and_forgets_the_old_number():
    book = SpeakerBook()
    a = book.assign(np.array([1.0, 0.0]), 4)
    b = book.assign(np.array([0.0, 1.0]), 4)
    book.rename(a, "张三")
    assert book.speakers[a].locked and not book.speakers[b].locked     # 改过名的就是用户认过的
    book.merge(b, a)
    assert list(book.speakers) == [a] and book.speakers[a].count == 2
    assert book.last_id == a
    assert book.assign(np.array([0.1, 1.0]), 4) == a                    # 并过来的声音也认得


def test_short_unknown_voices_never_fall_back_to_someone_known_by_name():
    book = SpeakerBook()
    other = book.assign(np.array([1.0, 0.0]), 4)
    me = book.by_name("老方")                       # 麦克风那一路就是我，不靠声纹
    assert book.assign(None) == other               # 线上一句没声纹的短话：沿用上一位「听出来的」人，不是我
    book2 = SpeakerBook()
    me2 = book2.by_name("老方")
    assert book2.assign(None) != me2


def test_long_segment_needs_to_be_more_alike_to_join_someone():
    """长句的声纹可靠：15 秒以上的一句和谁都不到 0.55，就是新来的人（2026-11-20 那场，
    第三位女生的第一句 21 秒、和前两位混出来的声纹 0.53，被并了进去）。短一些的句子仍按 0.5。"""
    a = np.zeros(8); a[0] = 1
    b = np.zeros(8); b[0], b[1] = 0.53, 0.848           # 与 a 的相似度 0.53：在 0.5 和 0.55 之间
    book = SpeakerBook()
    first = book.assign(a, seconds=20)
    assert book.assign(b, seconds=20) != first
    book2 = SpeakerBook()
    first = book2.assign(a, seconds=20)
    assert book2.assign(b, seconds=10) == first
