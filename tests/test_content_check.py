"""真实 Markdown 原件保全、可选布局和只读 CLI 行为。"""

import json
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from lorelab.content.check import check_file, inspect_markdown
from lorelab.content.cli import app


def write_markdown(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_bytes(content.encode("utf-8"))
    return path


def compare(tmp_path: Path, old: str, new: str):
    before = write_markdown(tmp_path, "before.md", old)
    after = write_markdown(tmp_path, "after.md", new)
    return check_file(after, before=before)


def test_inventory_handles_nested_fences_inline_references_and_bare_urls(tmp_path):
    content = (
        "# Article\n\n"
        "````markdown\n# Prompt\n## References\n```sh\nrun --port 8\n```\nhttps://inside.example/a\n````\n\n"
        "~~~python\nprint('hello')  \n~~~\n\n"
        "Use ``run `literal` --port 8`` and [manual][doc], [local](./manual.md#run).\n\n"
        "Visit https://example.org/wiki/A_(B)?port=8&x=2.\n\n"
        '[doc]: https://example.org/doc?port=8 "Manual"\n'
    )
    file = write_markdown(tmp_path, "article.md", content)
    result = check_file(file)
    assert result.ok
    blocks = [a for a in result.data["artifacts"] if a["kind"] == "code_block"]
    assert len(blocks) == 2
    assert blocks[0]["language"] == "markdown"
    assert blocks[0]["content"] == ("# Prompt\n## References\n```sh\nrun --port 8\n```\nhttps://inside.example/a\n")
    assert blocks[1]["content"] == "print('hello')  \n"
    assert blocks[1]["raw"] == "~~~python\nprint('hello')  \n~~~\n"
    inline = [a["content"] for a in result.data["artifacts"] if a["kind"] == "inline_code"]
    assert inline == ["run `literal` --port 8"]
    links = {a["content"] for a in result.data["artifacts"] if a["kind"] == "link"}
    assert links == {
        "https://example.org/doc?port=8",
        "./manual.md#run",
        "https://example.org/wiki/A_(B)?port=8&x=2",
    }


@pytest.mark.parametrize("marker", ["~~~", "````", "``````"])
def test_fence_marker_changes_do_not_change_original(tmp_path, marker):
    result = compare(tmp_path, "```sh\nrun --port 8\n```\n", f"{marker}sh\nrun --port 8\n{marker}\n")
    assert result.ok, result.data


@pytest.mark.parametrize(
    "new",
    [
        "",
        "```sh\nrun --port 80\n```\n",
        "```python\nrun --port 8\n```\n",
        "```sh\nrun --port 8 \n```\n",
        "```sh\nrun --port 8\n\n```\n",
    ],
)
def test_code_deletion_language_parameter_or_whitespace_change_fails(tmp_path, new):
    result = compare(tmp_path, "```sh\nrun --port 8\n```\n", new)
    assert not result.ok and result.exit_code == 1
    assert result.data["issues"][0]["code"] == "artifact_missing_or_modified"


def test_code_info_attributes_are_part_of_original(tmp_path):
    result = compare(tmp_path, "```python title=one\nx\n```\n", "```python title=two\nx\n```\n")
    assert not result.ok


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Use `--port 8`.", "Use `--port 80`."),
        ("Use `--port 8`.", "Use --port 8."),
        ("Use ` --port 8 `.", "Use `--port 8`."),
        ("`line one\nline two`", "`line one line two`"),
        ("[link](https://example.org/a?port=8)", "[link](https://example.org/a?port=80)"),
        ("[link](./manual.md#one)", "[link](./manual.md#two)"),
        ("[link][ref]\n\n[ref]: https://example.org/old", "[link][ref]\n\n[ref]: https://example.org/new"),
        ("https://example.org/a", "https://example.org/ab"),
        ("https://example.org/a?port=8&mode=slow", "https://example.org/a?port=8&mode=fast"),
    ],
)
def test_originals_need_full_equality_not_substring(tmp_path, old, new):
    result = compare(tmp_path, old, new)
    assert not result.ok and result.exit_code == 1


def test_repeated_originals_can_be_consolidated_and_prose_has_no_size_score(tmp_path):
    artifact = "```sh\nrun --port 8\n```\n\nUse `--port 8` and [manual](https://example.org/manual).\n\n"
    result = compare(tmp_path, artifact * 3 + ("Explanation. " * 300), artifact)
    assert result.ok and not result.data["issues"]
    assert "score" not in result.data


