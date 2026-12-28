from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from cats_channel.adapters.telegram_link_details import (
    channel_path,
    preview_fields,
    response_fields,
)
from cats_channel.errors import MediaError
from cats_channel.link_caption import link_caption
from cats_channel.submission_provenance import RequestedVideo

URL = "https://www.youtube.com/watch?v=abcdefghijk"


def submission(media, title=None):
    return SimpleNamespace(
        media_origin="telegram_native",
        provenance={"media": media},
        media_metadata={"title": title, "duration_seconds": 15, "width": 360, "height": 640},
        validation_evidence={"size_bytes": 1048576},
    )


def test_links_escape_and_omit_missing_counts_and_sender():
    req = RequestedVideo(
        video_id="abcdefghijk", correlation="reply", channel="@SoftPaws", likes=1300, comments=0
    )
    item = submission(
        {"requested_video": req.model_dump(), "sender_display_name": "Private Sender"},
        "🐾 Cat & <b>Ball</b>\n1",
    )
    assert link_caption(item, review=False) == (
        f'<a href="{URL}">🐾 Cat &amp; &lt;b&gt;Ball&lt;/b&gt; 1</a>\n'
        '<a href="https://www.youtube.com/@SoftPaws/shorts">@SoftPaws</a>\n'
        "❤️ 1.3K  ·  💬 0"
    )
    assert "0:15 · 360×640 · 1.0 MiB" in link_caption(item, review=True)


def test_native_caption_uses_only_sender():
    item = submission({"sender_display_name": "A & B <admin>\n🐱"}, "should not be used")
    assert link_caption(item, review=False) == "🎥 A &amp; B &lt;admin&gt; 🐱"
    assert link_caption(submission({}), review=False) is None


def test_unavailable_fields_omit_and_id_fallback():
    item = submission({"requested_video": {"video_id": "abcdefghijk", "correlation": "preview"}})
    assert link_caption(item, review=False) == f'<a href="{URL}">YouTube · abcdefghijk</a>'


@pytest.mark.parametrize(
    "bad",
    [
        "https://www.youtube.com.evil.test/@cats",
        "https://youtube.com@evil.test/@cats",
        "https://youtube.com/@cats/video",
        "https://youtube.com/shorts/abcdefghijk",
        "https://youtu.be/abcdefghijk",
    ],
)
def test_allow_only_channel_links(bad):
    assert channel_path(bad) is None
    with pytest.raises(ValidationError):
        RequestedVideo(video_id="abcdefghijk", correlation="preview", channel=bad)


def test_channel_identity_and_compact_stats():
    assert preview_fields("Soft Paws") == {"channel_name": "Soft Paws"}
    assert preview_fields("@SoftPaws") == {"channel": "@SoftPaws"}
    assert preview_fields("https://example.invalid") == {}
    assert preview_fields(None) == {}
    assert (
        channel_path("https://youtube.com/channel/UC" + "a" * 22 + "/shorts?si=discard")
        == "channel/UC" + "a" * 22
    )
    msg = SimpleNamespace(
        reply_to_msg_id=5,
        entities=[],
        raw_text="https://www.youtube.com/@cats/shorts?si=example\nLikes: 12,345 · 👁 2.4M · 💬 0",
    )
    assert response_fields(msg, URL) == {
        "channel": "@cats",
        "likes": 12345,
        "views": 2400000,
        "comments": 0,
    }
    msg.reply_to_msg_id = None
    assert response_fields(msg, URL) == {}
    msg.raw_text = URL + "\n👍 120\n3,000 views\n9 comments"
    assert response_fields(msg, URL) == {"likes": 120, "views": 3000, "comments": 9}
    assert response_fields(msg, URL, require_match=True)["likes"] == 120
    msg.raw_text += " https://youtu.be/01234567890"
    assert response_fields(msg, URL) == {}
    with pytest.raises(ValueError):
        response_fields(msg, URL, require_match=True)
    msg.raw_text = "100 likes"
    with pytest.raises(ValueError):
        response_fields(msg, URL, require_match=True)


def test_mixed_or_unknown_counts_omitted():
    msg = SimpleNamespace(
        reply_to_msg_id=12, entities=[], raw_text="❤️ 54 · Likes: 10 · no views · Comments: disabled"
    )
    assert response_fields(msg, URL) == {}


def test_listing_caption_has_separate_hashtags(tmp_path):
    import json

    from cats_channel.adapters.shorts_metadata import lookup_short

    path = tmp_path / "shorts.jsonl"
    row = {
        "id": "abcdefghijk",
        "playlist_channel_id": "UC" + "A" * 22,
        "playlist_channel": "Cats & Cats",
        "title": "Cats & kittens#cat#kitten #fun",
        "view_count": 0,
    }
    path.write_text(json.dumps(row))
    item = lookup_short(path, row["id"])
    assert item.channel == "channel/" + row["playlist_channel_id"]
    assert item.counts == {"views": 0}
    assert lookup_short(path, "abcdefghijl") is None
    caption = link_caption(
        submission(
            {
                "requested_video": {
                    "video_id": row["id"],
                    "correlation": "reply",
                    "channel": item.channel,
                    "channel_name": item.channel_name,
                    **item.counts,
                }
            },
            item.title,
        ),
        review=False,
    )
    assert ">Cats &amp; kittens</a> #cat #kitten #fun" in caption
    assert "Cats &amp; Cats</a>" in caption
    assert "👁 0" in caption
    path.write_text(json.dumps(row) + "\n" + json.dumps(row))
    with pytest.raises(MediaError):
        lookup_short(path, row["id"])
    path.write_text(json.dumps(dict(row, channel_id="UC" + "B" * 22)))
    with pytest.raises(MediaError):
        lookup_short(path, row["id"])
