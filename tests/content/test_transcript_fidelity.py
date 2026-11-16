"""字幕文稿只能改字形、补标点及空白；不得偷偷删减、纠错或新增解释。"""

import pytest
from soota.errors import InputError

from lorelab.content.fidelity import check_transcript, simplified

SOURCE = [
    {"text": "他說海外number one 海外number one"},
    {"text": "13瓦 8~10 MBP 50%"},
    {"text": "金屬電子會逃逸 飛機 我不舉"},
]


def test_preserves_repetitions_numbers_terms_symbols_and_order():
    result = check_transcript(
        SOURCE,
        "# 原题\n\n他说海外number one，海外number one。\n\n13瓦，8~10，MBP，50%。\n\n金属电子会逃逸。飞机，我不举。\n",
    )
    assert result["source_segments"] == 3 and result["ascii_tokens_match"]
    assert result["matched_characters"] > 0


@pytest.mark.parametrize(
    "replacement",
    [
        ("海外number one 海外number one", "海外number one"),
        ("海外number one", "海外排名领先"),
        ("13瓦", "十几瓦"),
        ("13瓦", "1.3瓦"),
        ("13瓦", ".13瓦"),
        ("13瓦", "-13瓦"),
        ("8~10", "810"),
        ("MBP", "MacBook Pro"),
        ("50%", "50"),
        ("金属电子会逃逸", "电子会逃逸"),
        ("飞机", "无人机"),
        ("我不举", ""),
        ("number one", "numberone"),
        ("13瓦 8~10", "8~10 13瓦"),
    ],
)
def test_rejects_losses_rewrites_weakening_and_numerical_changes(replacement):
    text = simplified("\n".join(s["text"] for s in SOURCE))
    text = text.replace(*replacement)
    with pytest.raises(InputError, match="字幕保真核验失败"):
        check_transcript(SOURCE, "# 原题\n\n" + text)


def test_rejects_added_explanation_and_subheading():
    text = simplified("\n".join(s["text"] for s in SOURCE))
    for extra in ["不能直接当作全天发电量。", "\n\n## 原理说明\n"]:
        with pytest.raises(InputError, match="字幕保真核验失败"):
            check_transcript(SOURCE, "# 原题\n\n" + text + extra)


def test_keeps_original_punctuation_and_does_not_convert_regional_vocabulary():
    with pytest.raises(InputError, match="字幕保真核验失败"):
        check_transcript([{"text": "對。可以"}], "# 原题\n\n对可以。")
    assert simplified("擋著；著作；滑鼠與軟體") == "挡着；著作；滑鼠与软体"


def test_conversion_uses_original_segment_boundaries_without_reconverting_the_draft():
    source = [{"text": "這個怎麼開"}, {"text": "擋著我"}]
    assert check_transcript(source, "# 原题\n\n这个怎么开？挡着我。")
    with pytest.raises(InputError, match="字幕保真核验失败"):
        check_transcript(source, "# 原题\n\n这个怎幺开？挡着我。")


def test_keeps_literal_ids_and_times_in_spoken_words():
    source = [{"text": "編號[seg-000001] 時間00:00:01,800"}]
    assert check_transcript(source, "# 原题\n\n编号[seg-000001]，时间00:00:01,800。")