def test_same_inline_content_with_different_backtick_count_is_preserved(tmp_path):
    assert compare(tmp_path, "`--port 8`", "``--port 8``").ok


def test_link_syntax_can_change_and_duplicate_definition_need_not_remain(tmp_path):
    old = "[one][ref] [two][ref]\n\n[ref]: https://example.org/a?port=8\n"
    assert compare(tmp_path, old, "<https://example.org/a?port=8>").ok
    assert compare(tmp_path, old, "https://example.org/a?port=8").ok


def test_unused_reference_and_image_destination_are_originals(tmp_path):
    old = "[unused]: https://example.org/kept\n\n![image](./diagram.svg)\n"
    result = compare(tmp_path, old, "Plain prose.\n")
    assert {issue["artifact"]["content"] for issue in result.data["issues"]} == {
        "https://example.org/kept",
        "./diagram.svg",
    }


def test_container_fences_and_indented_code_do_not_parse_internal_layout():
    inspection = inspect_markdown(
        "> ~~~text\n> # Prompt\n> https://inside.example\n> ~~~\n\n"
        "- ```sh\n  run --port 8\n  ```\n\nOutside the list.\n\n"
        "    # Indented prompt\n    https://indented.example\n"
    )
    assert [a.content for a in inspection.artifacts] == [
        "# Prompt\nhttps://inside.example\n",
        "run --port 8\n",
        "# Indented prompt\nhttps://indented.example\n",
    ]
    assert not inspection.headings


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
def test_code_bytes_preserve_line_endings_spaces_tabs_and_nul(tmp_path, eol):
    body = f"\tprint('a\x00b')  {eol}{eol}"
    source = f"~~~python title=demo{eol}{body}~~~{eol}"
    file = write_markdown(tmp_path, "input.md", source)
    artifact = check_file(file).data["artifacts"][0]
    assert artifact["content"].encode() == body.encode()
    assert artifact["raw"].encode() == source.encode()
    assert artifact["info"] == "python title=demo"


def test_changing_code_line_endings_is_reported(tmp_path):
    assert not compare(tmp_path, "```sh\r\nrun\r\n```\r\n", "```sh\nrun\n```\n").ok


def test_multiline_inline_preserves_raw_spaces_crlf_and_nul():
    source = "> text `` line\r\n> next\x00value `` tail\r\n"
    artifact = inspect_markdown(source).artifacts[0]
    assert artifact.content == " line\r\nnext\x00value "
    assert artifact.raw == "`` line\r\nnext\x00value ``"


def test_unclosed_fence_keeps_exact_content_at_eof():
    artifact = inspect_markdown("```text\nlast line without newline").artifacts[0]
    assert artifact.content == "last line without newline"


def test_prompt_headings_and_urls_are_not_body_layout(tmp_path):
    url = "https://example.org/source?item=8"
    title = "An accurate title with a deliberately long description of the process and its specific conditions"
    file = write_markdown(
        tmp_path,
        title + ".md",
        f"# {title}\n\n"
        f"````markdown\n# Prompt H1\n## References\n{url}\n```text\nexample\n```\n````\n\n"
        f"Use `{url}` and `## References`.\n\n"
        f"## References\n\n[Original]({url})\n",
    )
    result = check_file(file, source_heading="References", source_urls=[url], h1_matches_filename=True)
    assert result.ok, result.data


def test_layout_checks_are_opt_in(tmp_path):
    file = write_markdown(tmp_path, "different.md", "# Title\n\n## Sources\n\n## Later\n")
    assert check_file(file).ok
    result = check_file(file, source_heading="Sources", h1_matches_filename=True)
    assert {issue["code"] for issue in result.data["issues"]} == {"h1_filename_mismatch", "source_section_not_last"}


@pytest.mark.parametrize("heading", ["References", "資料出典", "Sources and further reading"])
def test_source_heading_is_explicit_and_language_independent(tmp_path, heading):
    file = write_markdown(tmp_path, "article.md", f"## {heading}\n\nhttps://example.org/source\n")
    assert check_file(file, source_heading=heading, source_urls=["https://example.org/source"]).ok


def test_source_urls_check_exact_destinations_and_locations(tmp_path):
    url = "https://example.org/source?item=8"
    file = write_markdown(
        tmp_path,
        "article.md",
        f"[Early][source]\n\n## References\n\n[source]: {url}\n",
    )
    result = check_file(file, source_heading="References", source_urls=[url])
    assert [issue["code"] for issue in result.data["issues"]] == ["source_url_outside_section"]
    file.write_text(f"## References\n\n{url}0\n")
    result = check_file(file, source_heading="References", source_urls=[url])
    assert [issue["code"] for issue in result.data["issues"]] == ["source_url_missing_at_end"]


@pytest.mark.parametrize("source", ["Prose.", "## References\n\n## References\n"])
def test_source_heading_must_occur_exactly_once(tmp_path, source):
    file = write_markdown(tmp_path, "article.md", source)
    assert check_file(file, source_heading="References").data["issues"][0]["code"] == "source_heading_count"


@pytest.mark.parametrize("source", ["# Wrong", "# Article\n\n# Article", "No title"])
def test_h1_must_match_filename_exactly_and_be_unique(tmp_path, source):
    file = write_markdown(tmp_path, "Article.md", source)
    assert check_file(file, h1_matches_filename=True).data["issues"][0]["code"] == "h1_filename_mismatch"


@pytest.mark.parametrize("json_flag", [[], ["--json"]])
def test_cli_is_read_only_offline_and_json_by_default(tmp_path, monkeypatch, json_flag):
    file = write_markdown(tmp_path, "Article.md", "# Article\n\n`--port 8`\n")
    original = file.read_bytes()
    monkeypatch.setattr("soota.config.load_settings", lambda: pytest.fail("loaded user configuration"))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network accessed"))
    monkeypatch.setattr(Path, "write_bytes", lambda *a, **k: pytest.fail("wrote a file"))
    monkeypatch.setattr(Path, "write_text", lambda *a, **k: pytest.fail("wrote a file"))
    result = CliRunner().invoke(app, ["check", str(file), "--h1-matches-filename", *json_flag])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["ok"] and payload["exit_code"] == 0
    assert payload["data"]["artifacts"][0]["content"] == "--port 8"
    assert file.read_bytes() == original
    assert list(tmp_path.iterdir()) == [file]


@pytest.mark.parametrize("failure", ["deleted", "missing", "directory", "invalid_utf8", "missing_before", "options"])
def test_cli_check_failures_are_json_and_exit_one(tmp_path, failure):
    file = write_markdown(tmp_path, "Article.md", "# Article\n")
    args = ["check", str(file), "--json"]
    if failure == "deleted":
        old = write_markdown(tmp_path, "old.md", "`--port 8`\n")
        args.extend(["--before", str(old)])
    elif failure == "missing":
        file.unlink()
    elif failure == "directory":
        args[1] = str(tmp_path)
    elif failure == "invalid_utf8":
        file.write_bytes(b"\xff")
    elif failure == "missing_before":
        args.extend(["--before", str(tmp_path / "missing.md")])
    else:
        args.extend(["--source-url", "https://example.org/source"])
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert not payload["ok"] and payload["exit_code"] == 1 and payload["data"]["issues"]
    assert "Traceback" not in result.output


def test_product_cli_routes_check_without_changes_to_main_cli(tmp_path, capsys):
    from lorelab.cli import main

    before = write_markdown(tmp_path, "before.md", "`--port 8`")
    after = write_markdown(tmp_path, "after.md", "`--port 80`")
    assert main(["content", "check", str(after), "--before", str(before)]) == 1
    assert not json.loads(capsys.readouterr().out)["ok"]


@pytest.mark.parametrize("args", [[], ["--before"], ["--unknown"], ["a.md", "b.md"]])
def test_check_usage_errors_also_return_json_and_exit_one(args):
    result = CliRunner().invoke(app, ["check", *args])
    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert payload["data"]["issues"][0]["code"] == "invalid_arguments"


def test_check_cli_optional_layout_flags(tmp_path):
    url = "https://example.org/source"
    file = write_markdown(tmp_path, "Article.md", f"# Article\n\n## References\n\n[Source]({url})\n")
    result = CliRunner().invoke(
        app,
        ["check", str(file), "--source-heading", "References", "--source-url", url, "--h1-matches-filename"],
    )
    assert result.exit_code == 0 and json.loads(result.stdout)["ok"]


def test_inventory_json_keeps_literal_code_and_url_parameters(tmp_path):
    source = '```text\r\nexample token="fixture-value"\r\n```\r\n\r\nhttps://example.org/?expires=8&port=8\r\n'
    file = write_markdown(tmp_path, "Article.md", source)
    result = CliRunner().invoke(app, ["check", str(file)])
    assert result.exit_code == 0
    artifacts = json.loads(result.stdout)["data"]["artifacts"]
    assert artifacts[0]["content"] == 'example token="fixture-value"\r\n'
    assert artifacts[1]["content"] == "https://example.org/?expires=8&port=8"
